"""
Numeric grounding: every number in an LLM answer must trace back to the facts.

The assistant's rule is "the LLM explains, code calculates". The prompt asks the
model not to invent numbers; this module checks that it obeyed. An answer number
is grounded when it is a rounding (or truncation) of a number the model was
given, optionally in another unit (kW/W, fraction/percent, seconds/minutes/hours).

Clock times (`10:30`, `3 PM`) are checked too: a time must appear in the facts (an optimiser window, sunrise, an
analytics reason) or in the question. An `HH:MM` must match exactly; an hour-only time ("around 11 AM") may be the
nearest hour of a fact time. Timestamps in the facts count at their own wall-clock time and, when they are UTC, at
Indian time as well, because answers speak in the home's local time.

What is deliberately NOT checked, because it carries no energy claim:
  * dates (`2026-11-09`) and four-digit years
  * unit-less whole numbers up to 10 (counts and ordinals: "2 devices", "step 1")

Pure Python and no I/O, so it is cheap enough to run on every answer.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

# The answer's text fields (summary first). Kept literal, not imported from `answers`, so this module stays import-free.
_ANSWER_FIELDS = ("summary", "observation", "explanation", "recommendation", "estimated_impact")
_LOCAL_OFFSET = timezone(timedelta(hours=5, minutes=30))  # IST: the homes this assistant serves
_HOUR_ROUNDING_MINUTES = 30
_MINUTES_PER_DAY = 24 * 60
_SMALL_INTEGER_LIMIT = 10
_YEAR_RANGE = range(1900, 2101)
_EPSILON = 1e-9

# Dates and timestamps are blanked before numbers are scanned.
_ISO_DATETIME = re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?")

_NUMBER = re.compile(
    r"""
    (?<![\w.])                                  # not inside a word, an id like E04, or a longer number
    (?P<int>\d{1,3}(?:,\d{3})+|\d+)             # 1,250 or 1250
    (?:\.(?P<frac>\d+))?
    (?P<clock>:\d{2}(?::\d{2})?)?               # 10:30 or 10:30:15
    \s*
    (?P<unit>
        (?:kilowatt[\s-]?hours?|kilowatts?|kwh|kwp|kw|watts?|wh|wp|w
          |hours?|hrs?|h|minutes?|mins?|min|seconds?|secs?|s
          |days?|a\.?m\.?|p\.?m\.?)(?![A-Za-z])
        |%
    )?
    """,
    re.IGNORECASE | re.VERBOSE,
)
_CLOCK = re.compile(
    r"(?<![\w.:])(?P<h>\d{1,2}):(?P<m>[0-5]\d)(?::[0-5]\d)?(?:\s*(?P<ap>[ap])\.?m\.?(?![A-Za-z]))?",
    re.IGNORECASE,
)
_HOUR_KEY = re.compile(r"(?:^|_)hour(?:_(?:start|end|from|to))?$|^(?:start|end|from|to)_hour$", re.IGNORECASE)
_HOUR_ONLY = re.compile(r"(?<![\w.:])(?P<h>\d{1,2})\s*(?P<ap>[ap])\.?m\.?(?![A-Za-z])", re.IGNORECASE)
_CURRENCY_BEFORE = re.compile(r"(?:₹|\brs\.?|\binr)\s*$", re.IGNORECASE)
_FACT_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")

# Which fact values an answer number in a given unit may have come from.
_UNIT_FAMILY: dict[str, str] = {
    "w": "watt", "watt": "watt", "watts": "watt", "wh": "watt", "wp": "watt",
    "kw": "kilowatt", "kwh": "kilowatt", "kwp": "kilowatt", "kilowatt": "kilowatt", "kilowatts": "kilowatt",
    "%": "percent",
    "h": "hours", "hr": "hours", "hrs": "hours", "hour": "hours", "hours": "hours",
    "min": "minutes", "mins": "minutes", "minute": "minutes", "minutes": "minutes",
    "s": "seconds", "sec": "seconds", "secs": "seconds", "second": "seconds", "seconds": "seconds",
    "day": "days", "days": "days",
}
# Facts are stored in kW/kWh and as percent values, so only the conversions the model can
# legitimately make are allowed. Reverse ones (W to kW, fraction to percent) would only add
# coincidental matches.
_FACTORS: dict[str, tuple[float, ...]] = {
    "watt": (1.0, 1000.0),                    # facts are kW, answer says W
    "hours": (1.0, 1 / 60, 1 / 3600),         # facts may be minutes or seconds
    "minutes": (1.0, 60.0, 1 / 60),           # facts may be hours or seconds
    "seconds": (1.0, 60.0, 3600.0),
    "days": (1.0, 1 / 24),
}
_DEFAULT_FACTORS = (1.0,)


@dataclass(frozen=True)
class GroundingResult:
    checked: int
    ungrounded: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.ungrounded


@dataclass(frozen=True)
class _Claim:
    text: str
    value: float
    decimals: int
    family: str | None


def collect_fact_numbers(*sources: Any) -> frozenset[float]:
    """Every number reachable in the given JSON-like structures, including numbers inside strings."""
    found: set[float] = set()
    for source in sources:
        _walk(source, found)
    return frozenset(found)


def check_grounding(
    answer: Mapping[str, Any],
    *,
    facts: Iterable[Any],
    question: str = "",
) -> GroundingResult:
    """
    Check the answer's text fields against `facts` (what the model was shown) and the user's
    own question (a number or time the user typed may be repeated back).
    """
    sources = (*facts, question)
    allowed = collect_fact_numbers(*sources)
    texts = [str(answer.get(name) or "") for name in _ANSWER_FIELDS]
    claims = [claim for text in texts for claim in _extract_claims(text)]
    ungrounded = [claim.text for claim in claims if not _is_grounded(claim, allowed)]
    times = [claim for text in texts for claim in _extract_times(text)]
    if times:
        allowed_times = collect_fact_times(*sources)
        ungrounded.extend(claim.text for claim in times if not _time_is_grounded(claim, allowed_times))
    return GroundingResult(checked=len(claims) + len(times), ungrounded=tuple(dict.fromkeys(ungrounded)))


@dataclass(frozen=True)
class _TimeClaim:
    text: str
    minutes: int  # minutes after midnight
    exact: bool  # True for HH:MM, False for an hour alone ("3 PM")


def _to_24h(hour: int, ampm: str | None) -> int | None:
    if ampm:
        if not 1 <= hour <= 12:
            return None
        return hour % 12 + (12 if ampm.lower() == "p" else 0)
    return hour if 0 <= hour <= 24 else None


def _extract_times(text: str) -> list[_TimeClaim]:
    scrubbed = _ISO_DATETIME.sub(" ", text)
    found: list[_TimeClaim] = []
    for match in _CLOCK.finditer(scrubbed):
        hour = _to_24h(int(match.group("h")), match.group("ap"))
        if hour is not None:
            found.append(_TimeClaim(match.group().strip().rstrip("."), (hour * 60 + int(match.group("m"))) % _MINUTES_PER_DAY, True))
    for match in _HOUR_ONLY.finditer(_CLOCK.sub(" ", scrubbed)):
        hour = _to_24h(int(match.group("h")), match.group("ap"))
        if hour is not None:
            found.append(_TimeClaim(match.group().strip().rstrip("."), hour * 60, False))
    return found


def collect_fact_times(*sources: Any) -> frozenset[int]:
    """Every wall-clock time (minutes after midnight) written in the given JSON-like structures."""
    found: set[int] = set()
    for source in sources:
        _walk_times(source, found)
    return frozenset(found)


def _walk_times(node: Any, out: set[int]) -> None:
    if isinstance(node, str):
        for match in _ISO_DATETIME.finditer(node):
            _add_timestamp(match.group(), out)
        out.update(claim.minutes for claim in _extract_times(node) if claim.exact)
    elif isinstance(node, Mapping):
        for key, value in node.items():
            if _HOUR_KEY.search(str(key)) and isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 24:
                out.add(value * 60)  # an hour stored as a number ("start_hour": 18 allows 18:00)
            else:
                _walk_times(value, out)
    elif isinstance(node, (list, tuple, set, frozenset)):
        for value in node:
            _walk_times(value, out)


def _add_timestamp(text: str, out: set[int]) -> None:
    if not re.search(r"[T ]\d{2}:\d{2}", text):
        return  # a date alone
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return
    out.add(stamp.hour * 60 + stamp.minute)
    if stamp.tzinfo is not None and stamp.utcoffset() == timedelta(0):
        local = stamp.astimezone(_LOCAL_OFFSET)
        out.add(local.hour * 60 + local.minute)


def _time_is_grounded(claim: _TimeClaim, allowed: frozenset[int]) -> bool:
    if claim.exact:
        return claim.minutes in allowed or (claim.minutes == 0 and _MINUTES_PER_DAY in allowed)
    return any(
        min(abs(claim.minutes - fact), _MINUTES_PER_DAY - abs(claim.minutes - fact)) <= _HOUR_ROUNDING_MINUTES
        for fact in allowed
    )


def _walk(node: Any, out: set[float]) -> None:
    if node is None or isinstance(node, bool):
        return
    if isinstance(node, (int, float)):
        out.add(abs(float(node)))
    elif isinstance(node, str):
        for match in _FACT_NUMBER.finditer(_ISO_DATETIME.sub(lambda m: _digits_of(m.group()), node)):
            out.add(float(match.group().replace(",", "")))
    elif isinstance(node, Mapping):
        for value in node.values():
            _walk(value, out)
    elif isinstance(node, (list, tuple, set, frozenset)):
        for value in node:
            _walk(value, out)


def _digits_of(timestamp: str) -> str:
    """Keep a timestamp's digits as separate numbers so '2026-11-09' allows 2026, 11 and 9."""
    return " ".join(re.findall(r"\d+", timestamp))


