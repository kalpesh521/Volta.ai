"""Domain errors raised while reading an upload. The service maps them to HTTP errors a homeowner can act on."""
from __future__ import annotations


class ExtractionError(Exception):
    """Base class: the upload cannot be turned into text."""


class UnsupportedFileError(ExtractionError):
    """The bytes are not a type we read (or not the type the name claims, for text)."""


class UnreadableFileError(ExtractionError):
    """The type is supported but the file is corrupt or cannot be parsed."""


class TooManyPagesError(ExtractionError):
    def __init__(self, pages: int, limit: int, *, scanned: bool = False) -> None:
        kind = "scanned pages" if scanned else "pages"
        super().__init__(f"PDF has {pages} {kind}; the limit is {limit}.")
        self.pages = pages
        self.limit = limit
        self.scanned = scanned


class ImageTooLargeError(ExtractionError):
    """Decompression-bomb guard: the declared pixel count is above the cap."""

    def __init__(self, pixels: int | None, limit: int) -> None:
        super().__init__(f"Image has {pixels or 'too many'} pixels; the limit is {limit}.")
        self.pixels = pixels
        self.limit = limit


class OcrUnavailableError(ExtractionError):
    """OCR is needed but the engine (binary or a language pack) is missing, or every OCR slot is busy."""


class OcrTimeoutError(ExtractionError):
    """A page, or the document as a whole, took longer than its OCR time budget."""
