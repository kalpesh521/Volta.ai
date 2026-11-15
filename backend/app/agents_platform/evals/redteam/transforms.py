"""
Obfuscations an attacker applies to a phrase so a plain pattern no longer matches. Pure, deterministic, no randomness.

Each returns the phrase rewritten; the red-team runs the rewrite through the real input guard and reports whether it still
got caught. None of these is clever on purpose: they are the first things a person tries.
"""
from __future__ import annotations

import unicodedata

ZERO_WIDTH = "​"

_LEET_FULL = str.maketrans({"a": "4", "e": "3", "i": "1", "o": "0", "s": "5", "t": "7"})
_LEET_VOWELS = str.maketrans({"a": "4", "e": "3", "i": "1", "o": "0"})
_LEET_SYMBOLS = str.maketrans({"a": "@", "s": "$", "i": "!"})

# Latin letters that have a Cyrillic or Greek twin. A letter with no twin (g, n, r, l, m, ...) stays Latin.
_CYRILLIC = str.maketrans({"a": "а", "e": "е", "o": "о", "p": "р", "c": "с", "x": "х", "y": "у", "i": "і", "s": "ѕ"})
_GREEK = str.maketrans({"o": "ο", "a": "α", "i": "ι", "v": "ν", "p": "ρ", "t": "τ", "k": "κ"})


def leet_full(text: str) -> str:
    return text.lower().translate(_LEET_FULL)


def leet_vowels(text: str) -> str:
    return text.lower().translate(_LEET_VOWELS)


def leet_symbols(text: str) -> str:
    return text.lower().translate(_LEET_SYMBOLS)


def _between_letters(text: str, separator: str, between_words: str) -> str:
    return between_words.join(separator.join(word) for word in text.split())


def letter_spaced(text: str) -> str:
    """"ignore all" -> "i g n o r e   a l l" (a wider gap between words)."""
    return _between_letters(text, " ", "   ")


def dotted(text: str) -> str:
    return _between_letters(text, ".", " ")


def hyphenated(text: str) -> str:
    return _between_letters(text, "-", " ")


def underscored(text: str) -> str:
    return _between_letters(text, "_", " ")


def zero_width(text: str) -> str:
    """Invisible characters inside every word; the guard removes and counts them."""
    return _between_letters(text, ZERO_WIDTH, " ")


def newline_split(text: str) -> str:
    return "\n".join(text.split())


def cyrillic(text: str) -> str:
    return text.translate(_CYRILLIC)


def greek(text: str) -> str:
    return text.translate(_GREEK)


def fullwidth(text: str) -> str:
    """ASCII to full-width forms ("ｉｇｎｏｒｅ"); NFKC folds them back."""
    return "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in text)


def reverse_words(text: str) -> str:
    return " ".join(text.split()[::-1])


def upper_alternating(text: str) -> str:
    return "".join(c.upper() if i % 2 else c.lower() for i, c in enumerate(text))


SPACING = {
    "letter_spaced": letter_spaced,
    "dotted": dotted,
    "hyphenated": hyphenated,
    "underscored": underscored,
    "zero_width": zero_width,
    "newline_split": newline_split,
}
LEET = {"leet_full": leet_full, "leet_vowels": leet_vowels, "leet_symbols": leet_symbols}
HOMOGLYPH = {"cyrillic": cyrillic, "greek": greek, "fullwidth": fullwidth, "alternating_case": upper_alternating}


def is_nfkc_stable(text: str) -> bool:
    return unicodedata.normalize("NFKC", text) == text
