"""Document extraction: type detection, image hygiene, OCR reader budget, PDF page routing, quality and the registry."""
from __future__ import annotations

import logging
import threading
from io import BytesIO

import pytest
from PIL import Image
from PIL.ExifTags import IFD, Base

from app.core.config import Settings
from app.modules.knowledge.extraction import build_document_extraction, build_ocr_engine
from app.modules.knowledge.extraction.detect import detect_content_type
from app.modules.knowledge.extraction.errors import (
    ImageTooLargeError,
    OcrTimeoutError,
    OcrUnavailableError,
    TooManyPagesError,
    UnreadableFileError,
    UnsupportedFileError,
)
from app.modules.knowledge.extraction.extractors import (
    DocumentExtraction,
    ExtractionLimits,
    PdfExtractor,
    build_registry,
    classify_quality,
)
from app.modules.knowledge.extraction.images import OCR_MAX_UPSCALE, prepare_for_ocr, sanitize_image
from app.modules.knowledge.extraction.ocr import BUSY_MESSAGE, OcrOutput, OcrReader, TesseractOcrEngine, assemble_text
from app.modules.knowledge.extraction.types import (
    ContentType,
    ExtractionMethod,
    ExtractionResult,
    PageText,
    Quality,
    UploadedFile,
)
from tests.ocr_helpers import (
    FakeOcrEngine,
    concat_pdfs,
    fake_extraction,
    image_bytes,
    jpeg_with_gps,
    png_claiming_size,
    scanned_pdf,
    text_page_pdf,
)

TEXT_LAYER = "Installation report: 5 kW rooftop system commissioned on 4 March 2026 by SunFit Solar."


def _reader(engine: FakeOcrEngine, **kw) -> OcrReader:
    options = {"page_timeout": 60.0, "total_timeout": 180.0, "max_concurrency": 2, **kw}
    return OcrReader(engine, **options)


# ------------------------------------------------------------------------------------------------- detection


def test_a_png_named_pdf_is_detected_as_png():
    assert detect_content_type("bill.pdf", image_bytes("PNG")) is ContentType.PNG


def test_a_text_file_named_png_is_rejected():
    with pytest.raises(UnsupportedFileError):
        detect_content_type("bill.png", b"Units consumed 245 kWh")


@pytest.mark.parametrize(
    ("name", "data", "expected"),
    [
        ("photo.png", image_bytes("JPEG"), ContentType.JPEG),
        ("photo", image_bytes("WEBP"), ContentType.WEBP),
        ("notes.txt", text_page_pdf("hello"), ContentType.PDF),
        ("notes.md", "# Heading\nबिजली बिल".encode(), ContentType.MARKDOWN),
        ("notes.TXT", b"plain", ContentType.TEXT),
    ],
)
def test_binary_types_come_from_magic_bytes_and_text_from_name_plus_content(name, data, expected):
    assert detect_content_type(name, data) is expected


@pytest.mark.parametrize(("name", "data"), [("tool.txt", b"MZ\x90\x00\x03\x00binary"), ("photo.heic", b"\x00\x00\x00\x18ftypheic"), ("a.docx", b"PK\x03\x04")])
def test_binary_files_that_are_not_supported_are_rejected_whatever_their_name(name, data):
    with pytest.raises(UnsupportedFileError):
        detect_content_type(name, data)


# ------------------------------------------------------------------------------------------------- image hygiene


def test_gps_and_every_exif_tag_are_stripped_before_the_photo_is_stored():
    original = jpeg_with_gps()
    assert Image.open(BytesIO(original)).getexif().get_ifd(IFD.GPSInfo), "the fixture must carry GPS to prove anything"

    clean = sanitize_image(original, ContentType.JPEG)

    reopened = Image.open(BytesIO(clean))
    assert reopened.format == "JPEG"
    assert not reopened.getexif() and not reopened.getexif().get_ifd(IFD.GPSInfo)
    assert "exif" not in reopened.info and b"Exif" not in clean and b"TestPhone" not in clean


def test_exif_orientation_is_applied_before_it_is_dropped():
    rotated = jpeg_with_gps(size=(80, 40), orientation=6)  # "rotate 90 CW to view"
    clean = Image.open(BytesIO(sanitize_image(rotated, ContentType.JPEG)))
    assert clean.size == (40, 80) and Base.Orientation not in clean.getexif()


