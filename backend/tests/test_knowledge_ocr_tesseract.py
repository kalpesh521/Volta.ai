"""
Real Tesseract, end to end on synthetic bills. Skipped when the binary or a language pack is missing (a developer
laptop); the backend image has them, so run these there:

    docker run --rm -v "$PWD/backend/tests:/srv/volta/backend/tests:ro" volta-backend:<tag> \
        python -m pytest -q -p no:cacheprovider tests/test_knowledge_ocr_tesseract.py
"""
from __future__ import annotations

import pytest
from PIL import Image

from app.modules.knowledge.bills import extract_bill_fields
from app.modules.knowledge.extraction.extractors import DocumentExtraction, build_registry
from app.modules.knowledge.extraction.ocr import OcrReader, TesseractOcrEngine
from app.modules.knowledge.extraction.types import ExtractionMethod, Quality
from tests.ocr_helpers import concat_pdfs, encode, rendered_bill, scanned_pdf, text_page_pdf

LANGUAGES = "eng+hin+mar"
_ENGINE = TesseractOcrEngine(LANGUAGES)
pytestmark = pytest.mark.skipif(_ENGINE.problem() is not None, reason=f"tesseract not usable: {_ENGINE.problem()}")


def _extraction() -> DocumentExtraction:
    reader = OcrReader(TesseractOcrEngine(LANGUAGES), page_timeout=60, total_timeout=180, max_concurrency=1)
    return DocumentExtraction(build_registry(reader))


def _digits(text: str) -> str:
    return text.replace(",", "")


def test_every_configured_language_pack_and_osd_are_installed():
    import pytesseract

    installed = set(pytesseract.get_languages(config=""))
    assert {"eng", "hin", "mar", "osd"} <= installed


def test_a_photographed_bill_is_read_and_its_fields_parsed():
    processed = _extraction().process("bill.png", encode(rendered_bill()))
    result = processed.result
    assert result.method is ExtractionMethod.OCR and result.quality is Quality.GOOD, result
    assert "245" in result.text and "1890" in _digits(result.text)
    fields = extract_bill_fields(result.text)
    assert fields.units_kwh == 245.0 and fields.amount_inr == 1890.0


def test_a_jpeg_photo_upside_down_is_turned_upright_by_osd():
    upside_down = rendered_bill().rotate(180)
    result = _extraction().process("bill.jpg", encode(upside_down, "JPEG")).result
    assert "1890" in _digits(result.text), result.text


def test_a_scanned_pdf_page_is_rasterised_and_read_next_to_a_text_page():
    pdf = concat_pdfs(text_page_pdf("Installation report for a 5 kW rooftop system."), scanned_pdf([rendered_bill()]))
    result = _extraction().process("bill.pdf", pdf).result
    assert [page.method for page in result.pages] == [ExtractionMethod.TEXT, ExtractionMethod.OCR]
    assert "245" in result.pages[1].text


def test_a_blank_photo_reads_as_empty():
    result = _extraction().process("blank.png", encode(Image.new("RGB", (1200, 900), "white"))).result
    assert result.quality is Quality.EMPTY
