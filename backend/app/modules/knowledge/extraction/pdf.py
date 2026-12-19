"""
PDF reading: the text layer with pypdf, and rasterising only the pages without one (pypdfium2) for OCR.

A page counts as scanned when its text layer has fewer than `MIN_TEXT_LAYER_CHARS` visible characters: a scanned
bill often carries a stray page number or a scanner's watermark in an otherwise empty layer.
"""
from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from io import BytesIO

from PIL import Image

from app.modules.knowledge.extraction.errors import TooManyPagesError, UnreadableFileError
from app.modules.knowledge.extraction.images import DEFAULT_MAX_PIXELS

# A homeowner's bill or warranty is a few pages; a 200-page PDF is a manual or a mistake, and parsing it would hold a
# worker for a long time. The count is read from the PDF's page tree before any text is extracted.
MAX_PDF_PAGES = 200
MIN_TEXT_LAYER_CHARS = 16
RENDER_DPI = 300  # what Tesseract is tuned for
_PDF_POINTS_PER_INCH = 72


@dataclass(frozen=True)
class TextLayerPage:
    number: int
    text: str

    @property
    def is_scanned(self) -> bool:
        return sum(not char.isspace() for char in self.text) < MIN_TEXT_LAYER_CHARS


def read_text_layer(data: bytes, *, max_pages: int = MAX_PDF_PAGES) -> list[TextLayerPage]:
    """Every page's text layer (possibly empty), after checking the page count against `max_pages`."""
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(BytesIO(data))
        count = len(reader.pages)
    except (PyPdfError, ValueError, OSError, KeyError) as exc:
        raise UnreadableFileError("The PDF could not be parsed.") from exc
    if count > max_pages:
        raise TooManyPagesError(count, max_pages)
    try:
        return [
            TextLayerPage(number, (page.extract_text() or "").strip())
            for number, page in enumerate(reader.pages, start=1)
        ]
    except (PyPdfError, ValueError, OSError, KeyError) as exc:
        raise UnreadableFileError("The PDF text could not be read.") from exc


def render_pages(
    data: bytes, numbers: Sequence[int], *, dpi: int = RENDER_DPI, max_pixels: int = DEFAULT_MAX_PIXELS
) -> Iterator[tuple[int, Image.Image]]:
    """
    Rasterise the given 1-based pages one at a time (so only one bitmap is in memory), at `dpi` or lower if the page
    is so large that `dpi` would pass the pixel cap.
    """
    import pypdfium2

    try:
        document = pypdfium2.PdfDocument(data)
    except pypdfium2.PdfiumError as exc:
        raise UnreadableFileError("The PDF could not be rendered.") from exc
    try:
        for number in numbers:
            page = document[number - 1]
            try:
                width, height = page.get_size()
                bitmap = page.render(scale=_render_scale(width, height, dpi, max_pixels), grayscale=True)
                yield number, bitmap.to_pil()
            finally:
                page.close()
    finally:
        document.close()


def _render_scale(width_pt: float, height_pt: float, dpi: int, max_pixels: int) -> float:
    scale = dpi / _PDF_POINTS_PER_INCH
    area = width_pt * height_pt * scale * scale
    if area > max_pixels > 0:
        scale *= (max_pixels / area) ** 0.5
    return scale
