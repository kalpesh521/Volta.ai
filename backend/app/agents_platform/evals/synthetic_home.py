"""
A synthetic household with days of telemetry, for measurements and tests that need real agents without a database.

It builds exactly what the real agents read: telemetry records in the real `EnergyService` (so live, daily, hourly
and history views are the production code), a simulator profile with a battery and shiftable appliances, and a
gateway bound to that one home. The numbers are a smooth, plausible Pune day (solar bell from 06:00 to 18:00, an
evening load peak, a battery that charges from surplus and covers deficits above its reserve). They are not measured
data and say nothing about real homes.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from app.modules.assistant.domain.context import OnboardingDetails
from app.modules.assistant.tools.gateway import EnergyDataGateway
from app.modules.energy.schemas import SimulatorDeviceSpec, SimulatorProfileOut, TelemetryRecord
from app.modules.energy.service import EnergyService
from app.modules.energy.store import EnergyStore

IST = ZoneInfo("Asia/Kolkata")
PUNE = {"name": "Pune", "latitude": 18.52, "longitude": 73.86, "timezone": "Asia/Kolkata"}
HOUSEHOLD = "home_synthetic01"

BATTERY_KWH = 10.0
BATTERY_MAX_KW = 3.0
BATTERY_RESERVE_PERCENT = 20.0

DEVICES: tuple[dict, ...] = (
    {"device_id": "dev_refrigerator", "device_name": "Refrigerator", "device_type": "refrigerator", "rated_power_kw": 0.15,
     "critical": True, "controllable": False},
    {"device_id": "dev_washing_machine", "device_name": "Washing machine", "device_type": "washing_machine",
     "rated_power_kw": 0.6, "critical": False, "controllable": True},
    {"device_id": "dev_water_heater", "device_name": "Water heater", "device_type": "water_heater", "rated_power_kw": 2.0,
     "critical": False, "controllable": True},
    {"device_id": "dev_air_conditioner", "device_name": "Air conditioner", "device_type": "air_conditioner",
     "rated_power_kw": 1.5, "critical": False, "controllable": True},
)


def solar_kw(hour: float, *, peak_kw: float = 2.8, clearness: float = 1.0) -> float:
    if hour <= 6.0 or hour >= 18.0:
        return 0.0
    return max(0.0, peak_kw * clearness * math.sin(math.pi * (hour - 6.0) / 12.0))


def load_kw(hour: float, *, scale: float = 1.0) -> float:
    base = 0.45
    morning = 0.9 * math.exp(-((hour - 7.5) ** 2) / 2.0)
    evening = 1.6 * math.exp(-((hour - 20.0) ** 2) / 3.0)
    return round(scale * (base + morning + evening), 3)


def make_record(
    ts: datetime,
    *,
    household_id: str,
    solar: float,
    load: float,
    soc: float,
    interval_minutes: int,
    with_battery: bool = True,
    location: dict | None = PUNE,
    cloud: float = 20.0,
) -> tuple[TelemetryRecord, float]:
    """One reading with consistent power flows. Returns the record and the battery state of charge after it."""
    hours = interval_minutes / 60.0
    to_home = min(solar, load)
    surplus, deficit = solar - to_home, load - solar
    charge = discharge = import_kw = export_kw = 0.0
    new_soc = soc
    if with_battery:
        if surplus > 0 and soc < 100.0:
            room_kw = (100.0 - soc) / 100.0 * BATTERY_KWH / hours
            charge = min(surplus, BATTERY_MAX_KW, room_kw)
        if deficit > 0 and soc > BATTERY_RESERVE_PERCENT:
            avail_kw = (soc - BATTERY_RESERVE_PERCENT) / 100.0 * BATTERY_KWH / hours
            discharge = min(deficit, BATTERY_MAX_KW, avail_kw)
        new_soc = soc + (charge - discharge) * hours / BATTERY_KWH * 100.0
    export_kw = max(0.0, surplus - charge)
    import_kw = max(0.0, deficit - discharge)
    payload = {
        "timestamp": ts.isoformat(),
        "household_id": household_id,
        "data_source": "simulator",
        "data_quality": "simulated",
        "solar_power_kw": solar,
        "solar_energy_interval_kwh": solar * hours,
        "solar_energy_today_kwh": 4.2,
        "solar_energy_total_kwh": 120.0,
        "home_load_power_kw": load,
        "home_consumption_interval_kwh": load * hours,
        "home_consumption_today_kwh": 3.1,
        "home_consumption_total_kwh": 90.0,
        "battery_soc_percent": round(new_soc, 2),
        "battery_soh_percent": 98.0,
        "battery_charge_power_kw": charge,
        "battery_discharge_power_kw": discharge,
        "battery_energy_available_kwh": round(new_soc / 100.0 * BATTERY_KWH, 2),
        "battery_status": "charging" if charge > 0 else "discharging" if discharge > 0 else "idle",
        "grid_status": "available",
        "grid_import_power_kw": import_kw,
        "grid_export_power_kw": export_kw,
        "grid_import_interval_kwh": import_kw * hours,
        "grid_export_interval_kwh": export_kw * hours,
        "battery_charge_interval_kwh": charge * hours,
        "battery_discharge_interval_kwh": discharge * hours,
        "total_import_kwh": 10.0,
        "total_export_kwh": 8.0,
        "solar_to_home_kw": to_home,
        "solar_to_battery_kw": charge,
        "solar_to_grid_kw": export_kw,
        "battery_to_home_kw": discharge,
        "grid_to_home_kw": import_kw,
        "unserved_load_kw": 0.0,
        "devices": [
            {**d, "current_state": "on" if d["critical"] else "off", "current_power_kw": d["rated_power_kw"] if d["critical"] else 0.0,
             "energy_interval_kwh": 0.0}
            for d in DEVICES
        ],
        "weather": {
            "timestamp": ts.isoformat(), "temperature_c": 31.0, "humidity_percent": 50.0, "cloud_cover_percent": cloud,
            "precipitation_mm": 0.0, "precipitation_probability_percent": 5.0, "wind_speed_kmh": 8.0,
            "shortwave_radiation_wm2": 700.0 * (1 - cloud / 100.0), "direct_radiation_wm2": 500.0, "diffuse_radiation_wm2": 200.0,
            "weather_code": 0, "source": "synthetic", "data_quality": "simulated",
        },
    }
    if location is not None:
        payload["location"] = location
    return TelemetryRecord.model_validate(payload), new_soc


def build_history(
    end: datetime,
    *,
    days: int,
    household_id: str = HOUSEHOLD,
    interval_minutes: int = 5,
    with_battery: bool = True,
    clearness_by_day: Sequence[float] | None = None,
    load_scale_by_day: Sequence[float] | None = None,
    location: dict | None = PUNE,
) -> list[TelemetryRecord]:
    """Readings from `days` days before `end` up to `end` (local time, oldest first). Day 0 is the oldest."""
    step = timedelta(minutes=interval_minutes)
    start = (end - timedelta(days=days)).astimezone(IST)
    records: list[TelemetryRecord] = []
    soc, ts = 55.0, start
    while ts <= end:
        day_index = min(days - 1, max(0, (ts.date() - start.date()).days))
        clearness = clearness_by_day[day_index % len(clearness_by_day)] if clearness_by_day else 1.0
        scale = load_scale_by_day[day_index % len(load_scale_by_day)] if load_scale_by_day else 1.0
        hour = ts.hour + ts.minute / 60.0
        record, soc = make_record(
            ts,
            household_id=household_id,
            solar=round(solar_kw(hour, clearness=clearness), 3),
            load=load_kw(hour, scale=scale),
            soc=soc,
            interval_minutes=interval_minutes,
            with_battery=with_battery,
            location=location,
            cloud=round((1 - clearness) * 100.0),
        )
        records.append(record)
        ts += step
    return records


def synthetic_profile(
    household_id: str = HOUSEHOLD, *, with_battery: bool = True, tariff_rate: float | None = 8.5, devices: bool = True
) -> SimulatorProfileOut:
    return SimulatorProfileOut(
        household_id=household_id,
        system_type="hybrid" if with_battery else "on_grid",
        panel_type="Monocrystalline",
        panel_qty=10,
        solar_capacity_kwp=4.0,
        inverter_capacity_kw=5.0,
        battery_present=with_battery,
        battery_capacity_kwh=BATTERY_KWH if with_battery else 0.0,
        battery_usable_capacity_kwh=BATTERY_KWH * 0.8 if with_battery else 0.0,
        battery_minimum_soc_percent=BATTERY_RESERVE_PERCENT,
        battery_max_charge_power_kw=BATTERY_MAX_KW if with_battery else 0.0,
        battery_max_discharge_power_kw=BATTERY_MAX_KW if with_battery else 0.0,
        grid_available=True,
        zero_export_mode=False,
        location="Pune",
        primary_goal="reduce_bill",
        tariff_type="flat",
        tariff_rate=tariff_rate,
        export_credit_inr_per_kwh=3.0,
        meter_type="net_metering",
        devices=[SimulatorDeviceSpec.model_validate(d) for d in DEVICES] if devices else [],
        text="Synthetic home for measurements.",
    )


class SyntheticGateway(EnergyDataGateway):
    """The production gateway over the real energy service, with the profile and onboarding answers supplied directly."""

    def __init__(self, service: EnergyService, household_id: str, *, profile: SimulatorProfileOut, monthly_bill_inr: float | None = 2400.0) -> None:
        grid = SimpleNamespace(
            tariff_type=profile.tariff_type, energy_charge_inr_per_kwh=profile.tariff_rate,
            export_credit_inr_per_kwh=profile.export_credit_inr_per_kwh, meter_type=profile.meter_type,
            sanctioned_load_kw=5.0, discom=None,
        )
        system = SimpleNamespace(
            household_id=household_id, location="Pune", system_type=profile.system_type, grid_config=grid, battery_config=None,
        )
        super().__init__(service, system)  # type: ignore[arg-type]
        self._profile = profile
        self._bill = monthly_bill_inr

    def onboarding_details(self) -> OnboardingDetails:
        return OnboardingDetails(
            panel_type="Monocrystalline", panel_qty=10, inverter_brand="Synthetic", avg_monthly_bill_inr=self._bill,
            battery_backup_hours_target=None, sanctioned_load_kw=5.0, discom=None,
        )


async def seeded_service(records: Sequence[TelemetryRecord]) -> EnergyService:
    """A real `EnergyService` over an in-memory store holding `records` (no Timescale, no Redis)."""
    store = EnergyStore(maxlen=max(len(records), 1))
    service = EnergyService(store)
    for record in records:
        await store.put(record)
    return service
