"""
OCR: a port (`OcrEngine`), the local Tesseract adapter, and `OcrReader`, which applies the time budget, the
concurrency cap, orientation correction and preprocessing around whichever engine is plugged in.

Only `TesseractOcrEngine` exists. A managed provider (Azure Document Intelligence, AWS Textract) would be another
`OcrEngine` registered under its own `KNOWLEDGE_OCR_PROVIDER` name; bills hold a name, an address and a consumer
number, so the default keeps them on this machine.
"""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from PIL import Image

from app.core.metrics import OCR_PAGE_SECONDS
from app.modules.knowledge.extraction.errors import OcrTimeoutError, OcrUnavailableError, UnreadableFileError
from app.modules.knowledge.extraction.images import DEFAULT_MAX_PIXELS, prepare_for_ocr
from app.modules.knowledge.extraction.types import ExtractionMethod, PageText

logger = logging.getLogger("volta.knowledge.ocr")

Clock = Callable[[], float]
UNAVAILABLE_MESSAGE = "Reading photos is not available right now. Upload the PDF from your electricity board instead."
BUSY_MESSAGE = "We're reading a lot of photos right now. Try again in a minute."
# Tesseract's OSD confidence for the 0/90/180/270 decision; below this the photo is read as it is.
OSD_MIN_CONFIDENCE = 2.0
OSD_LANGUAGE = "osd"
_TESSERACT_CONFIG = "--oem 1 --psm 3"  # LSTM engine, automatic page segmentation
_OSD_CONFIG = "--psm 0"
_TIMEOUT_MARKER = "timeout"  # pytesseract raises RuntimeError("Tesseract process timeout")
# Devanagari digits in a Hindi/Marathi bill become ASCII so the bill-field parser and lexical search see one form.
_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


@dataclass(frozen=True)
class OcrOutput:
    text: str
    confidence: float | None  # mean word confidence 0-100, None when no word was found


class OcrEngine(Protocol):
    """The port. Implementations are synchronous and CPU or network bound: callers run them in a worker thread."""

    def ensure_available(self) -> None:
        """Raise OcrUnavailableError if this engine cannot run (binary, language pack or credentials missing)."""

    def recognize(self, image: Image.Image, *, timeout_seconds: float) -> OcrOutput: ...

    def detect_rotation(self, image: Image.Image, *, timeout_seconds: float) -> int | None:
        """Degrees to rotate clockwise to make the page upright, or None when unsure or unsupported."""


# ------------------------------------------------------------------------------------------- tesseract adapter


def assemble_text(data: Mapping[str, Sequence[object]]) -> OcrOutput:
    """
    Text and mean confidence from pytesseract's `image_to_data` dictionary. Words are joined by line, lines by
    newline, and paragraphs are separated by a blank line so the chunker and the bill parser see the layout.
    """
    lines: dict[tuple[int, int, int], list[str]] = {}
    confidences: list[float] = []
    for index, raw_word in enumerate(data.get("text", [])):
        word = str(raw_word).strip()
        confidence = float(data["conf"][index])  # type: ignore[arg-type]
        if not word or confidence < 0:
            continue
        key = (int(data["block_num"][index]), int(data["par_num"][index]), int(data["line_num"][index]))  # type: ignore[arg-type]
        lines.setdefault(key, []).append(word.translate(_DEVANAGARI_DIGITS))
        confidences.append(confidence)
    text = _join_lines(lines)
    mean = round(sum(confidences) / len(confidences), 1) if confidences else None
    return OcrOutput(text=text, confidence=mean)


def _join_lines(lines: dict[tuple[int, int, int], list[str]]) -> str:
    parts: list[str] = []
    previous_paragraph: tuple[int, int] | None = None
    for block, paragraph, line in sorted(lines):
        if previous_paragraph is not None and (block, paragraph) != previous_paragraph:
            parts.append("")
        parts.append(" ".join(lines[(block, paragraph, line)]))
        previous_paragraph = (block, paragraph)
    return "\n".join(parts).strip()