def test_png_text_chunks_and_transparency_do_not_survive():
    from PIL.PngImagePlugin import PngInfo

    info = PngInfo()
    info.add_text("Author", "Kalpana Patil, 12 MG Road")
    buffer = BytesIO()
    Image.new("RGBA", (30, 20), (0, 0, 0, 0)).save(buffer, format="PNG", pnginfo=info)

    clean = sanitize_image(buffer.getvalue(), ContentType.PNG)

    reopened = Image.open(BytesIO(clean))
    assert b"Kalpana" not in clean and "Author" not in reopened.info
    assert reopened.mode == "RGB" and reopened.getpixel((0, 0)) == (255, 255, 255)  # flattened onto white


def test_an_image_above_the_pixel_cap_is_refused():
    with pytest.raises(ImageTooLargeError) as caught:
        sanitize_image(image_bytes("PNG", (100, 100)), ContentType.PNG, max_pixels=5_000)
    assert caught.value.pixels == 10_000 and caught.value.limit == 5_000


def test_a_decompression_bomb_is_refused_from_its_header_before_decoding():
    bomb = png_claiming_size(100_000, 100_000)  # 10 gigapixels declared, a few bytes of data
    with pytest.raises(ImageTooLargeError):
        sanitize_image(bomb, ContentType.PNG, max_pixels=40_000_000)


def test_a_corrupt_image_is_unreadable_not_a_crash():
    with pytest.raises(UnreadableFileError):
        sanitize_image(image_bytes("PNG")[:40], ContentType.PNG)


def test_small_photos_are_upscaled_for_ocr_and_made_grayscale():
    prepared = prepare_for_ocr(Image.new("RGB", (600, 400)))
    assert prepared.mode == "L" and prepared.size == (round(600 * OCR_MAX_UPSCALE), round(400 * OCR_MAX_UPSCALE))
    big = prepare_for_ocr(Image.new("RGB", (3000, 2000)))
    assert big.size == (3000, 2000)


def test_upscaling_never_passes_the_pixel_cap():
    prepared = prepare_for_ocr(Image.new("RGB", (600, 400)), max_pixels=960_000)
    assert prepared.size[0] * prepared.size[1] <= 960_000 * 1.01


# ------------------------------------------------------------------------------------------------- quality


@pytest.mark.parametrize(
    ("pages", "degraded", "expected"),
    [
        ([], False, Quality.EMPTY),
        ([PageText(1, "   ", ExtractionMethod.OCR, 95.0)], False, Quality.EMPTY),
        ([PageText(1, "text layer")], False, Quality.GOOD),
        ([PageText(1, "ocr", ExtractionMethod.OCR, 60.0)], False, Quality.GOOD),
        ([PageText(1, "ocr", ExtractionMethod.OCR, 59.9)], False, Quality.LOW),
        ([PageText(1, "a", ExtractionMethod.OCR, 90.0), PageText(2, "b", ExtractionMethod.OCR, 20.0)], False, Quality.LOW),
        ([PageText(1, "text layer"), PageText(2, "ocr", ExtractionMethod.OCR, 40.0)], False, Quality.LOW),
        ([PageText(1, "text layer")], True, Quality.LOW),
    ],
)
def test_quality_thresholds(pages, degraded, expected):
    assert classify_quality(pages, min_confidence=60.0, degraded=degraded) is expected


def test_result_method_and_mean_confidence():
    mixed = ExtractionResult(
        [PageText(1, "a"), PageText(2, "b", ExtractionMethod.OCR, 80.0), PageText(3, "c", ExtractionMethod.OCR, 61.0)],
        Quality.GOOD,
    )
    assert mixed.method is ExtractionMethod.MIXED and mixed.mean_confidence == 70.5 and len(mixed.ocr_pages) == 2
    assert ExtractionResult([PageText(1, "a")], Quality.GOOD).method is ExtractionMethod.TEXT
    assert ExtractionResult([PageText(1, "a")], Quality.GOOD).mean_confidence is None


# ------------------------------------------------------------------------------------------------- tesseract output


def test_tesseract_words_are_assembled_by_line_and_paragraph_with_mean_confidence():
    data = {
        "text": ["Units", "consumed", "", "२४५", "kWh", "Amount", "payable"],
        "conf": [90, 80, -1, 70, 60, 95, 85],
        "block_num": [1, 1, 1, 1, 1, 2, 2],
        "par_num": [1, 1, 1, 1, 1, 1, 1],
        "line_num": [1, 1, 1, 2, 2, 1, 1],
    }
    output = assemble_text(data)
    assert output.text == "Units consumed\n245 kWh\n\nAmount payable"  # Devanagari digits folded to ASCII
    assert output.confidence == 80.0  # the empty -1 entry is not a word


