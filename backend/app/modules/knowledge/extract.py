"""Pull plain text out of an upload, one page at a time so citations keep a page number."""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO

_TEXT_SUFFIXES = frozenset({".txt", ".md", ".markdown"})
_PDF_SUFFIX = ".pdf"
ALLOWED_SUFFIXES = _TEXT_SUFFIXES | {_PDF_SUFFIX}


# A homeowner's bill or warranty is a few pages; a 200-page PDF is a manual or a mistake, and parsing it would hold a
# worker for a long time. The count is read from the PDF's page tree before any text is extracted.
MAX_PDF_PAGES = 200


class TooManyPagesError(ValueError):
    def __init__(self, pages: int, limit: int) -> None:
        super().__init__(f"PDF has {pages} pages; the limit is {limit}.")
        self.pages = pages
        self.limit = limit


@dataclass(frozen=True)
class PageText:
    number: int
    text: str


def extract_pages(filename: str, data: bytes, *, max_pages: int = MAX_PDF_PAGES) -> list[PageText]:
    """CPU-bound (PDF parsing): async callers run it in a worker thread."""
    suffix = _suffix(filename)
    if suffix in _TEXT_SUFFIXES:
        text = data.decode("utf-8", errors="replace").strip()
        return [PageText(1, text)] if text else []
    if suffix == _PDF_SUFFIX:
        return _pdf_pages(data, max_pages)
    raise ValueError(f"Unsupported file type '{suffix or 'unknown'}'. Upload PDF, TXT, or Markdown.")


def _suffix(filename: str) -> str:
    name = (filename or "").rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower()
    dot = name.rfind(".")
    return name[dot:] if dot >= 0 else ""


def _pdf_pages(data: bytes, max_pages: int) -> list[PageText]:
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(data))
    count = len(reader.pages)
    if count > max_pages:
        raise TooManyPagesError(count, max_pages)
    pages: list[PageText] = []
    for index, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append(PageText(index, text))
    return pages
