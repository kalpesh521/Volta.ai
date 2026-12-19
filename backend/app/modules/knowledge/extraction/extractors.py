"""
Extractors (one per detected content type), the quality rule, the registry that picks an extractor, and
`DocumentExtraction`, the single entry point the knowledge service calls.

    bytes -> detect type (magic bytes) -> [image: strip metadata] -> extractor -> pages + quality
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from app.modules.knowledge.extraction.detect import UNSUPPORTED_MESSAGE, detect_content_type
from app.modules.knowledge.extraction.errors import OcrUnavailableError, TooManyPagesError, UnsupportedFileError
from app.modules.knowledge.extraction.images import DEFAULT_MAX_PIXELS, decode_image, sanitize_image
from app.modules.knowledge.extraction.ocr import OcrReader
from app.modules.knowledge.extraction.pdf import MAX_PDF_PAGES, TextLayerPage, read_text_layer, render_pages
from app.modules.knowledge.extraction.types import (
    ContentType,
    ExtractionMethod,
    ExtractionResult,
    PageText,
    ProcessedUpload,
    Quality,
    UploadedFile,
)

DEFAULT_MIN_CONFIDENCE = 60.0
DEFAULT_MAX_OCR_PAGES = 20
SKIPPED_SCANNED_PAGES_WARNING = "{count} scanned page(s) could not be read because OCR is unavailable."


class DocumentExtractor(Protocol):
    def extract(self, file: UploadedFile) -> ExtractionResult: ...


def classify_quality(pages: Sequence[PageText], *, min_confidence: float, degraded: bool = False) -> Quality:
    """
    EMPTY when no page has text; LOW when the OCR pages' mean confidence is below `min_confidence` or some pages
    could not be read at all (`degraded`); GOOD otherwise. Text-layer pages have no confidence and never lower it.
    """
    if not any(page.text.strip() for page in pages):
        return Quality.EMPTY
    confidences = [p.confidence for p in pages if p.method is ExtractionMethod.OCR and p.confidence is not None]
    if degraded or (confidences and sum(confidences) / len(confidences) < min_confidence):
        return Quality.LOW
    return Quality.GOOD


def _non_empty(pages: Sequence[PageText]) -> list[PageText]:
    return [page for page in pages if page.text.strip()]


# ------------------------------------------------------------------------------------------- adapters


class TextFileExtractor:
    def __init__(self, *, min_confidence: float = DEFAULT_MIN_CONFIDENCE) -> None:
        self._min_confidence = min_confidence

    def extract(self, file: UploadedFile) -> ExtractionResult:
        pages = _non_empty([PageText(1, file.data.decode("utf-8", errors="replace").strip())])
        return ExtractionResult(pages, classify_quality(pages, min_confidence=self._min_confidence))


class PdfExtractor:
    """Text-layer pages as they are; scanned pages OCR'd when a reader is configured, skipped (with a warning) if not."""

    def __init__(
        self,
        ocr: OcrReader | None,
        *,
        max_pages: int = MAX_PDF_PAGES,
        max_ocr_pages: int = DEFAULT_MAX_OCR_PAGES,
        min_confidence: float = DEFAULT_MIN_CONFIDENCE,
        max_pixels: int = DEFAULT_MAX_PIXELS,
    ) -> None:
        self._ocr = ocr
        self._max_pages = max_pages
        self._max_ocr_pages = max_ocr_pages
        self._min_confidence = min_confidence
        self._max_pixels = max_pixels

    def extract(self, file: UploadedFile) -> ExtractionResult:
        layer = read_text_layer(file.data, max_pages=self._max_pages)
        scanned = [page for page in layer if page.is_scanned]
        ocr_pages, warnings = self._read_scanned(file.data, scanned, has_text=len(scanned) < len(layer))
        by_number = {page.number: page for page in ocr_pages}
        pages = _non_empty([self._merge(page, by_number.get(page.number)) for page in layer])
        quality = classify_quality(pages, min_confidence=self._min_confidence, degraded=bool(warnings))
        return ExtractionResult(pages, quality, tuple(warnings))

    def _read_scanned(
        self, data: bytes, scanned: list[TextLayerPage], *, has_text: bool
    ) -> tuple[list[PageText], list[str]]:
        if not scanned or self._ocr is None:
            return [], []
        if len(scanned) > self._max_ocr_pages:
            raise TooManyPagesError(len(scanned), self._max_ocr_pages, scanned=True)
        try:
            self._ocr.ensure_available()
        except OcrUnavailableError:
            if not has_text:
                raise
            return [], [SKIPPED_SCANNED_PAGES_WARNING.format(count=len(scanned))]
        numbers = [page.number for page in scanned]
        return self._ocr.read(render_pages(data, numbers, max_pixels=self._max_pixels)), []

    @staticmethod
    def _merge(layer: TextLayerPage, ocr: PageText | None) -> PageText:
        """OCR text wins for a scanned page; a short text layer is kept when OCR found nothing."""
        if ocr is not None and ocr.text.strip():
            return ocr
        return PageText(layer.number, layer.text)


