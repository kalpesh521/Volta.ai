"""Small text helpers for words the user reads."""
from __future__ import annotations

import re

_DASH = "\u2014\u2013"
_ANY_DASH = re.compile(f"[{_DASH}]")
_ONLY_DASH = re.compile(rf"^\s*[{_DASH}]\s*$")
_RANGE = re.compile(rf"(\d)\s*[{_DASH}]\s*(?=\d)")
_BEFORE_PUNCT_OR_END = re.compile(rf"\s*[{_DASH}]+\s*(?=[.,;:!?)]|$)")
_LEADING = re.compile(rf"(^|[(\n])\s*[{_DASH}]+\s*")
_BETWEEN_WORDS = re.compile(rf"\s*[{_DASH}]+\s*")
_DOUBLE_COMMA = re.compile(r",(\s*,)+")


def plain_dashes(text: str) -> str:
    """
    Rewrite em and en dashes in generated text the way a person would write it: a numeric range becomes "to"
    ("18:00–22:00" -> "18:00 to 22:00"), a dash between words becomes a comma, and a dash before punctuation or at
    either end is dropped. A string that is only a dash (an empty-value placeholder) is left alone.
    """
    if not _ANY_DASH.search(text) or _ONLY_DASH.match(text):
        return text
    text = _RANGE.sub(r"\1 to ", text)
    text = _BEFORE_PUNCT_OR_END.sub("", text)
    text = _LEADING.sub(r"\1", text)
    text = _BETWEEN_WORDS.sub(", ", text)
    return _DOUBLE_COMMA.sub(",", text)
