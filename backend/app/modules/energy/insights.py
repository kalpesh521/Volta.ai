"""
Derived fields for energy APIs and the AI assistant context pack.

Peak load, device priority, and estimated savings are computed here so
producers cannot self-certify them. Narrative `text` is deterministic from
structured fields — it is not stored.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Iterable

from app.agents_platform.agents.bill_tariff.home import HomeTariff, home_tariff_from_row, table_from_home
from app.agents_platform.agents.bill_tariff.models import TariffTable
from app.agents_platform.agents.bill_tariff.savings import METHOD, DayEnergy, daily_solar_savings
from app.core.config import settings
from app.modules.onboarding.enums import SystemType
from app.modules.onboarding.models import SolarSystem

SAVINGS_CURRENCY = "INR"
SAVINGS_METHOD = METHOD  # bill without solar minus bill with solar, on the home's own tariff


class DevicePriority(StrEnum):
    CRITICAL = "critical"
    IMPORTANT = "important"
    FLEXIBLE = "flexible"


@dataclass(frozen=True)
class HouseholdTariff:
    """
    The home's tariff. `table` is the full priced tariff (slabs, fixed charge, duty, FAC, ToD, settlement) that
    savings are computed on; `tariff_rate` / `export_credit_inr_per_kwh` are the headline flat values for display.
    """

    tariff_type: str | None
    tariff_rate: float | None
    export_credit_inr_per_kwh: float | None
    meter_type: str | None
    applicable: bool
    table: TariffTable | None = None
    sanctioned_load_kw: float | None = None

    @property
    def savings_method(self) -> str | None:
        return SAVINGS_METHOD if self.applicable else None


UNAVAILABLE_TARIFF = HouseholdTariff(None, None, None, None, False)


def important_load_kw() -> float:
    return float(settings.DEVICE_IMPORTANT_POWER_KW)


def derive_device_priority(*, critical: bool, rated_power_kw: float) -> str:
    """
    Rank a device for load-shedding / assistant advice.

    critical=true always wins (fridge, medical, user lock).
    Otherwise nameplate ≥ DEVICE_IMPORTANT_POWER_KW is important; the rest is flexible.
    """
    if critical:
        return DevicePriority.CRITICAL.value
    if rated_power_kw + 1e-12 >= important_load_kw():
        return DevicePriority.IMPORTANT.value
    return DevicePriority.FLEXIBLE.value


def peak_load_kw(load_kw_values: Iterable[float]) -> float:
    values = list(load_kw_values)
    if not values:
        return 0.0
    return round(max(values), 6)


def _money(value: Decimal | float | int | None) -> float | None:
    if value is None:
        return None
    return round(float(value), 4)


def tariff_from_system(system: SolarSystem | None) -> HouseholdTariff:
    """Off-grid (or missing grid row) has no rupee tariff."""
    if system is None:
        return UNAVAILABLE_TARIFF
    if system.system_type == SystemType.OFF_GRID.value:
        return UNAVAILABLE_TARIFF
    grid = system.grid_config
    if grid is None or grid.energy_charge_inr_per_kwh is None or grid.export_credit_inr_per_kwh is None:
        return UNAVAILABLE_TARIFF
    home = home_tariff_from_row(grid)
    return HouseholdTariff(
        tariff_type=grid.tariff_type,
        tariff_rate=_money(grid.energy_charge_inr_per_kwh),
        export_credit_inr_per_kwh=_money(grid.export_credit_inr_per_kwh),
        meter_type=grid.meter_type,
        applicable=True,
        table=table_from_home(home),
        sanctioned_load_kw=_money(grid.sanctioned_load_kw),
    )


def flat_tariff(
    *, rate: float | None, export_credit: float | None, meter_type: str | None, tariff_type: str | None = None
) -> HouseholdTariff:
    """A tariff from headline values only (no slabs/ToD), for callers that do not have the grid row."""
    if rate is None:
        return UNAVAILABLE_TARIFF
    home = HomeTariff(
        energy_charge_inr_per_kwh=Decimal(str(rate)),
        export_credit_inr_per_kwh=Decimal(str(export_credit or 0)),
        meter_type=meter_type,
    )
    return HouseholdTariff(tariff_type, rate, export_credit, meter_type, True, table_from_home(home))


def estimated_savings_inr(
    *,
    solar_generation_kwh: float,
    grid_export_kwh: float,
    tariff: HouseholdTariff,
    grid_import_kwh: float | None = None,
    home_consumption_kwh: float | None = None,
) -> float | None:
    """
    Rupees solar saved on one day: bill_without_solar(load) - bill_with_solar(import, export), both priced on the
    home's own tariff by the shared engine (`bill_tariff.savings`). Not a DISCOM bill. Null when the home has no
    grid tariff.

    Pass the day's metered import and home consumption. Without them (legacy callers) the home is assumed to have
    imported nothing, so load = solar - export: the saving is then priced at the lowest slab and understated.
    """
    if not tariff.applicable or tariff.table is None:
        return None
    imported = 0.0 if grid_import_kwh is None else grid_import_kwh
    load = home_consumption_kwh
    if load is None:
        load = max(0.0, solar_generation_kwh - grid_export_kwh) + imported
    day = DayEnergy.of(solar=solar_generation_kwh, load=load, imported=imported, exported=grid_export_kwh)
    load_kw = None if tariff.sanctioned_load_kw is None else Decimal(str(tariff.sanctioned_load_kw))
    result = daily_solar_savings(day, tariff.table, sanctioned_load_kw=load_kw)
    return round(float(result.amount_inr), 2)


def _goal_label(primary_goal: str) -> str:
    return primary_goal.replace("_", " ")


def live_snapshot_text(
    *,
    timestamp: datetime,
    solar_kw: float,
    load_kw: float,
    battery_soc_percent: float | None,
    battery_status: str,
    grid_status: str,
    import_kw: float,
    export_kw: float,
    energy_balance_status: str,
    data_quality: str,
) -> str:
    stamp = timestamp.isoformat(timespec="seconds")
    if export_kw > 0.02:
        grid_flow = f"exporting {export_kw:.2f} kW"
    elif import_kw > 0.02:
        grid_flow = f"importing {import_kw:.2f} kW"
    else:
        grid_flow = "idle"
    # None = the inverter does not report the level; saying "0%" would read as an empty battery.
    level = "level not reported" if battery_soc_percent is None else f"{battery_soc_percent:.0f}%"
    return (
        f"At {stamp}: solar {solar_kw:.2f} kW, load {load_kw:.2f} kW, "
        f"battery {level} ({battery_status}), "
        f"grid {grid_status} ({grid_flow}). "
        f"Energy balance {energy_balance_status}. Data quality {data_quality}."
    )


def daily_summary_text(
    *,
    day: date,
    timezone_name: str,
    reading_count: int,
    solar_generation_kwh: float,
    home_consumption_kwh: float,
    grid_import_kwh: float,
    grid_export_kwh: float,
    battery_charge_kwh: float,
    battery_discharge_kwh: float,
    peak_load: float,
    estimated_savings: float | None,
    tariff: HouseholdTariff,
) -> str:
    if reading_count == 0:
        return (
            f"No telemetry readings for {day.isoformat()} ({timezone_name}). "
            "Daily kWh totals are zero."
        )
    if estimated_savings is None or not tariff.applicable:
        savings_clause = (
            "Estimated savings unavailable — this home has no numeric tariff rates."
        )
    else:
        savings_clause = (
            f"Estimated savings ₹{estimated_savings:.2f} "
            "(your bill without solar minus your bill with solar, on your tariff)."
        )
    return (
        f"Daily energy for {day.isoformat()} ({timezone_name}): "
        f"generated {solar_generation_kwh:.3f} kWh, home used {home_consumption_kwh:.3f} kWh, "
        f"imported {grid_import_kwh:.3f} kWh, exported {grid_export_kwh:.3f} kWh, "
        f"battery charge {battery_charge_kwh:.3f} kWh / discharge {battery_discharge_kwh:.3f} kWh. "
        f"Peak load {peak_load:.2f} kW across {reading_count} readings. "
        f"{savings_clause}"
    )


def household_profile_text(
    *,
    household_id: str,
    system_type: str,
    location: str | None,
    primary_goal: str,
    solar_capacity_kwp: float,
    battery_present: bool,
    battery_capacity_kwh: float,
    battery_minimum_soc_percent: float,
    tariff_type: str | None,
    tariff_rate: float | None,
    export_credit_inr_per_kwh: float | None,
    devices: list[tuple[str, str, float]],
) -> str:
    """devices: (name, priority, rated_power_kw)."""
    place = location.strip() if location and location.strip() else "unspecified location"
    if battery_present and battery_capacity_kwh > 0:
        battery_clause = (
            f"{battery_capacity_kwh:.1f} kWh battery (min SOC {battery_minimum_soc_percent:.0f}%)"
        )
    else:
        battery_clause = "no battery"
    if tariff_rate is not None:
        credit = export_credit_inr_per_kwh if export_credit_inr_per_kwh is not None else 0.0
        kind = tariff_type or "tariff"
        tariff_clause = (
            f"Tariff: {kind} at ₹{tariff_rate:.2f}/kWh import, "
            f"₹{credit:.2f}/kWh export credit."
        )
    else:
        tariff_clause = "Tariff: no numeric rate on file."
    if devices:
        listed = "; ".join(
            f"{name} ({priority}, {power:.2f} kW)" for name, priority, power in devices
        )
        device_clause = f"Devices: {listed}."
    else:
        device_clause = "Devices: none tracked."
    return (
        f"{system_type} home {household_id} in {place}. "
        f"Goal: {_goal_label(primary_goal)}. "
        f"{solar_capacity_kwp:.2f} kWp solar, {battery_clause}. "
        f"{tariff_clause} {device_clause}"
    )


def combined_text(*parts: str | None) -> str:
    chunks = [part.strip() for part in parts if part and part.strip()]
    return "\n".join(chunks)


def device_rows_for_profile_text(devices: list[Any]) -> list[tuple[str, str, float]]:
    rows: list[tuple[str, str, float]] = []
    for spec in devices:
        name = getattr(spec, "device_name", None) or getattr(spec, "device_type", "device")
        priority = getattr(spec, "device_priority", "flexible")
        power = float(getattr(spec, "rated_power_kw", 0.0) or 0.0)
        rows.append((str(name), str(priority), power))
    return rows