def _extract_claims(text: str) -> list[_Claim]:
    scrubbed = _ISO_DATETIME.sub(" ", text)
    claims: list[_Claim] = []
    for match in _NUMBER.finditer(scrubbed):
        unit = (match.group("unit") or "").lower().replace(" ", "").replace("-", "")
        if match.group("clock") or re.fullmatch(r"[ap]\.?m\.?", unit):
            continue  # a time of day

        integer, fraction = match.group("int"), match.group("frac")
        value = float(f"{integer.replace(',', '')}.{fraction}" if fraction else integer.replace(",", ""))
        family = _UNIT_FAMILY.get(unit)
        has_unit = bool(unit) or bool(_CURRENCY_BEFORE.search(scrubbed[: match.start()]))
        if not has_unit and fraction is None:
            whole = int(value)
            if whole <= _SMALL_INTEGER_LIMIT or whole in _YEAR_RANGE:
                continue
        claims.append(
            _Claim(
                text=scrubbed[match.start() : match.end()].strip(),
                value=value,
                decimals=len(fraction) if fraction else 0,
                family=family,
            )
        )
    return claims


def _is_grounded(claim: _Claim, allowed: frozenset[float]) -> bool:
    factors = _FACTORS.get(claim.family or "", _DEFAULT_FACTORS)
    return any(_is_rounding_of(claim, fact * factor) for fact in allowed for factor in factors)


def _is_rounding_of(claim: _Claim, source: float) -> bool:
    """True when `claim` is `source` rounded (half up) or truncated to the claim's precision."""
    if abs(source - claim.value) < _EPSILON:
        return True
    try:
        exact = Decimal(repr(source))
    except InvalidOperation:
        return False
    step = Decimal(1).scaleb(-claim.decimals)
    return any(
        abs(float(exact.quantize(step, rounding=mode)) - claim.value) < _EPSILON
        for mode in (ROUND_HALF_UP, ROUND_DOWN)
    )
