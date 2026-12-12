"""
Pydantic request/response schemas for the onboarding module.

Conditional field rules (enforced in the service layer, documented here):
  • BatteryStepIn  → valid only when system_type in {Off-grid, Hybrid}
  • GridStepIn     → valid only when system_type in {On-grid, Hybrid}
  • SystemStepIn combines UI step-1 (panels) + step-2 (inverter) into one payload
    because both fields live in the same DB row (solar_systems).
"""
import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from app.agents_platform.agents.bill_tariff.home import (
    BillingCycle,
    DutyBase,
    FixedChargeBasis,
    SettlementMode,
    TariffDetail,
    home_tariff_from_row,
)

from app.modules.onboarding.enums import (
    ApplianceKey,
    BackupHours,
    InverterBrand,
    MeterType,
    OnboardingStep,
    PanelType,
    PrimaryGoal,
    SystemType,
    TariffType,
)


# ── Step 1+2: System + Inverter ───────────────────────────────────────────────

class SystemStepIn(BaseModel):
    """Covers UI step-1 (solar panel info) and step-2 (inverter) in one call."""
    # Step 1
    panel_type:        PanelType
    panel_qty:         int           = Field(ge=1, description="Number of panels (≥ 1)")
    system_type:       SystemType
    location:          str | None    = Field(default=None, max_length=200)
    avg_monthly_bill:  Decimal | None = Field(default=None, ge=0, description="Average monthly electricity bill in INR")

    # Step 2
    inverter_brand:       InverterBrand
    inverter_capacity_kw: Decimal     = Field(ge=1, description="Installed system capacity in kW")
    primary_goal: PrimaryGoal = Field(
        default=PrimaryGoal.MAXIMIZE_SELF_CONSUMPTION,
        description="What Suryaa should optimize for this home",
    )

    @field_validator("panel_qty")
    @classmethod
    def panel_qty_positive(cls, v: int) -> int:
        if v < 1:
            raise ValueError("panel_qty must be at least 1")
        return v


# ── Step 3: Battery (Off-grid / Hybrid only) ──────────────────────────────────

class BatteryStepIn(BaseModel):
    """
    Only accepted when the system's system_type is Off-grid or Hybrid.
    Sending this for an On-grid system returns 422 (SystemTypeConflictError).
    """
    battery_capacity_kwh: Decimal = Field(ge=1,  description="Battery bank size in kWh")
    backup_hours:         BackupHours             # 2 | 4 | 8
    reserve_pct:          int     = Field(ge=5, le=50, description="Minimum SOC — never discharge below this %")


# ── Step 4: Grid (On-grid / Hybrid only) ─────────────────────────────────────

class GridStepIn(TariffDetail):
    """
    Only accepted when the system's system_type is On-grid or Hybrid.
    Sending this for an Off-grid system returns 422 (SystemTypeConflictError).

    The detailed tariff fields (slabs, fixed charge, duty, FAC, ToD windows, settlement mode, billing cycle,
    preset) are optional. A field left out keeps its saved value; a field sent as null clears it. The onboarding
    wizard sends none of them, so re-saving that step never wipes what the tariff settings screen saved.
    """
    model_config = {"extra": "ignore"}

    meter_type:         MeterType
    # ge=1 matches the grid_configs ck_sanctioned_load constraint (>= 1); 0.5 used to pass here and fail as a 500.
    sanctioned_load_kw: Decimal  = Field(ge=1, le=100, description="Contracted grid capacity in kW (1-100)")
    tariff_type:        TariffType
    discom:             str | None = Field(default=None, max_length=100, description="Utility / DISCOM name (optional)")
    energy_charge_inr_per_kwh: Decimal | None = Field(
        default=None,
        ge=0,
        le=25,
        description="Import energy charge in INR per kWh (flat rate, or the rate when no slabs are set). Omit to keep existing / use the default.",
    )
    export_credit_inr_per_kwh: Decimal | None = Field(
        default=None,
        ge=0,
        le=25,
        description="Export rate in INR per kWh (net billing / gross metering feed-in). Omit to keep existing / use the default.",
    )


# ── Step 5: Appliances ────────────────────────────────────────────────────────

class ApplianceIn(BaseModel):
    """Single appliance selection entry."""
    appliance_key: ApplianceKey
    is_critical:   bool = False  # True = never auto-off


class AppliancesStepIn(BaseModel):
    """
    The full appliance list is replaced wholesale on each PUT.
    An empty list is valid — it means the user deselected everything.
    """
    appliances: list[ApplianceIn] = Field(default_factory=list)

    @field_validator("appliances")
    @classmethod
    def no_duplicates(cls, items: list[ApplianceIn]) -> list[ApplianceIn]:
        seen = set()
        for item in items:
            if item.appliance_key in seen:
                raise ValueError(f"Duplicate appliance_key: {item.appliance_key}")
            seen.add(item.appliance_key)
        return items


