"""Typed contracts of the Reporter: the report body (what is stored and served) and the bill estimate it carries."""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1"
MAX_INSIGHTS = 3


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class Coverage(_Frozen):
    days_expected: int
    days_with_data: int


class TotalsOut(_Frozen):
    generation_kwh: float
    consumption_kwh: float
    import_kwh: float
    export_kwh: float
    self_consumption_percent: float | None  # None when nothing was generated


class DayMark(_Frozen):
    date: date
    kwh: float


class Comparison(_Frozen):
    """
    This period against the one before it. Both are averaged **per day with data**, so a period with missing days is not
    mistaken for a quieter one. A change is None when the earlier average is zero (a percentage of nothing).
    """

    previous_label: str
    previous_days_with_data: int
    basis: Literal["average per day with data"] = "average per day with data"
    generation_change_percent: float | None
    consumption_change_percent: float | None
    import_change_percent: float | None
    export_change_percent: float | None
    self_consumption_change_points: float | None


class BillOut(_Frozen):
    """The Bill & Tariff engine's estimate for the metered import and export of the days with data."""

    total_inr: float
    import_kwh: float
    export_kwh: float
    days: int
    tariff_id: str
    tariff_discom: str
    tariff_verified: bool
    tariff_is_fallback: bool
    energy_charge_inr: float
    fixed_charge_inr: float
    export_credit_inr: float
    # Net metering with banking: units brought in from the previous monthly report and carried on to the next one.
    # Zero on a weekly report (a week is not a billing period) and on a tariff that does not bank.
    banked_units_in_kwh: float = 0.0
    banked_units_out_kwh: float = 0.0
    # How exports were settled on the table used: net_metering | net_billing | gross_metering | none. None on reports
    # stored before the report was priced on the home's own table.
    settlement: str | None = None
    export_payout_inr: float = 0.0  # gross metering: paid by the DISCOM outside the bill (not subtracted from it)
    duty_inr: float = 0.0
    fuel_adjustment_inr: float = 0.0
    tod_adjustment_inr: float = 0.0
    own_tariff: bool = False  # priced on the home's own tariff settings (what Overview and the Bills page use)
    notes: list[str] = Field(default_factory=list)  # assumptions behind the figure, shown with the report's warnings


def bill_title(kind: str) -> str:
    """A week is not a billing period, so its figure is the grid cost of those days, not a bill."""
    return "Estimated grid cost" if kind == "weekly" else "Estimated bill"


class InsightOut(_Frozen):
    code: str
    text: str


class ReportBody(_Frozen):
    schema_version: str = SCHEMA_VERSION
    kind: str
    period_key: str
    label: str
    start: date
    end: date
    timezone: str
    coverage: Coverage
    totals: TotalsOut
    peak_day: DayMark | None = None  # the day with the most energy used
    best_solar_day: DayMark | None = None
    comparison: Comparison | None = None
    bill: BillOut | None = None
    unverified: bool = False  # the bill rests on a tariff that is not an official tariff order
    insights: list[InsightOut] = Field(default_factory=list, max_length=MAX_INSIGHTS)
    narrative: str
    narration: Literal["deterministic", "llm"] = "deterministic"
    warnings: list[str] = Field(default_factory=list)