class TesseractOcrEngine:
    """Local Tesseract through pytesseract. Availability is probed once per process and cached."""

    def __init__(self, languages: str, *, command: str | None = None) -> None:
        self._languages = languages
        self._command = command
        self._probe_lock = threading.Lock()
        self._problem: str | None = None
        self._osd = False
        self._probed = False

    @property
    def required_languages(self) -> list[str]:
        return [code for code in self._languages.split("+") if code]

    def ensure_available(self) -> None:
        if self.problem() is not None:
            raise OcrUnavailableError(UNAVAILABLE_MESSAGE)

    def problem(self) -> str | None:
        """What is missing (for logs and preflight, never shown to a homeowner), or None when OCR can run."""
        self._probe()
        return self._problem

    def recognize(self, image: Image.Image, *, timeout_seconds: float) -> OcrOutput:
        import pytesseract

        data = self._run(
            lambda: pytesseract.image_to_data(
                image,
                lang=self._languages,
                config=_TESSERACT_CONFIG,
                output_type=pytesseract.Output.DICT,
                timeout=timeout_seconds,
            )
        )
        return assemble_text(data)

    def detect_rotation(self, image: Image.Image, *, timeout_seconds: float) -> int | None:
        import pytesseract

        self._probe()
        if not self._osd:
            return None
        try:
            osd = self._run(
                lambda: pytesseract.image_to_osd(
                    image, config=_OSD_CONFIG, output_type=pytesseract.Output.DICT, timeout=timeout_seconds
                )
            )
        except UnreadableFileError:  # "Too few characters to detect orientation": read the page as it is
            return None
        if float(osd.get("orientation_conf", 0.0)) < OSD_MIN_CONFIDENCE:
            return None
        return int(osd.get("rotate", 0)) % 360 or None

    def _run(self, call: Callable[[], dict]) -> dict:
        import pytesseract

        if self._command:
            pytesseract.pytesseract.tesseract_cmd = self._command
        try:
            return call()
        except pytesseract.TesseractNotFoundError as exc:
            raise OcrUnavailableError(UNAVAILABLE_MESSAGE) from exc
        except pytesseract.TesseractError as exc:
            raise UnreadableFileError("Tesseract could not read the image.") from exc
        except RuntimeError as exc:
            if _TIMEOUT_MARKER in str(exc).lower():
                raise OcrTimeoutError("OCR took longer than its time budget.") from exc
            raise

    def _probe(self) -> None:
        with self._probe_lock:
            if self._probed:
                return
            self._probed = True
            self._problem, self._osd = self._inspect()
            if self._problem is not None:
                logger.warning("OCR unavailable: %s. Photo uploads are refused until this is fixed.", self._problem)

    def _inspect(self) -> tuple[str | None, bool]:
        import pytesseract

        if self._command:
            pytesseract.pytesseract.tesseract_cmd = self._command
        try:
            installed = set(pytesseract.get_languages(config=""))
        except (pytesseract.TesseractNotFoundError, pytesseract.TesseractError, OSError):
            return "the tesseract binary was not found (install tesseract-ocr)", False
        missing = [code for code in self.required_languages if code not in installed]
        if missing:
            packs = " ".join(f"tesseract-ocr-{code}" for code in missing)
            return f"language pack(s) {', '.join(missing)} missing (install {packs})", False
        return None, OSD_LANGUAGE in installed


# ------------------------------------------------------------------------------------------- the reader


class OcrReader:
    """
    Reads page images through an engine within a time budget: `page_timeout` per page and `total_timeout` for the
    document. At most `max_concurrency` documents are OCR'd at once per process; a request that cannot get a slot
    within the total budget is refused as busy rather than queueing without bound.
    """

    def __init__(
        self,
        engine: OcrEngine,
        *,
        page_timeout: float,
        total_timeout: float,
        max_concurrency: int,
        max_pixels: int = DEFAULT_MAX_PIXELS,
        clock: Clock = time.monotonic,
    ) -> None:
        self._engine = engine
        self._page_timeout = page_timeout
        self._total_timeout = total_timeout
        self._slots = threading.BoundedSemaphore(max(1, max_concurrency))
        self._max_pixels = max_pixels
        self._clock = clock

    def ensure_available(self) -> None:
        self._engine.ensure_available()

    def read(self, pages: Iterable[tuple[int, Image.Image]]) -> list[PageText]:
        """OCR each (page number, image). Raises OcrUnavailableError, OcrTimeoutError or UnreadableFileError."""
        self._engine.ensure_available()
        deadline = self._clock() + self._total_timeout
        if not self._slots.acquire(timeout=self._total_timeout):
            raise OcrUnavailableError(BUSY_MESSAGE)
        try:
            return [self._read_page(number, image, deadline) for number, image in pages]
        finally:
            self._slots.release()

    def _read_page(self, number: int, image: Image.Image, deadline: float) -> PageText:
        started = self._clock()
        prepared = prepare_for_ocr(image, max_pixels=self._max_pixels)
        upright = self._upright(prepared, deadline)
        output = self._engine.recognize(upright, timeout_seconds=self._budget(deadline))
        OCR_PAGE_SECONDS.observe(max(0.0, self._clock() - started))
        return PageText(number, output.text, ExtractionMethod.OCR, output.confidence)

    def _upright(self, image: Image.Image, deadline: float) -> Image.Image:
        rotate = self._engine.detect_rotation(image, timeout_seconds=self._budget(deadline))
        if not rotate:
            return image
        return image.rotate(-rotate, expand=True)  # PIL rotates counter-clockwise; the engine reports clockwise

    def _budget(self, deadline: float) -> float:
        remaining = deadline - self._clock()
        if remaining <= 0:
            raise OcrTimeoutError("OCR took longer than its time budget.")
        return min(self._page_timeout, remaining)
