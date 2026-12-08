"""Request/response contracts for the bill check, the upgrade what-if and the tariff presets. Money is a JSON number."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.agents_platform.agents.bill_tariff.home import TariffPreset
from app.agents_platform.agents.bill_tariff.investment import CashFlowYear, WhatIfResult

Money = Annotated[Decimal, Field(ge=0, le=10_000_000, allow_inf_nan=False)]


class WhatIfIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    added_kwp: Annotated[Decimal, Field(ge=0, le=50, allow_inf_nan=False)] = Decimal(0)
    added_battery_kwh: Annotated[Decimal, Field(ge=0, le=60, allow_inf_nan=False)] = Decimal(0)
    apply_subsidy: bool = False
    tariff_preset: Annotated[str, Field(max_length=64)] | None = Field(
        default=None, description="Price on this DISCOM preset instead of the home's own tariff."
    )
    panel_cost_per_kwp_inr: Money | None = None
    battery_cost_per_kwh_inr: Money | None = None


class CashFlowYearOut(BaseModel):
    year: int
    savings_inr: float
    costs_inr: float
    net_inr: float
    cumulative_inr: float

    @classmethod
    def of(cls, row: CashFlowYear) -> "CashFlowYearOut":
        return cls(year=row.year, savings_inr=float(row.savings_inr), costs_inr=float(row.costs_inr),
                   net_inr=float(row.net_inr), cumulative_inr=float(row.cumulative_inr))


class WhatIfOut(BaseModel):
    household_id: str
    tariff_label: str
    existing_kwp: float
    existing_battery_kwh: float
    sanctioned_load_kw: float | None
    monthly_load_kwh: float
    yield_kwh_per_kwp_year: float
    current_monthly_bill_inr: float
    new_monthly_bill_inr: float
    minimum_monthly_bill_inr: float
    current_export_income_month_inr: float
    new_export_income_month_inr: float
    monthly_savings_inr: float
    yearly_savings_inr: float
    panel_savings_year1_inr: float
    battery_savings_year1_inr: float
    added_generation_kwh_year: float
    marginal_self_use_percent: float | None
    panel_cost_inr: float
    subsidy_inr: float
    battery_cost_inr: float
    inverter_upgrade_inr: float
    net_cost_inr: float
    panel_payback_years: float | None
    battery_payback_years: float | None
    payback_years: float | None
    npv_inr: float
    irr_percent: float | None
    cash_flow: list[CashFlowYearOut]
    assumptions: list[str]
    warnings: list[str]
    tariff_verified: bool

    @classmethod
    def build(cls, result: WhatIfResult, **context: object) -> "WhatIfOut":
        values: dict[str, object] = {}
        for name, value in result:
            if name == "cash_flow":
                values[name] = [CashFlowYearOut.of(row) for row in result.cash_flow]
            elif isinstance(value, Decimal):
                values[name] = float(value)
            else:
                values[name] = value
        return cls(**values, **context)  # type: ignore[arg-type]


BillCheckStatus = Literal["ok", "review", "not_enough_data", "unreadable", "no_tariff"]


class BillCheckLine(BaseModel):
    label: str
    amount_inr: float
    units_kwh: float | None = None
    rate: float | None = None


class BillCheckOut(BaseModel):
    """Expected bill from the meter vs the amount read off the uploaded bill."""

    document_id: str
    household_id: str | None
    status: BillCheckStatus
    flagged: bool
    message: str
    bill_amount_inr: float | None = None
    expected_amount_inr: float | None = None
    difference_inr: float | None = None
    threshold_inr: float | None = None
    period_from: date | None = None
    period_to: date | None = None
    period_days: int | None = None
    days_with_data: int | None = None
    meter_import_kwh: float | None = None
    meter_export_kwh: float | None = None
    bill_import_kwh: float | None = None
    bill_export_kwh: float | None = None
    bill_units_kwh: float | None = None
    expected_lines: list[BillCheckLine] = Field(default_factory=list)
    explanations: list[str] = Field(default_factory=list)
    tariff_verified: bool = False


class TariffPresetOut(BaseModel):
    id: str
    label: str
    discom: str
    source: str
    verified: bool
    values: dict[str, object]

    @classmethod
    def of(cls, preset: TariffPreset) -> "TariffPresetOut":
        values = {
            "discom": preset.discom,
            "energy_charge_inr_per_kwh": float(preset.energy_charge_inr_per_kwh),
            "export_credit_inr_per_kwh": float(preset.export_credit_inr_per_kwh),
            **preset.detail.model_dump(mode="json"),
        }
        for key in ("fixed_charge_inr", "electricity_duty_pct", "fac_inr_per_kwh", "surplus_settlement_inr_per_kwh"):
            if values.get(key) is not None:
                values[key] = float(values[key])  # type: ignore[arg-type]
        for slab in values.get("slabs") or []:  # type: ignore[union-attr]
            slab["rate"] = float(slab["rate"])
            slab["upto_kwh"] = None if slab["upto_kwh"] is None else float(slab["upto_kwh"])
        for window in values.get("tod_windows") or []:  # type: ignore[union-attr]
            window["adjust_inr_per_kwh"] = float(window["adjust_inr_per_kwh"])
        return cls(id=preset.id, label=preset.label, discom=preset.discom, source=preset.source,
                   verified=preset.verified, values=values)
