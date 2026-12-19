"""
Turning an upload into text pages: type detection by magic bytes, image hygiene, PDF text layer, and OCR.

`get_document_extraction()` is the process-wide instance built from settings (one OCR concurrency cap per process).
"""
from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache
from typing import Any

from app.modules.knowledge.extraction.extractors import (
    DocumentExtraction,
    ExtractionLimits,
    build_registry,
)
from app.modules.knowledge.extraction.ocr import OcrEngine, OcrReader, TesseractOcrEngine


def _local_engine(config: Any) -> OcrEngine:
    return TesseractOcrEngine(config.KNOWLEDGE_OCR_LANGUAGES)


# The seam for a managed provider: add "azure" / "textract" here with its own OcrEngine adapter (and its tests).
OCR_PROVIDERS: dict[str, Callable[[Any], OcrEngine]] = {"local": _local_engine}


def build_ocr_engine(config: Any) -> OcrEngine:
    try:
        factory = OCR_PROVIDERS[config.KNOWLEDGE_OCR_PROVIDER]
    except KeyError as exc:
        raise ValueError(f"Unknown KNOWLEDGE_OCR_PROVIDER {config.KNOWLEDGE_OCR_PROVIDER!r}") from exc
    return factory(config)


def build_document_extraction(config: Any, *, engine: OcrEngine | None = None) -> DocumentExtraction:
    """From settings (`app.core.config.Settings` or anything with the same KNOWLEDGE_OCR_* attributes)."""
    reader = None
    if config.KNOWLEDGE_OCR_ENABLED:
        reader = OcrReader(
            engine or build_ocr_engine(config),
            page_timeout=config.KNOWLEDGE_OCR_TIMEOUT_SECONDS,
            total_timeout=config.KNOWLEDGE_OCR_TOTAL_TIMEOUT_SECONDS,
            max_concurrency=config.KNOWLEDGE_OCR_MAX_CONCURRENCY,
            max_pixels=config.KNOWLEDGE_OCR_MAX_PIXELS,
        )
    limits = ExtractionLimits(
        max_ocr_pages=config.KNOWLEDGE_OCR_MAX_PAGES,
        min_confidence=config.KNOWLEDGE_OCR_MIN_CONFIDENCE,
        max_pixels=config.KNOWLEDGE_OCR_MAX_PIXELS,
    )
    return DocumentExtraction(build_registry(reader, limits), max_pixels=config.KNOWLEDGE_OCR_MAX_PIXELS)


@lru_cache
def get_document_extraction() -> DocumentExtraction:
    from app.core.config import settings

    return build_document_extraction(settings)