class ImageExtractor:
    """A photo is one page. The file it reads has already been sanitised (no metadata, orientation applied)."""

    def __init__(
        self, ocr: OcrReader, *, min_confidence: float = DEFAULT_MIN_CONFIDENCE, max_pixels: int = DEFAULT_MAX_PIXELS
    ) -> None:
        self._ocr = ocr
        self._min_confidence = min_confidence
        self._max_pixels = max_pixels

    def extract(self, file: UploadedFile) -> ExtractionResult:
        self._ocr.ensure_available()
        image = decode_image(file.data, file.content_type, max_pixels=self._max_pixels)
        pages = self._ocr.read([(1, image)])
        quality = classify_quality(pages, min_confidence=self._min_confidence)
        return ExtractionResult(_non_empty(pages), quality)


# ------------------------------------------------------------------------------------------- registry + facade


class ExtractorRegistry:
    def __init__(self, extractors: Mapping[ContentType, DocumentExtractor]) -> None:
        self._extractors = dict(extractors)

    def supports(self, content_type: ContentType) -> bool:
        return content_type in self._extractors

    def for_type(self, content_type: ContentType) -> DocumentExtractor:
        extractor = self._extractors.get(content_type)
        if extractor is None:
            raise UnsupportedFileError(UNSUPPORTED_MESSAGE)
        return extractor


@dataclass(frozen=True)
class ExtractionLimits:
    max_pages: int = MAX_PDF_PAGES
    max_ocr_pages: int = DEFAULT_MAX_OCR_PAGES
    min_confidence: float = DEFAULT_MIN_CONFIDENCE
    max_pixels: int = DEFAULT_MAX_PIXELS


def build_registry(ocr: OcrReader | None, limits: ExtractionLimits = ExtractionLimits()) -> ExtractorRegistry:
    """Text and PDF are always read; images only when an OCR reader is configured."""
    text = TextFileExtractor(min_confidence=limits.min_confidence)
    extractors: dict[ContentType, DocumentExtractor] = {
        ContentType.TEXT: text,
        ContentType.MARKDOWN: text,
        ContentType.PDF: PdfExtractor(
            ocr,
            max_pages=limits.max_pages,
            max_ocr_pages=limits.max_ocr_pages,
            min_confidence=limits.min_confidence,
            max_pixels=limits.max_pixels,
        ),
    }
    if ocr is not None:
        image = ImageExtractor(ocr, min_confidence=limits.min_confidence, max_pixels=limits.max_pixels)
        extractors.update({ContentType.JPEG: image, ContentType.PNG: image, ContentType.WEBP: image})
    return ExtractorRegistry(extractors)


class DocumentExtraction:
    """The one call the service makes. Synchronous and CPU bound: run it in a worker thread."""

    def __init__(self, registry: ExtractorRegistry, *, max_pixels: int = DEFAULT_MAX_PIXELS) -> None:
        self._registry = registry
        self._max_pixels = max_pixels

    def process(self, filename: str, data: bytes) -> ProcessedUpload:
        content_type = detect_content_type(filename, data)
        extractor = self._registry.for_type(content_type)
        if content_type.is_image:
            data = sanitize_image(data, content_type, max_pixels=self._max_pixels)
        file = UploadedFile(filename=filename, data=data, content_type=content_type)
        return ProcessedUpload(file=file, result=extractor.extract(file))
