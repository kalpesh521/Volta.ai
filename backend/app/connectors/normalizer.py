"""
Turn a vendor `PartialReading` into the `TelemetryRecord` payload the ingest worker already accepts.

Rules, in order:

1. **Solar is required.** No solar power → the sample is skipped (`insufficient_fields`).
2. **Battery power.** A home without a battery has charge = discharge = 0 (`derived`). A one-sided value
   (e.g. charge 1.2 kW, discharge not reported) fills the other side with 0, since they cannot both be positive.
3. **AC-bus balance** `solar + import + discharge = load + export + charge` derives the ONE missing group
   among load, grid and battery. Two or more missing → skipped; we never invent two unknowns from one equation.
4. **Interval energy** comes from lifetime-counter differences when the vendor has counters, else from
   power × elapsed time. A counter that went backwards (inverter reset or replaced) falls back to power × time,
   and a gap longer than `HomeFacts.max_interval_seconds` credits nothing rather than inventing energy.
5. **Today / total** come from the vendor counters if present, else from running sums kept in `CounterState`
   (persisted per connection), reset at local midnight.
6. **Cannot know → None, never 0.** SOC, SOH and available energy stay `None` when a battery exists but the vendor
   does not report them. Every canonical field gets a `field_quality` entry: measured / derived / missing.
7. Vendor fields we do not model go under `vendor_extra`.

Pure functions: no I/O, no clock. The worker passes the state in and stores the state that comes back.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field

from app.connectors.contracts import FieldQuality, HomeFacts, PartialReading
from app.connectors.flows import attribute_flows

# One-sided readings below this are treated as idle when filling the other side.
_ACTIVE_KW = 0.02


class CounterState(BaseModel):
    """Per-connection running state. JSON-serialisable; stored on the connection row between polls."""

    model_config = ConfigDict(extra="ignore")

    last_timestamp: datetime | None = None
    today_date: str | None = None  # local date, ISO
    # Previous lifetime counters from the vendor (to diff) — keyed by canonical counter name.
    last_counters: dict[str, float] = Field(default_factory=dict)
    # Our own running sums for homes whose vendor has no counter: today and lifetime, keyed by channel.
    today_kwh: dict[str, float] = Field(default_factory=dict)
    total_kwh: dict[str, float] = Field(default_factory=dict)


@dataclass
class NormalizeOutcome:
    payload: dict[str, Any] | None
    reason: str
    state: CounterState
    field_quality: dict[str, FieldQuality] = field(default_factory=dict)


# channel → (power field on the record, vendor lifetime counter on PartialReading, record names for interval/today/total)
_CHANNELS: dict[str, tuple[str, str | None, str, str | None, str | None]] = {
    "solar": ("solar_power_kw", "solar_energy_total_kwh",
              "solar_energy_interval_kwh", "solar_energy_today_kwh", "solar_energy_total_kwh"),
    "load": ("home_load_power_kw", "home_consumption_total_kwh",
             "home_consumption_interval_kwh", "home_consumption_today_kwh", "home_consumption_total_kwh"),
    "import": ("grid_import_power_kw", "total_import_kwh",
               "grid_import_interval_kwh", "grid_import_today_kwh", "total_import_kwh"),
    "export": ("grid_export_power_kw", "total_export_kwh",
               "grid_export_interval_kwh", "grid_export_today_kwh", "total_export_kwh"),
    "charge": ("battery_charge_power_kw", None,
               "battery_charge_interval_kwh", "battery_charge_today_kwh", None),
    "discharge": ("battery_discharge_power_kw", None,
                  "battery_discharge_interval_kwh", "battery_discharge_today_kwh", None),
}


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _pair(
    a: float | None, b: float | None, label: str, quality: dict[str, FieldQuality], names: tuple[str, str]
) -> tuple[float | None, float | None]:
    """Fill a one-sided direction pair: when one side is active, the other must be 0."""
    if a is not None and b is not None:
        quality[names[0]] = quality[names[1]] = "measured"
        return a, b
    if a is not None and a > _ACTIVE_KW:
        quality[names[0]], quality[names[1]] = "measured", "derived"
        return a, 0.0
    if b is not None and b > _ACTIVE_KW:
        quality[names[0]], quality[names[1]] = "derived", "measured"
        return 0.0, b
    return None, None


def normalize(reading: PartialReading, facts: HomeFacts, state: CounterState | None = None) -> NormalizeOutcome:
    state = (state or CounterState()).model_copy(deep=True)
    quality: dict[str, FieldQuality] = {}
    ts = _aware(reading.timestamp)

    if state.last_timestamp is not None and ts <= _aware(state.last_timestamp):
        return NormalizeOutcome(None, "stale_or_duplicate", state)

    # 1. Solar.
    if reading.solar_power_kw is None:
        return NormalizeOutcome(None, "insufficient_fields:solar", state)
    solar = max(0.0, reading.solar_power_kw)
    quality["solar_power_kw"] = "measured"

    # 2. Battery and grid pairs.
    if facts.has_battery:
        charge, discharge = _pair(
            reading.battery_charge_power_kw, reading.battery_discharge_power_kw, "battery", quality,
            ("battery_charge_power_kw", "battery_discharge_power_kw"),
        )
    else:
        charge, discharge = 0.0, 0.0
        quality["battery_charge_power_kw"] = quality["battery_discharge_power_kw"] = "derived"
    grid_in, grid_out = _pair(
        reading.grid_import_power_kw, reading.grid_export_power_kw, "grid", quality,
        ("grid_import_power_kw", "grid_export_power_kw"),
    )
    load = reading.home_load_power_kw
    if load is not None:
        load = max(0.0, load)
        quality["home_load_power_kw"] = "measured"

    # 3. Balance derives exactly one missing group.
    missing = [
        name
        for name, known in (("load", load is not None), ("grid", grid_in is not None), ("battery", charge is not None))
        if not known
    ]
    if len(missing) > 1:
        return NormalizeOutcome(None, "insufficient_fields:" + ",".join(missing), state)
    if missing == ["load"]:
        load = max(0.0, solar + grid_in + discharge - grid_out - charge)
        quality["home_load_power_kw"] = "derived"
    elif missing == ["grid"]:
        net = load + charge - solar - discharge  # + means the home needs the grid
        grid_in, grid_out = max(0.0, net), max(0.0, -net)
        quality["grid_import_power_kw"] = quality["grid_export_power_kw"] = "derived"
    elif missing == ["battery"]:
        net = solar + grid_in - load - grid_out  # + means power is going into the battery
        charge, discharge = max(0.0, net), max(0.0, -net)
        quality["battery_charge_power_kw"] = quality["battery_discharge_power_kw"] = "derived"
    assert load is not None and grid_in is not None and grid_out is not None
    assert charge is not None and discharge is not None

    powers = {
        "solar": solar, "load": load, "import": grid_in, "export": grid_out, "charge": charge, "discharge": discharge,
    }

    # 4-5. Interval, today and total energy.
    zone = _zone(facts.timezone)
    local_day = ts.astimezone(zone).date().isoformat()
    if state.today_date != local_day:
        state.today_kwh = {}
        state.today_date = local_day
    elapsed = None if state.last_timestamp is None else (ts - _aware(state.last_timestamp)).total_seconds()
    in_window = elapsed is not None and 0 < elapsed <= facts.max_interval_seconds

    energy: dict[str, float] = {}
    for channel, (power_name, counter_name, interval_name, today_name, total_name) in _CHANNELS.items():
        counter = getattr(reading, counter_name) if counter_name else None
        previous = state.last_counters.get(channel)
        interval = 0.0
        if counter is not None and previous is not None and counter >= previous and in_window:
            interval = counter - previous
        elif in_window:
            interval = powers[channel] * elapsed / 3600.0
        if counter is not None:
            state.last_counters[channel] = float(counter)
        state.today_kwh[channel] = state.today_kwh.get(channel, 0.0) + interval
        state.total_kwh[channel] = state.total_kwh.get(channel, 0.0) + interval

        energy[interval_name] = round(interval, 6)
        if today_name:
            energy[today_name] = round(state.today_kwh[channel], 4)
        if total_name:
            if counter is not None:
                energy[total_name] = round(float(counter), 4)
                quality[total_name] = "measured"
            else:
                energy[total_name] = round(state.total_kwh[channel], 4)
                quality[total_name] = "derived"
        quality.setdefault(interval_name, "derived")
        quality[power_name] = quality.get(power_name, "derived")
    state.last_timestamp = ts

    # 6. Battery state.
    if facts.has_battery:
        soc, soh = reading.battery_soc_percent, reading.battery_soh_percent
        quality["battery_soc_percent"] = "measured" if soc is not None else "missing"
        quality["battery_soh_percent"] = "measured" if soh is not None else "missing"
        available = None
        if soc is not None and facts.battery_usable_kwh is not None:
            available = round(max(0.0, min(100.0, soc)) / 100.0 * facts.battery_usable_kwh, 3)
        quality["battery_energy_available_kwh"] = "derived" if available is not None else "missing"
        if charge > _ACTIVE_KW:
            battery_status = "charging"
        elif discharge > _ACTIVE_KW:
            battery_status = "discharging"
        elif soc is not None and soc >= 99.5:
            battery_status = "full"
        else:
            battery_status = "idle"
    else:
        # Same shape the simulator sends for a home without a battery.
        soc, soh, available, battery_status = 0.0, 0.0, 0.0, "unavailable"
        for name in ("battery_soc_percent", "battery_soh_percent", "battery_energy_available_kwh"):
            quality[name] = "derived"

    if reading.grid_available is None:
        grid_status = "available"
        quality["grid_status"] = "derived"
    else:
        grid_status = "available" if reading.grid_available else "outage"
        quality["grid_status"] = "measured"
    quality["grid_voltage_v"] = "measured" if reading.grid_voltage_v is not None else "missing"

    flows = attribute_flows(
        solar_kw=solar, load_kw=load, battery_charge_kw=charge, battery_discharge_kw=discharge,
        grid_import_kw=grid_in, grid_export_kw=grid_out,
    ).as_dict()
    for name in flows:
        quality[name] = "derived"

    data_quality = "partial" if any(value == "missing" for value in quality.values()) else "measured"
    payload: dict[str, Any] = {
        "timestamp": ts.isoformat(),
        "household_id": facts.household_id,
        "data_source": facts.provider,
        "data_quality": data_quality,
        "interval_seconds": round(elapsed, 3) if in_window else None,
        "solar_power_kw": round(solar, 4),
        "home_load_power_kw": round(load, 4),
        "grid_import_power_kw": round(grid_in, 4),
        "grid_export_power_kw": round(grid_out, 4),
        "battery_charge_power_kw": round(charge, 4),
        "battery_discharge_power_kw": round(discharge, 4),
        "battery_soc_percent": soc,
        "battery_soh_percent": soh,
        "battery_energy_available_kwh": available,
        "battery_status": battery_status,
        "battery_temperature_c": reading.battery_temperature_c,
        "grid_status": grid_status,
        "grid_voltage_v": reading.grid_voltage_v,
        "grid_frequency_hz": reading.grid_frequency_hz,
        **energy,
        **flows,
        "devices": [],
        "weather": None,
        "field_quality": dict(sorted(quality.items())),
        "vendor_extra": dict(reading.vendor_extra),
    }
    return NormalizeOutcome(payload, "ok", state, quality)
