"""
Pull structured fields out of the text of an Indian electricity bill.

Policy: missing fields stay null. The assistant quotes these database values
and uses retrieval only as supporting text, so a regex miss is better than a
guess. Concretely:

- Every value must sit right after a recognised label (same line, or the very
  next line). Free-floating numbers are never picked up, except a bare
  "NNN kWh" as the last resort for billed units.
- Labels are tried in priority order. For the amount, "net amount payable"
  beats "total amount payable", which beats "amount payable", which beats
  "bill amount". The "after due date" / late-payment amount is only a fallback.
  Amounts for a previous bill, a paid bill or arrears are never returned.
- Meter READINGS (previous/current reading) are never treated as consumption.
- Dates are read day-first (Indian convention). Impossible dates, reversed
  billing periods and periods longer than a year are dropped.
- The tariff category is a short code such as "LT-I(B) Residential"; text that
  does not look like a tariff code is dropped rather than stored.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, fields
from datetime import date

# ---------------------------------------------------------------- building blocks

_CUR = r"(?:₹|rs\.?|inr|rupees)"
# A separator between label and value; the value may be on the next line.
_SEP = r"[ \t]*[:\-–=]?[ \t]*(?:\r?\n[ \t]*[:\-–=]?[ \t]*)?"
# A number with optional Indian/Western comma grouping and decimals. The
# lookahead rejects the front part of a date or a longer number.
_NUM = r"(?P<v>(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?)(?![\d.,\-/]*\d)"
# Optional bits a label may carry before its value: "(Rs.)", "@ 16%", "before due date".
_MONEY_TAIL = (
    r"(?:[ \t]*\([ \t]*" + _CUR + r"[ \t]*\))?"
    r"(?:[ \t]*@?[ \t]*\(?[ \t]*\d{1,2}(?:\.\d+)?[ \t]*%[ \t]*\)?)?"
    r"(?:[ \t]+(?:on[ \t]+or[ \t]+)?(?:before|by|within)[ \t]+(?:the[ \t]+)?due[ \t]+date)?"
)
_UNIT_TAIL = r"(?:[ \t]*\([ \t]*(?:kwh|units?)[ \t]*\))?"

_MON = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DATE = (
    r"(?<!\d)(?:\d{1,2}[\-/.]\d{1,2}[\-/.](?:\d{4}|\d{2})"
    r"|\d{1,2}[ \t\-/.]*" + _MON + r"[ \t\-/.,']*(?:\d{4}|\d{2}))(?!\d)"
)
_DATE_NUMERIC = re.compile(r"(\d{1,2})[\-/.](\d{1,2})[\-/.](\d{4}|\d{2})")
_DATE_MONTH = re.compile(r"(\d{1,2})[ \t\-/.]*([a-z]{3})[a-z]*\.?[ \t\-/.,']*(\d{4}|\d{2})", re.I)
_MONTHS = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), start=1
)}
_MAX_PERIOD_DAYS = 366


def _money(label: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + label + r")" + _MONEY_TAIL + _SEP + r"(?:" + _CUR + r"[ \t]*)?" + _NUM, re.I)


def _units(label: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + label + r")" + _UNIT_TAIL + _SEP + _NUM, re.I)


def _dated(label: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + label + r")" + _SEP + r"(?P<v>" + _DATE + r")", re.I)


# ---------------------------------------------------------------- amounts

# Priority order; within a tier the first acceptable match in the text wins.
_AMOUNT_TIERS: tuple[re.Pattern[str], ...] = (
    _money(r"net[ \t]+amount[ \t]+(?:payable|due)|net[ \t]+payable(?:[ \t]+amount)?"),
    _money(r"total[ \t]+amount[ \t]+payable|total[ \t]+payable(?:[ \t]+amount)?"),
    _money(r"total[ \t]+amount[ \t]+due"),
    _money(r"amount[ \t]+payable|payable[ \t]+amount|amount[ \t]+due"),
    _money(r"(?:current[ \t]+|total[ \t]+)?bill[ \t]+amount"),
    _money(r"total[ \t]+amount"),
)
# Only used when no tier above matched.
_AMOUNT_LATE = (
    _money(
        r"amount[ \t]+(?:payable[ \t]+)?after[ \t]+(?:the[ \t]+)?due[ \t]+date"
        r"|after[ \t]+due[ \t]+date[ \t]+amount(?:[ \t]+payable)?"
        r"|late[ \t]+payment[ \t]+amount"
    ),
)
# Words just before a label that mean it is not the amount for this bill.
_AMOUNT_REJECT = re.compile(r"\b(?:paid|previous|prev|last|arrears?|late|after)\b", re.I)

_FIXED = (_money(r"fixed[ \t]*(?:(?:/|&|and)[ \t]*demand[ \t]*)?charges?"),)
_DUTY = (_money(r"elec(?:tricity|t)?\.?[ \t]*duty"),)

# ---------------------------------------------------------------- units

_IMPORT = (_units(
    r"imp(?:ort(?:ed)?)?\.?[ \t]*(?:units?|energy|kwh|consumption)|units?[ \t]+imported|energy[ \t]+imported"
),)
_EXPORT = (_units(
    r"exp(?:ort(?:ed)?)?\.?[ \t]*(?:units?|energy|kwh)|units?[ \t]+exported|energy[ \t]+exported"
),)
_NET = (_units(r"net[ \t]+(?:billed[ \t]+)?units?|net[ \t]+(?:energy|consumption)"),)
_BILLED_TIERS: tuple[re.Pattern[str], ...] = (
    _units(r"units?[ \t]+billed|billed[ \t]+(?:units?|consumption|energy)"),
    _NET[0],
    _units(r"(?:total[ \t]+)?units?[ \t]+consumed|(?:total[ \t]+)?consumption"),
    _units(r"units?"),
    re.compile(r"(?<![\w.,])" + _NUM + r"[ \t]*kwh\b", re.I),
)
_UNITS_REJECT = re.compile(
    r"\b(?:reading|rdg|read|import|imp|export|exp|previous|prev|last|avg|average|solar|generation|meter)\b",
    re.I,
)

# ---------------------------------------------------------------- load

_KW = r"k\.?(?:w|va)\b"
_LOAD_TIERS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.I)
    for label in (r"sanct(?:ioned|\.)?[ \t]*load", r"contract[ \t]+demand", r"connected[ \t]+load")
    for pattern in (
        r"\b" + label + _SEP + _NUM + r"[ \t]*" + _KW,
        r"\b" + label + r"[ \t]*(?:in[ \t]*)?\([ \t]*" + _KW + r"[ \t]*\)" + _SEP + _NUM,
    )
)

# ---------------------------------------------------------------- dates

_RANGE = r"(?P<a>" + _DATE + r")[ \t]*(?:to|till|upto|-|–|—)[ \t]*(?P<b>" + _DATE + r")"
_PERIOD = (
    re.compile(
        r"\b(?:bill(?:ing)?[ \t]+(?:period|cycle)|period(?:[ \t]+of[ \t]+(?:bill(?:ing)?|supply|consumption))?)"
        + _SEP + r"(?:from[ \t]*[:\-]?[ \t]*)?" + _RANGE,
        re.I,
    ),
    re.compile(r"\bfrom[ \t]*[:\-]?[ \t]*(?P<a>" + _DATE + r")[ \t,]*to[ \t]*[:\-]?[ \t]*(?P<b>" + _DATE + r")", re.I),
)
_READING_DATE_TAIL = r"\.?[ \t]*(?:meter[ \t]+)?(?:reading|rdg\.?|read)?[ \t]*(?:date|dt\.?)?"
_PREV_READING = _dated(r"prev(?:ious)?" + _READING_DATE_TAIL)
_CURR_READING = _dated(r"(?:curr(?:ent)?|pres(?:ent)?)" + _READING_DATE_TAIL)
_BILL_DATE = (_dated(
    r"bill(?:ing)?[ \t]+(?:issue[ \t]+)?date|date[ \t]+of[ \t]+(?:bill|issue)|bill[ \t]+dt\.?|issue[ \t]+date"
),)

# ---------------------------------------------------------------- tariff

_TARIFF = re.compile(
    r"\b(?:tariff(?:[ \t]*(?:category|type|code|class|cat\.?))?|(?:consumer|supply)[ \t]+(?:category|class))"
    r"[ \t]*[:\-–=]?[ \t]*(?P<v>[A-Za-z0-9][A-Za-z0-9()/\-.& \t]*)",
    re.I,
)
_TARIFF_COLUMN = re.compile(r"\t| {2,}")
_TARIFF_STOP = re.compile(
    r"\s(?:sanct\w*|load|meter|bill\w*|consumer|units?|amount|date|due|reading|connected|contract|"
    r"category|account|a/c|period|from|tariff|address|name|no\.?|number|mobile)\b",
    re.I,
)
_TARIFF_LOOKS_REAL = re.compile(
    r"\d|\b(?:lt|ht|lv|hv|lmv|res\w*|dom\w*|commercial|industrial|agri\w*|bpl|general|non)\b", re.I
)
_TARIFF_GENERIC = {"category", "type", "code", "cat", "class", "tariff", "na", "n/a", "nil", "none"}
_TARIFF_MAX = 30


@dataclass(frozen=True)
class BillFields:
    units_kwh: float | None
    tariff_category: str | None
    sanctioned_load_kw: float | None
    amount_inr: float | None
    billing_period_from: date | None = None
    billing_period_to: date | None = None
    bill_date: date | None = None
    import_units_kwh: float | None = None
    export_units_kwh: float | None = None
    net_units_kwh: float | None = None
    fixed_charge_inr: float | None = None
    electricity_duty_inr: float | None = None

    @property
    def any_found(self) -> bool:
        return any(getattr(self, field.name) is not None for field in fields(self))


def extract_bill_fields(text: str) -> BillFields:
    period_from, period_to = _billing_period(text)
    return BillFields(
        units_kwh=_number(_labelled(_BILLED_TIERS, text, _UNITS_REJECT)),
        tariff_category=_tariff(text),
        sanctioned_load_kw=_number(_labelled(_LOAD_TIERS, text)),
        amount_inr=_amount(text),
        billing_period_from=period_from,
        billing_period_to=period_to,
        bill_date=_parse_date(_labelled(_BILL_DATE, text)),
        import_units_kwh=_number(_labelled(_IMPORT, text)),
        export_units_kwh=_number(_labelled(_EXPORT, text)),
        net_units_kwh=_number(_labelled(_NET, text)),
        fixed_charge_inr=_number(_labelled(_FIXED, text, _AMOUNT_REJECT)),
        electricity_duty_inr=_number(_labelled(_DUTY, text, _AMOUNT_REJECT)),
    )


# ---------------------------------------------------------------- helpers

def _labelled(
    patterns: tuple[re.Pattern[str], ...], text: str, reject: re.Pattern[str] | None = None
) -> str | None:
    """The value of the first pattern (in priority order) whose label is acceptable."""
    for pattern in patterns:
        for match in pattern.finditer(text):
            if reject is None or not reject.search(_label_prefix(text, match.start())):
                return match.group("v")
    return None


def _label_prefix(text: str, start: int) -> str:
    """Words before a label in the same column (columns are split by 2+ spaces or tabs)."""
    line = text[text.rfind("\n", 0, start) + 1 : start]
    return re.split(r"\t| {2,}", line)[-1]


def _amount(text: str) -> float | None:
    value = _labelled(_AMOUNT_TIERS, text, _AMOUNT_REJECT)
    if value is None:
        value = _labelled(_AMOUNT_LATE, text, re.compile(r"\b(?:paid|previous|prev|last|arrears?)\b", re.I))
    return _number(value)


def _number(value: str | None) -> float | None:
    return float(value.replace(",", "")) if value is not None else None


def _parse_date(value: str | None) -> date | None:
    if value is None:
        return None
    value = value.strip()
    numeric = _DATE_NUMERIC.fullmatch(value)
    if numeric:
        day, month, year = int(numeric[1]), int(numeric[2]), numeric[3]
    else:
        named = _DATE_MONTH.fullmatch(value)
        month = _MONTHS.get(named[2].lower(), 0) if named else 0
        if not named or not month:
            return None
        day, year = int(named[1]), named[3]
    full_year = 2000 + int(year) if len(year) == 2 else int(year)
    if not 2000 <= full_year <= 2099:
        return None
    try:
        return date(full_year, month, day)
    except ValueError:
        return None


def _valid_period(start: date | None, end: date | None) -> bool:
    return start is not None and end is not None and 0 <= (end - start).days <= _MAX_PERIOD_DAYS


def _billing_period(text: str) -> tuple[date | None, date | None]:
    for pattern in _PERIOD:
        for match in pattern.finditer(text):
            start, end = _parse_date(match["a"]), _parse_date(match["b"])
            if _valid_period(start, end):
                return start, end
    start = _parse_date(_labelled((_PREV_READING,), text))
    end = _parse_date(_labelled((_CURR_READING,), text))
    if _valid_period(start, end):
        return start, end
    return None, None


def _tariff(text: str) -> str | None:
    for match in _TARIFF.finditer(text):
        token = _clean_tariff(match.group("v"))
        if token is not None:
            return token
    return None


def _clean_tariff(raw: str) -> str | None:
    token = _TARIFF_COLUMN.split(raw, maxsplit=1)[0]
    stop = _TARIFF_STOP.search(token)
    if stop:
        token = token[: stop.start()]
    token = token.strip(" \t.:-/,(&")
    if len(token) > _TARIFF_MAX:
        cut = token[:_TARIFF_MAX]
        token = cut.rsplit(" ", 1)[0] if " " in cut else cut
        token = token.strip(" \t.:-/,(&")
    if not re.search(r"[A-Za-z]", token) or token.lower() in _TARIFF_GENERIC:
        return None
    if not _TARIFF_LOOKS_REAL.search(token):
        return None
    return token