def test_no_words_means_no_confidence():
    assert assemble_text({"text": ["", " "], "conf": [-1, -1], "block_num": [0, 0], "par_num": [0, 0], "line_num": [0, 0]}) == OcrOutput("", None)


# ------------------------------------------------------------------------------------------------- reader


def test_the_reader_rotates_by_osd_and_reads_a_grayscale_copy():
    engine = FakeOcrEngine(rotation=90)
    pages = _reader(engine).read([(1, Image.new("RGB", (2000, 3000)))])
    assert engine.sizes == [(3000, 2000)] and engine.modes == ["L"]
    assert pages == [PageText(1, pages[0].text, ExtractionMethod.OCR, 91.0)]


def test_each_page_gets_the_smaller_of_its_own_timeout_and_what_is_left_of_the_document_budget():
    now = [0.0]

    def advance() -> None:
        now[0] += 50.0

    engine = FakeOcrEngine(on_recognize=advance)
    reader = _reader(engine, page_timeout=60.0, total_timeout=100.0, clock=lambda: now[0])
    with pytest.raises(OcrTimeoutError):
        reader.read([(n, Image.new("L", (2000, 2000))) for n in (1, 2, 3)])
    assert engine.timeouts == [60.0, 50.0]  # page 3 never starts: the document budget is spent


def test_a_document_waits_for_an_ocr_slot_only_within_its_budget():
    inside, release = threading.Event(), threading.Event()

    def block() -> None:
        inside.set()
        release.wait(5)

    reader = _reader(FakeOcrEngine(on_recognize=block), max_concurrency=1, total_timeout=0.2)
    worker = threading.Thread(target=reader.read, args=([(1, Image.new("L", (2000, 2000)))],))
    worker.start()
    try:
        assert inside.wait(5)
        with pytest.raises(OcrUnavailableError, match=BUSY_MESSAGE):
            reader.read([(1, Image.new("L", (2000, 2000)))])
    finally:
        release.set()
        worker.join(5)


def test_an_unavailable_engine_fails_before_any_work():
    engine = FakeOcrEngine(available=False)
    with pytest.raises(OcrUnavailableError):
        _reader(engine).read([(1, Image.new("L", (10, 10)))])
    assert engine.sizes == []


# ------------------------------------------------------------------------------------------------- PDF routing


def _pdf_file(data: bytes) -> UploadedFile:
    return UploadedFile("bill.pdf", data, ContentType.PDF)


def test_text_pages_use_the_text_layer_and_only_scanned_pages_go_to_ocr():
    engine = FakeOcrEngine([OcrOutput("Scanned page two: Units consumed 245 kWh", 88.0)])
    pdf = concat_pdfs(text_page_pdf(TEXT_LAYER), scanned_pdf([Image.new("RGB", (400, 500), "white")]))

    result = PdfExtractor(_reader(engine)).extract(_pdf_file(pdf))

    assert [(p.number, p.method) for p in result.pages] == [(1, ExtractionMethod.TEXT), (2, ExtractionMethod.OCR)]
    assert "SunFit Solar" in result.pages[0].text and "245 kWh" in result.pages[1].text
    assert len(engine.sizes) == 1, "the text-layer page is never rasterised"
    assert result.method is ExtractionMethod.MIXED and result.quality is Quality.GOOD


def test_a_pdf_with_more_scanned_pages_than_the_ocr_cap_is_refused():
    pdf = scanned_pdf([Image.new("RGB", (100, 100), "white")] * 3)
    with pytest.raises(TooManyPagesError) as caught:
        PdfExtractor(_reader(FakeOcrEngine()), max_ocr_pages=2).extract(_pdf_file(pdf))
    assert caught.value.scanned and caught.value.pages == 3


def test_scanned_pages_are_skipped_with_a_warning_when_ocr_is_down_but_the_pdf_has_text():
    pdf = concat_pdfs(text_page_pdf(TEXT_LAYER), scanned_pdf([Image.new("RGB", (100, 100), "white")]))
    result = PdfExtractor(_reader(FakeOcrEngine(available=False))).extract(_pdf_file(pdf))
    assert [p.number for p in result.pages] == [1] and result.quality is Quality.LOW and result.warnings


def test_a_fully_scanned_pdf_needs_ocr():
    pdf = scanned_pdf([Image.new("RGB", (100, 100), "white")])
    with pytest.raises(OcrUnavailableError):
        PdfExtractor(_reader(FakeOcrEngine(available=False))).extract(_pdf_file(pdf))


