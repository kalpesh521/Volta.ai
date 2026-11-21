"""
Cosine similarity and the compact vector encoding the stores use. Pure functions.

Vectors are stored as base64 float32: a 1,536-wide vector is 8 KB as base64 instead of about 30 KB as JSON text, which
matters because a lookup reads every entry of its scope.
"""
from __future__ import annotations

import base64
import math
import struct
from collections.abc import Sequence


def norm(vector: Sequence[float]) -> float:
    return math.sqrt(sum(v * v for v in vector))


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """Cosine similarity, 0.0 for vectors of different width or with no length (nothing to compare)."""
    if len(a) != len(b) or not a:
        return 0.0
    na, nb = norm(a), norm(b)
    if na == 0.0 or nb == 0.0:
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=True)) / (na * nb)


def pack(vector: Sequence[float]) -> str:
    return base64.b64encode(struct.pack(f"<{len(vector)}f", *vector)).decode("ascii")


def unpack(encoded: str) -> list[float]:
    raw = base64.b64decode(encoded.encode("ascii"))
    return list(struct.unpack(f"<{len(raw) // 4}f", raw))
