"""
A home's own tariff (what the tariff settings screen saves) <-> the engine's `TariffTable`.

The grid config row stores plain values a homeowner can read off a bill: telescopic slabs, a fixed charge
(per kW of sanctioned load or per month), electricity duty %, FAC, ToD windows and how exports are settled.
`table_from_home` turns them into a validated `TariffTable`, so every rupee figure in the app (Overview
savings, chat, bill check, what-if) prices through the same calculator. `home_from_table` goes the other
way, for the DISCOM presets the settings screen pre-fills from.

ToD windows: the user lists the windows that differ from the normal rate (typically a discounted solar
window and a peak window). Overlaps are rejected; any hours they leave uncovered are filled with a
"normal" band at no adjustment, so the day is always covered exactly once (the engine's 24 h check).
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.agents_platform.agents.bill_tariff.models import (
    MINUTES_PER_DAY,
    ExportRules,
    Slab,
    TariffTable,
    TodBand,
)
from app.agents_platform.agents.bill_tariff.tables import (
    FLAT_TABLE_ID,
    TariffRegistry,
    TariffSelection,
    default_registry,
    table_for,
)

SettlementMode = Literal["net_metering", "net_billing", "gross_metering", "no_export"]
FixedChargeBasis = Literal["per_kw_month", "per_month"]
BillingCycle = Literal["monthly", "bimonthly"]
DutyBase = Literal["energy", "energy_fixed_fac"]

# Annual net-metering surplus is paid at roughly the DISCOM's average power purchase cost (APPC).
DEFAULT_SURPLUS_SETTLEMENT_INR = Decimal("3.00")
HOME_TABLE_ID = "home-tariff"
_HOME_SOURCE = "Your own tariff settings. Not an official tariff order: check them against your latest bill."
_HHMM = r"^(?:[01]\d|2[0-3]):[0-5]\d$|^24:00$"
METER_TO_SETTLEMENT: dict[str, SettlementMode] = {
    "Net metering": "net_metering",
    "Gross metering": "gross_metering",
    "No export": "no_export",
}

Rate = Annotated[Decimal, Field(ge=0, le=25, allow_inf_nan=False)]


class TariffConfigError(ValueError):
    """The saved tariff values do not make a valid tariff (message is safe to show the user)."""


class SlabIn(BaseModel):
    """One telescopic slab: units up to `upto_kwh` per month (None = everything above the previous slab)."""

    model_config = ConfigDict(extra="forbid")
    upto_kwh: Annotated[Decimal, Field(gt=0, le=100000, allow_inf_nan=False)] | None = None
    rate: Rate


class TodWindowIn(BaseModel):
    """A ToD window with a flat Rs/kWh adjustment on top of the slab rate (negative = rebate)."""

    model_config = ConfigDict(extra="forbid")
    label: Annotated[str, Field(min_length=1, max_length=32)]
    start: Annotated[str, Field(pattern=_HHMM)]
    end: Annotated[str, Field(pattern=_HHMM)]
    adjust_inr_per_kwh: Annotated[Decimal, Field(ge=-25, le=25, allow_inf_nan=False)]

    @field_validator("label")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Give the window a name")
        return v


class TariffDetail(BaseModel):
    """The optional detailed tariff fields (all may be absent: then the flat energy charge is used)."""

    model_config = ConfigDict(extra="forbid")
    slabs: Annotated[list[SlabIn], Field(max_length=10)] | None = None
    fixed_charge_inr: Annotated[Decimal, Field(ge=0, le=5000, allow_inf_nan=False)] | None = None
    fixed_charge_basis: FixedChargeBasis | None = None
    electricity_duty_pct: Annotated[Decimal, Field(ge=0, le=30, allow_inf_nan=False)] | None = None
    duty_on: DutyBase | None = None
    fac_inr_per_kwh: Annotated[Decimal, Field(ge=-5, le=5, allow_inf_nan=False)] | None = None
    tod_windows: Annotated[list[TodWindowIn], Field(max_length=8)] | None = None
    settlement_mode: SettlementMode | None = None
    surplus_settlement_inr_per_kwh: Annotated[Decimal, Field(ge=0, le=10, allow_inf_nan=False)] | None = None
    billing_cycle: BillingCycle | None = None
    tariff_preset: Annotated[str, Field(max_length=64)] | None = None


class HomeTariff(TariffDetail):
    """Everything needed to price a bill for one home."""

    energy_charge_inr_per_kwh: Rate
    export_credit_inr_per_kwh: Rate
    sanctioned_load_kw: Decimal | None = None
    meter_type: str | None = None
    discom: str | None = None

    @property
    def effective_settlement(self) -> SettlementMode:
        if self.settlement_mode is not None:
            return self.settlement_mode
        return METER_TO_SETTLEMENT.get(self.meter_type or "", "net_metering")


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _hhmm(minute: int) -> str:
    return "24:00" if minute == MINUTES_PER_DAY else f"{minute // 60:02d}:{minute % 60:02d}"


def _band_id(label: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:28] or "window"
    if not base[0].isalnum():
        base = f"w{base}"
    name, n = base, 2
    while name in taken:
        name, n = f"{base}_{n}", n + 1
    taken.add(name)
    return name


def tod_bands(windows: list[TodWindowIn]) -> list[TodBand]:
    """User windows -> bands covering the day exactly once (gaps become a 'normal' band at no adjustment)."""
    taken: set[str] = set()
    bands: list[TodBand] = []
    covered: list[tuple[int, int]] = []
    for w in windows:
        if _minutes(w.start) == _minutes(w.end):
            raise TariffConfigError(f"The '{w.label}' window starts and ends at the same time.")
        band = TodBand(name=_band_id(w.label, taken), start=w.start, end=w.end,
                       adjust_inr_per_kwh=w.adjust_inr_per_kwh)
        for start, end in band.intervals():
            if any(start < e and s < end for s, e in covered):
                raise TariffConfigError(f"The '{w.label}' window overlaps another window.")
            covered.append((start, end))
        bands.append(band)
    cursor = 0
    gaps: list[tuple[int, int]] = []
    for start, end in sorted(covered):
        if start > cursor:
            gaps.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < MINUTES_PER_DAY:
        gaps.append((cursor, MINUTES_PER_DAY))
    # A gap that runs to midnight and one that starts at midnight are the same overnight window.
    if len(gaps) >= 2 and gaps[0][0] == 0 and gaps[-1][1] == MINUTES_PER_DAY:
        first, last = gaps.pop(0), gaps.pop()
        gaps.append((last[0], first[1]))
    for start, end in gaps:
        bands.append(TodBand(name=_band_id("normal", taken), start=_hhmm(start), end=_hhmm(end)))
    return bands


def _slabs(home: HomeTariff) -> list[Slab]:
    if not home.slabs:
        return [Slab(up_to_units=None, rate=home.energy_charge_inr_per_kwh)]
    out = [Slab(up_to_units=s.upto_kwh, rate=s.rate) for s in home.slabs]
    if out[-1].up_to_units is not None:
        raise TariffConfigError("The last slab must have no upper limit (it prices everything above the others).")
    return out


def _export(home: HomeTariff) -> ExportRules:
    mode = home.effective_settlement
    if mode == "no_export":
        return ExportRules(mode="none")
    if mode == "net_metering":
        rate = home.surplus_settlement_inr_per_kwh
        return ExportRules(mode="net_metering", bank_units=True,
                           surplus_settlement_per_kwh=DEFAULT_SURPLUS_SETTLEMENT_INR if rate is None else rate)
    return ExportRules(mode=mode, credit_per_kwh=home.export_credit_inr_per_kwh)


def table_from_home(home: HomeTariff, *, on_date: date | None = None) -> TariffTable:
    """Validated engine table for this home. Raises `TariffConfigError` with a user-readable message."""
    per_kw = home.fixed_charge_basis == "per_kw_month"
    fixed = home.fixed_charge_inr or Decimal("0")
    try:
        return TariffTable(
            id=HOME_TABLE_ID,
            version="settings",
            discom=(home.discom or "home").strip() or "home",
            category="residential",
            effective_from=on_date or date(2000, 1, 1),
            slabs=_slabs(home),
            fixed_charge_per_month=Decimal("0") if per_kw else fixed,
            sanctioned_load_charge_per_kw=fixed if per_kw else None,
            tod_bands=tod_bands(home.tod_windows) if home.tod_windows else [],
            fuel_adjustment_per_kwh=max(Decimal("0"), home.fac_inr_per_kwh or Decimal("0")),
            duty_percent=home.electricity_duty_pct or Decimal("0"),
            duty_on=home.duty_on or "energy",
            billing_cycle=home.billing_cycle or "monthly",
            export=_export(home),
            source=_HOME_SOURCE,
            verified=False,
        )
    except ValidationError as exc:
        first = exc.errors()[0]
        raise TariffConfigError(_friendly(str(first.get("msg", "invalid tariff")))) from exc


def _friendly(message: str) -> str:
    text = message.removeprefix("Value error, ")
    if "strictly greater" in text:
        return "Each slab's upper limit must be higher than the one before it."
    if "open-ended" in text:
        return "Only the last slab may be open-ended."
    return text[:1].upper() + text[1:]


def validate_detail(home: HomeTariff) -> None:
    """Raise `TariffConfigError` if these values cannot be priced."""
    table_from_home(home)


# --------------------------------------------------------------------------- presets


class TariffPreset(BaseModel):
    """A shipped DISCOM table, expressed as tariff-settings values the screen can pre-fill."""

    id: str
    label: str
    discom: str
    source: str
    verified: bool
    energy_charge_inr_per_kwh: Decimal
    export_credit_inr_per_kwh: Decimal
    detail: TariffDetail


def home_from_table(table: TariffTable) -> TariffPreset:
    slabs = [SlabIn(upto_kwh=s.up_to_units, rate=s.rate) for s in table.slabs]
    per_kw = table.sanctioned_load_charge_per_kw is not None
    windows = [
        TodWindowIn(label=b.name.replace("_", " ").capitalize(), start=b.start, end=b.end,
                    adjust_inr_per_kwh=b.adjust_inr_per_kwh)
        for b in table.tod_bands
        if b.adjust_inr_per_kwh != 0
    ]
    mode: SettlementMode = "no_export" if table.export.mode == "none" else table.export.mode
    return TariffPreset(
        id=table.id,
        label=table.preset_label or table.discom,
        discom=table.discom,
        source=table.source,
        verified=table.verified,
        energy_charge_inr_per_kwh=table.slabs[0].rate,
        export_credit_inr_per_kwh=table.export.credit_per_kwh,
        detail=TariffDetail(
            slabs=slabs if len(slabs) > 1 else None,
            fixed_charge_inr=table.sanctioned_load_charge_per_kw if per_kw else table.fixed_charge_per_month,
            fixed_charge_basis="per_kw_month" if per_kw else "per_month",
            electricity_duty_pct=table.duty_percent,
            duty_on=table.duty_on,
            fac_inr_per_kwh=table.fuel_adjustment_per_kwh,
            tod_windows=windows or None,
            settlement_mode=mode,
            surplus_settlement_inr_per_kwh=table.export.surplus_settlement_per_kwh if mode == "net_metering" else None,
            billing_cycle=table.billing_cycle,
            tariff_preset=table.id,
        ),
    )


def tariff_presets(on_date: date | None = None) -> list[TariffPreset]:
    """The shipped presets in force on `on_date` (today by default), generic last."""
    day = on_date or date.today()
    tables = [t for t in default_registry().tables if t.preset_label and t.in_force_on(day)]
    tables.sort(key=lambda t: (t.discom == "generic", t.preset_label or ""))
    return [home_from_table(t) for t in tables]


# --------------------------------------------------------------------------- grid config rows

DETAIL_COLUMNS = (
    "slabs", "fixed_charge_inr", "fixed_charge_basis", "electricity_duty_pct", "duty_on", "fac_inr_per_kwh",
    "tod_windows", "settlement_mode", "surplus_settlement_inr_per_kwh", "billing_cycle", "tariff_preset",
)


def home_tariff_from_row(row: object) -> HomeTariff:
    """
    `HomeTariff` from a grid-config row (any object with the grid_configs column names). A stored value that no
    longer validates is dropped rather than breaking every page that prices something.
    """
    base = {
        "energy_charge_inr_per_kwh": getattr(row, "energy_charge_inr_per_kwh"),
        "export_credit_inr_per_kwh": getattr(row, "export_credit_inr_per_kwh"),
        "sanctioned_load_kw": getattr(row, "sanctioned_load_kw", None),
        "meter_type": getattr(row, "meter_type", None),
        "discom": getattr(row, "discom", None),
    }
    detail = {name: getattr(row, name, None) for name in DETAIL_COLUMNS}
    try:
        home = HomeTariff(**base, **detail)
        validate_detail(home)
        return home
    except (ValidationError, TariffConfigError):
        return HomeTariff(**base)


# --------------------------------------------------------------------------- picking the table to price a home on

HOME_SETTINGS_REASON = "using your own tariff settings (slabs, fixed charge, duty, time-of-day and export settlement)"


def select_home_table(
    home: HomeTariff | None,
    *,
    discom: str | None,
    category: str,
    on_date: date,
    flat_rate: Decimal | float | None = None,
    flat_export_credit: Decimal | float | None = 0,
    meter_type: str | None = None,
    registry: TariffRegistry | None = None,
) -> TariffSelection:
    """
    The table every agent and report prices a home on, so their rupees agree with Overview and the Bills page.

    1. The home's own tariff settings (its grid-config row, `home_tariff_from_row`): the same table Overview's savings
       use. Not a fallback.
    2. Otherwise `table_for` (the DISCOM's table, else the profile's flat rate, else the generic table), flagged as a
       fallback. When that is the flat profile table and the meter type is known, exports are settled the way the
       home's meter settles them (net metering offsets 1:1 and banks the rest, no export earns nothing) instead of the
       flat table's net-billing assumption.
    """
    if home is not None:
        try:
            return TariffSelection(table_from_home(home, on_date=on_date), False, HOME_SETTINGS_REASON)
        except TariffConfigError:
            pass  # a stored tariff that no longer validates falls through to the fallbacks below, flagged as such
    selection = table_for(
        discom, category, on_date, registry=registry, flat_rate=flat_rate, flat_export_credit=flat_export_credit or 0
    )
    if selection.table.id != FLAT_TABLE_ID or meter_type is None or flat_rate is None:
        return selection
    try:
        headline = HomeTariff(
            energy_charge_inr_per_kwh=Decimal(str(flat_rate)),
            export_credit_inr_per_kwh=Decimal(str(flat_export_credit or 0)),
            meter_type=meter_type,
        )
    except ValidationError:
        return selection
    table = selection.table.model_copy(update={"export": _export(headline)})
    return TariffSelection(table, selection.is_fallback, selection.reason)


def detail_to_columns(detail: TariffDetail) -> dict[str, object]:
    """Column values for a grid-config row (JSON lists hold plain floats/strings)."""
    values = detail.model_dump(mode="json", include=set(DETAIL_COLUMNS))
    for name in ("fixed_charge_inr", "electricity_duty_pct", "fac_inr_per_kwh", "surplus_settlement_inr_per_kwh"):
        if values.get(name) is not None:
            values[name] = Decimal(str(values[name]))
    return values
