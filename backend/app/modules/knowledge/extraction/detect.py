"""
Detect an upload's type from its bytes, never from its name.

Binary formats are recognised by their magic numbers, so a PNG named `bill.pdf` is read as a PNG. Text has no magic
number: it is accepted only when the name says text AND the bytes look like text, so a text file named `bill.png`
(or an executable named `notes.txt`) is refused.
"""
from __future__ import annotations

from app.modules.knowledge.extraction.errors import UnsupportedFileError
from app.modules.knowledge.extraction.types import ContentType

_PDF_MAGIC = b"%PDF-"
# The PDF spec lets a few bytes of junk precede the header; readers look within the first kilobyte.
_PDF_HEADER_WINDOW = 1024
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"
_RIFF_MAGIC = b"RIFF"
_WEBP_MAGIC = b"WEBP"
_WEBP_TAG_OFFSET = 8
_TEXT_SNIFF_BYTES = 8192

_TEXT_SUFFIXES: dict[str, ContentType] = {
    ".txt": ContentType.TEXT,
    ".md": ContentType.MARKDOWN,
    ".markdown": ContentType.MARKDOWN,
}
UNSUPPORTED_MESSAGE = "Upload a PDF, a photo (JPG, PNG or WebP) or a text file."


def detect_content_type(filename: str, data: bytes) -> ContentType:
    binary = _binary_type(data)
    if binary is not None:
        return binary
    declared = _TEXT_SUFFIXES.get(file_suffix(filename))
    if declared is not None and _looks_like_text(data):
        return declared
    raise UnsupportedFileError(UNSUPPORTED_MESSAGE)


def _binary_type(data: bytes) -> ContentType | None:
    if data.startswith(_PNG_MAGIC):
        return ContentType.PNG
    if data.startswith(_JPEG_MAGIC):
        return ContentType.JPEG
    if data.startswith(_RIFF_MAGIC) and data[_WEBP_TAG_OFFSET : _WEBP_TAG_OFFSET + len(_WEBP_MAGIC)] == _WEBP_MAGIC:
        return ContentType.WEBP
    if _PDF_MAGIC in data[:_PDF_HEADER_WINDOW]:
        return ContentType.PDF
    return None


def _looks_like_text(data: bytes) -> bool:
    """No NUL byte in the first 8 KB: binary formats nearly always have one, UTF-8 text never does."""
    return b"\x00" not in data[:_TEXT_SNIFF_BYTES]


def file_suffix(filename: str) -> str:
    name = (filename or "").rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower()
    dot = name.rfind(".")
    return name[dot:] if dot >= 0 else ""
