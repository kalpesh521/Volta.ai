"""
Image hygiene for uploaded photos (Pillow).

`sanitize_image` runs before a photo is stored or read: it checks the declared pixel count against a cap before any
pixel is decoded (decompression-bomb guard), applies the EXIF orientation, and re-encodes the pixels into a fresh
image so every piece of metadata (EXIF, GPS position, camera serial, ICC profile, XMP, text chunks) is gone.

`prepare_for_ocr` makes the working copy Tesseract reads: grayscale, and small photos upscaled to roughly the
300 DPI Tesseract is tuned for. It never touches the stored file.
"""
from __future__ import annotations

import warnings
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

from app.modules.knowledge.extraction.errors import ImageTooLargeError, UnreadableFileError
from app.modules.knowledge.extraction.types import ContentType

DEFAULT_MAX_PIXELS = 40_000_000
_PIL_FORMAT: dict[ContentType, str] = {
    ContentType.JPEG: "JPEG",
    ContentType.PNG: "PNG",
    ContentType.WEBP: "WEBP",
}
_REENCODE_QUALITY = 90  # JPEG/WebP: visually lossless for a document photo, and keeps the file near its upload size
_ALPHA_BACKGROUND = (255, 255, 255)  # a transparent bill scan is flattened onto white paper
# A bill photographed from 30 cm is about 1,000 px across at the short side; 300 DPI on an A5-A4 page is 1,750-2,480.
OCR_TARGET_SHORT_SIDE_PX = 1800
OCR_MAX_UPSCALE = 3.0


def sanitize_image(data: bytes, content_type: ContentType, *, max_pixels: int = DEFAULT_MAX_PIXELS) -> bytes:
    """The photo re-encoded in its own format with the orientation applied and no metadata at all."""
    image = decode_image(data, content_type, max_pixels=max_pixels)
    upright = ImageOps.exif_transpose(image)
    clean = _without_metadata(_normalise_mode(upright))
    buffer = BytesIO()
    clean.save(buffer, format=_PIL_FORMAT[content_type], **_save_options(content_type))
    return buffer.getvalue()


def decode_image(data: bytes, content_type: ContentType, *, max_pixels: int = DEFAULT_MAX_PIXELS) -> Image.Image:
    """Decode the first frame, refusing a pixel count above `max_pixels` before the pixels are decompressed."""
    expected = _PIL_FORMAT.get(content_type)
    if expected is None:
        raise UnreadableFileError(f"{content_type} is not an image type.")
    try:
        with warnings.catch_warnings():
            # Pillow's own bomb check is global state; ours is per call, so its warning is noise here.
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            image = Image.open(BytesIO(data), formats=[expected])
            width, height = image.size
            if width * height > max_pixels:
                raise ImageTooLargeError(width * height, max_pixels)
            image.load()
    except ImageTooLargeError:
        raise
    except Image.DecompressionBombError as exc:  # Pillow's own guard fires at open() above 2x its global cap
        raise ImageTooLargeError(None, max_pixels) from exc
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise UnreadableFileError("The image could not be decoded.") from exc
    return image


def prepare_for_ocr(image: Image.Image, *, max_pixels: int = DEFAULT_MAX_PIXELS) -> Image.Image:
    """Grayscale, upscaled (up to 3x, within the pixel cap) when the short side is below the OCR target."""
    gray = image.convert("L")
    scale = _ocr_scale(gray.size, max_pixels)
    if scale <= 1.0:
        return gray
    width, height = gray.size
    return gray.resize((round(width * scale), round(height * scale)), Image.Resampling.LANCZOS)


def _ocr_scale(size: tuple[int, int], max_pixels: int) -> float:
    width, height = size
    short_side = min(width, height)
    if short_side <= 0 or short_side >= OCR_TARGET_SHORT_SIDE_PX:
        return 1.0
    wanted = min(OCR_TARGET_SHORT_SIDE_PX / short_side, OCR_MAX_UPSCALE)
    within_cap = (max_pixels / (width * height)) ** 0.5
    return min(wanted, within_cap)


def _normalise_mode(image: Image.Image) -> Image.Image:
    """Grayscale stays grayscale; everything else becomes RGB, transparency flattened onto white."""
    if image.mode == "L":
        return image
    if image.mode in {"RGBA", "LA", "PA"} or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, _ALPHA_BACKGROUND)
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return image.convert("RGB")


def _without_metadata(image: Image.Image) -> Image.Image:
    """A new image built from the pixels alone: `info` (EXIF, ICC, XMP, PNG text) does not come along."""
    return Image.frombytes(image.mode, image.size, image.tobytes())


def _save_options(content_type: ContentType) -> dict[str, object]:
    if content_type is ContentType.PNG:
        return {"optimize": True}
    return {"quality": _REENCODE_QUALITY}
