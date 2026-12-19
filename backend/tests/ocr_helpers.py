"""Builders for OCR tests: a scripted fake engine, images with metadata, and PDFs with text and scanned pages."""
from __future__ import annotations

import struct
import zlib
from collections.abc import Callable, Iterable
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont
from PIL.ExifTags import GPS, IFD, Base

from app.modules.knowledge.extraction.errors import OcrUnavailableError
from app.modules.knowledge.extraction.extractors import DocumentExtraction, ExtractionLimits, build_registry
from app.modules.knowledge.extraction.ocr import UNAVAILABLE_MESSAGE, OcrOutput, OcrReader

BILL_OCR_TEXT = (
    "MAHARASHTRA STATE ELECTRICITY DISTRIBUTION CO. LTD.\n"
    "Bill of supply for the month of October 2026\n\n"
    "Tariff Category: LT-I(B) Residential\n"
    "Units consumed: 245 kWh\n"
    "Amount payable: Rs. 1,890\n"
)


class FakeOcrEngine:
    """Returns scripted outputs in order (the last one repeats); records what it was asked to read."""

    def __init__(
        self,
        outputs: Iterable[OcrOutput] = (OcrOutput(BILL_OCR_TEXT, 91.0),),
        *,
        available: bool = True,
        rotation: int | None = None,
        on_recognize: Callable[[], None] | None = None,
    ) -> None:
        self._outputs = list(outputs)
        self.available = available
        self.rotation = rotation
        self.on_recognize = on_recognize
        self.sizes: list[tuple[int, int]] = []
        self.modes: list[str] = []
        self.timeouts: list[float] = []

    def ensure_available(self) -> None:
        if not self.available:
            raise OcrUnavailableError(UNAVAILABLE_MESSAGE)

    def recognize(self, image: Image.Image, *, timeout_seconds: float) -> OcrOutput:
        self.sizes.append(image.size)
        self.modes.append(image.mode)
        self.timeouts.append(timeout_seconds)
        if self.on_recognize is not None:
            self.on_recognize()
        index = min(len(self.sizes) - 1, len(self._outputs) - 1)
        return self._outputs[index]

    def detect_rotation(self, image: Image.Image, *, timeout_seconds: float) -> int | None:
        return self.rotation


def fake_extraction(engine: FakeOcrEngine, **limits: object) -> DocumentExtraction:
    reader = OcrReader(engine, page_timeout=60, total_timeout=180, max_concurrency=2)
    return DocumentExtraction(build_registry(reader, ExtractionLimits(**limits)))  # type: ignore[arg-type]


# ------------------------------------------------------------------------------------------------- images


def image_bytes(fmt: str = "PNG", size: tuple[int, int] = (64, 40), color: str = "white", **save: object) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, color).save(buffer, format=fmt, **save)
    return buffer.getvalue()


def jpeg_with_gps(size: tuple[int, int] = (80, 40), orientation: int = 1) -> bytes:
    """A JPEG carrying a camera model, a GPS position (Pune) and an orientation tag."""
    exif = Image.Exif()
    exif[Base.Model] = "TestPhone 12"
    exif[Base.Orientation] = orientation
    exif[IFD.GPSInfo] = {
        GPS.GPSLatitudeRef: "N",
        GPS.GPSLatitude: (18.0, 31.0, 12.0),
        GPS.GPSLongitudeRef: "E",
        GPS.GPSLongitude: (73.0, 51.0, 24.0),
    }
    buffer = BytesIO()
    Image.new("RGB", size, "white").save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


def png_claiming_size(width: int, height: int) -> bytes:
    """A tiny PNG whose header declares `width` x `height`: a decompression bomb's calling card."""
    data = bytearray(image_bytes("PNG", (1, 1)))
    ihdr_start = 8 + 4  # signature, then the chunk length
    data[ihdr_start + 4 : ihdr_start + 12] = struct.pack(">II", width, height)
    crc = zlib.crc32(bytes(data[ihdr_start : ihdr_start + 4 + 13]))
    data[ihdr_start + 17 : ihdr_start + 21] = struct.pack(">I", crc)
    return bytes(data)


def _font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for name in ("DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def rendered_bill(lines: Iterable[str] = BILL_OCR_TEXT.splitlines(), *, size: tuple[int, int] = (1700, 1100)) -> Image.Image:
    """A synthetic bill photo: black text on white, large enough for Tesseract."""
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    font = _font(40)
    y = 60
    for line in lines:
        draw.text((60, y), line, fill="black", font=font)
        y += 70
    return image


def encode(image: Image.Image, fmt: str = "PNG") -> bytes:
    buffer = BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


# ------------------------------------------------------------------------------------------------- PDFs


def text_page_pdf(text: str) -> bytes:
    """A one-page PDF with a real text layer (Helvetica), built by hand so no PDF writer library is needed."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def scanned_pdf(images: Iterable[Image.Image]) -> bytes:
    """Image-only pages, as a scanner makes them: no text layer at all."""
    pages = [image.convert("RGB") for image in images]
    buffer = BytesIO()
    pages[0].save(buffer, format="PDF", save_all=True, append_images=pages[1:], resolution=150)
    return buffer.getvalue()


def concat_pdfs(*parts: bytes) -> bytes:
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    for part in parts:
        writer.append(PdfReader(BytesIO(part)))
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()
