"""Value types shared by every extractor: what an upload is, and what reading it produced."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class ContentType(StrEnum):
    """An upload's type as detected from its bytes. The value is the media type stored and served back."""

    PDF = "application/pdf"
    TEXT = "text/plain"
    MARKDOWN = "text/markdown"
    JPEG = "image/jpeg"
    PNG = "image/png"
    WEBP = "image/webp"

    @property
    def suffix(self) -> str:
        """The extension the stored file gets, whatever the uploaded name said."""
        return _SUFFIX[self]

    @property
    def is_image(self) -> bool:
        return self in IMAGE_TYPES


_SUFFIX: dict[ContentType, str] = {
    ContentType.PDF: ".pdf",
    ContentType.TEXT: ".txt",
    ContentType.MARKDOWN: ".md",
    ContentType.JPEG: ".jpg",
    ContentType.PNG: ".png",
    ContentType.WEBP: ".webp",
}
IMAGE_TYPES = frozenset({ContentType.JPEG, ContentType.PNG, ContentType.WEBP})


class ExtractionMethod(StrEnum):
    TEXT = "text"  # a text file or a PDF text layer
    OCR = "ocr"  # every page was read from pixels
    MIXED = "mixed"  # a PDF with some text-layer pages and some scanned pages


class Quality(StrEnum):
    GOOD = "good"
    LOW = "low"  # stored and searchable, but the user is told some text may be missing
    EMPTY = "empty"  # nothing readable: the upload is refused


@dataclass(frozen=True)
class PageText:
    """One page of text. `confidence` is the mean OCR word confidence (0-100); None for text-layer pages."""

    number: int
    text: str
    method: ExtractionMethod = ExtractionMethod.TEXT
    confidence: float | None = None


@dataclass(frozen=True)
class UploadedFile:
    filename: str
    data: bytes
    content_type: ContentType


@dataclass(frozen=True)
class ExtractionResult:
    pages: list[PageText]
    quality: Quality
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def method(self) -> ExtractionMethod:
        methods = {page.method for page in self.pages}
        if ExtractionMethod.OCR not in methods:
            return ExtractionMethod.TEXT
        return ExtractionMethod.OCR if methods == {ExtractionMethod.OCR} else ExtractionMethod.MIXED

    @property
    def ocr_pages(self) -> list[PageText]:
        return [page for page in self.pages if page.method is ExtractionMethod.OCR]

    @property
    def mean_confidence(self) -> float | None:
        """Mean of the OCR pages' confidences, each page counted once; None when nothing was OCR'd."""
        values = [page.confidence for page in self.ocr_pages if page.confidence is not None]
        return round(sum(values) / len(values), 1) if values else None

    @property
    def text(self) -> str:
        return "\n".join(page.text for page in self.pages)


@dataclass(frozen=True)
class ProcessedUpload:
    """The file to store (images re-encoded without metadata) and the text read from it."""

    file: UploadedFile
    result: ExtractionResult