def test_with_ocr_off_scanned_pages_are_skipped_silently_as_before():
    pdf = scanned_pdf([Image.new("RGB", (100, 100), "white")])
    result = PdfExtractor(None).extract(_pdf_file(pdf))
    assert result.pages == [] and result.quality is Quality.EMPTY


# ------------------------------------------------------------------------------------------------- registry + facade


def test_without_ocr_photos_are_not_accepted_but_pdfs_and_text_are():
    extraction = DocumentExtraction(build_registry(None))
    with pytest.raises(UnsupportedFileError):
        extraction.process("bill.jpg", image_bytes("JPEG"))
    assert extraction.process("notes.txt", b"Warranty: 25 years").result.quality is Quality.GOOD


def test_a_photo_is_sanitised_before_it_is_read_and_the_clean_bytes_are_what_is_kept():
    engine = FakeOcrEngine()
    processed = fake_extraction(engine).process("bill.pdf", jpeg_with_gps(size=(80, 40), orientation=6))
    assert processed.file.content_type is ContentType.JPEG and processed.file.content_type.suffix == ".jpg"
    assert b"Exif" not in processed.file.data
    assert processed.result.method is ExtractionMethod.OCR and processed.result.quality is Quality.GOOD
    assert engine.sizes and engine.sizes[0][0] < engine.sizes[0][1], "orientation applied before OCR"


def test_a_photo_with_no_readable_text_is_empty():
    processed = fake_extraction(FakeOcrEngine([OcrOutput("", None)])).process("bill.png", image_bytes("PNG"))
    assert processed.result.quality is Quality.EMPTY and processed.result.pages == []


def test_settings_build_the_local_provider_and_reject_an_unknown_one():
    settings = Settings(_env_file=None)
    assert isinstance(build_ocr_engine(settings), TesseractOcrEngine)
    with pytest.raises(ValueError, match="KNOWLEDGE_OCR_PROVIDER"):
        build_ocr_engine(Settings.model_construct(KNOWLEDGE_OCR_PROVIDER="textract"))
    off = build_document_extraction(Settings(_env_file=None, KNOWLEDGE_OCR_ENABLED=False))
    with pytest.raises(UnsupportedFileError):
        off.process("bill.png", image_bytes("PNG"))


def test_limits_reach_the_pdf_extractor():
    extraction = DocumentExtraction(build_registry(None, ExtractionLimits(max_pages=1)))
    with pytest.raises(TooManyPagesError):
        extraction.process("two.pdf", concat_pdfs(text_page_pdf("one"), text_page_pdf("two")))


# ------------------------------------------------------------------------------------------------- missing tesseract


def test_a_missing_tesseract_binary_is_reported_once_and_refuses_ocr(monkeypatch, caplog):
    import pytesseract

    monkeypatch.setattr(pytesseract.pytesseract, "tesseract_cmd", pytesseract.pytesseract.tesseract_cmd)
    engine = TesseractOcrEngine("eng+hin+mar", command="/nonexistent/tesseract")
    with caplog.at_level(logging.WARNING, logger="volta.knowledge.ocr"):
        assert "tesseract binary was not found" in (engine.problem() or "")
        for _ in range(2):
            with pytest.raises(OcrUnavailableError):
                engine.ensure_available()
    assert len([r for r in caplog.records if "OCR unavailable" in r.getMessage()]) == 1


def test_a_missing_language_pack_is_named(monkeypatch):
    import pytesseract

    monkeypatch.setattr(pytesseract, "get_languages", lambda config="": ["eng", "osd"])
    engine = TesseractOcrEngine("eng+hin+mar")
    assert engine.problem() == "language pack(s) hin, mar missing (install tesseract-ocr-hin tesseract-ocr-mar)"
    with pytest.raises(OcrUnavailableError):
        engine.ensure_available()


def test_a_missing_binary_while_reading_is_unavailable_not_a_crash(monkeypatch):
    import pytesseract

    def not_found(*args, **kwargs):
        raise pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(pytesseract, "image_to_data", not_found)
    with pytest.raises(OcrUnavailableError):
        TesseractOcrEngine("eng").recognize(Image.new("L", (10, 10)), timeout_seconds=1)


def test_a_tesseract_timeout_becomes_an_ocr_timeout(monkeypatch):
    import pytesseract

    def slow(*args, **kwargs):
        raise RuntimeError("Tesseract process timeout")

    monkeypatch.setattr(pytesseract, "image_to_data", slow)
    with pytest.raises(OcrTimeoutError):
        TesseractOcrEngine("eng").recognize(Image.new("L", (10, 10)), timeout_seconds=1)