# ── Response schemas ──────────────────────────────────────────────────────────

class BatteryConfigOut(BaseModel):
    battery_capacity_kwh: Decimal
    backup_hours:         int
    reserve_pct:          int

    model_config = {"from_attributes": True}


class SlabOut(BaseModel):
    upto_kwh: float | None
    rate: float


class TodWindowOut(BaseModel):
    label: str
    start: str
    end: str
    adjust_inr_per_kwh: float


class GridConfigOut(BaseModel):
    """Money and kW are JSON numbers (never strings), so a form can bind them directly."""
    meter_type:         str
    sanctioned_load_kw: float
    tariff_type:        str
    discom:             str | None
    energy_charge_inr_per_kwh: float
    export_credit_inr_per_kwh: float
    slabs:              list[SlabOut] | None = None
    fixed_charge_inr:   float | None = None
    fixed_charge_basis: FixedChargeBasis | None = None
    electricity_duty_pct: float | None = None
    duty_on:            DutyBase | None = None
    fac_inr_per_kwh:    float | None = None
    tod_windows:        list[TodWindowOut] | None = None
    settlement_mode:    SettlementMode = "net_metering"
    surplus_settlement_inr_per_kwh: float | None = None
    billing_cycle:      BillingCycle = "monthly"
    tariff_preset:      str | None = None

    model_config = {"from_attributes": True}

    @classmethod
    def from_row(cls, row: object) -> "GridConfigOut":
        """The saved values as the engine reads them (an invalid stored detail is dropped, not served)."""
        home = home_tariff_from_row(row)
        return cls(
            meter_type=getattr(row, "meter_type"),
            sanctioned_load_kw=float(getattr(row, "sanctioned_load_kw")),
            tariff_type=getattr(row, "tariff_type"),
            discom=getattr(row, "discom"),
            energy_charge_inr_per_kwh=float(home.energy_charge_inr_per_kwh),
            export_credit_inr_per_kwh=float(home.export_credit_inr_per_kwh),
            slabs=[SlabOut(upto_kwh=None if s.upto_kwh is None else float(s.upto_kwh), rate=float(s.rate)) for s in home.slabs]
            if home.slabs else None,
            fixed_charge_inr=_f(home.fixed_charge_inr),
            fixed_charge_basis=home.fixed_charge_basis,
            electricity_duty_pct=_f(home.electricity_duty_pct),
            duty_on=home.duty_on,
            fac_inr_per_kwh=_f(home.fac_inr_per_kwh),
            tod_windows=[TodWindowOut(label=w.label, start=w.start, end=w.end, adjust_inr_per_kwh=float(w.adjust_inr_per_kwh))
                         for w in home.tod_windows] if home.tod_windows else None,
            settlement_mode=home.effective_settlement,
            surplus_settlement_inr_per_kwh=_f(home.surplus_settlement_inr_per_kwh),
            billing_cycle=home.billing_cycle or "monthly",
            tariff_preset=home.tariff_preset,
        )


def _f(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


class ApplianceOut(BaseModel):
    appliance_key: str
    is_critical:   bool

    model_config = {"from_attributes": True}


class SolarSystemOut(BaseModel):
    id:                   uuid.UUID
    household_id:        str
    panel_type:           str
    panel_qty:            int
    system_type:          str
    location:             str | None
    avg_monthly_bill:     Decimal | None
    inverter_brand:       str
    inverter_capacity_kw: Decimal
    primary_goal:         str = PrimaryGoal.MAXIMIZE_SELF_CONSUMPTION.value
    last_step:            str
    is_complete:          bool
    is_primary:           bool = False
    completed_at:         datetime | None
    created_at:           datetime
    updated_at:           datetime

    model_config = {"from_attributes": True}


class OnboardingStatusOut(BaseModel):
    """
    Returned by GET /onboarding/status.
    Tells the frontend which step to resume from and what's still pending.
    """
    is_complete:       bool
    last_step:         str
    system_type:       str | None    # null if system step not done yet
    household_id:      str | None    # null until the system step creates the row
    is_primary:        bool = False
    steps_completed:   list[str]
    steps_required:    list[str]     # all steps the user must complete (system-type aware)
    steps_remaining:   list[str]     # steps_required minus steps_completed
    primary_goal:      str | None = None


class OnboardingSummaryOut(BaseModel):
    """
    Returned by GET /onboarding/summary — used by the Review step in the UI.
    battery and grid are null when they don't apply to this system type.
    """
    system:     SolarSystemOut
    battery:    BatteryConfigOut | None
    grid:       GridConfigOut | None
    appliances: list[ApplianceOut]
    is_complete: bool
    last_step:   str


class HomeListItem(BaseModel):
    household_id: str
    is_primary:    bool
    is_complete:   bool
    system_type:   str
    location:      str | None
    last_step:     str

    model_config = {"from_attributes": True}


class HomeListOut(BaseModel):
    primary_household_id: str | None
    homes: list[HomeListItem]
