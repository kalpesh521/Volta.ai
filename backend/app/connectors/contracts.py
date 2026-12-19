"""
Contracts between inverter adapters and the normalizer.

An adapter talks to one vendor (SolarEdge cloud, Fronius local API, a pushed webhook, …) and returns
`PartialReading`s: the vendor's numbers renamed to our canonical names and converted to kW / kWh / %, with
`None` wherever the vendor did not report a value. It never guesses. The normalizer (`normalizer.py`) then
derives what physics allows, marks the rest as missing, and builds the `TelemetryRecord` payload that the
ingest worker already understands.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

FieldQuality = Literal["measured", "derived", "missing"]

Provider = Literal["simulator", "solaredge", "fronius", "growatt", "huawei", "webhook"]


class Capabilities(BaseModel):
    """What one site reports. Shown to the user after "Test connection" and kept on the connection."""

    model_config = ConfigDict(extra="forbid")

    solar: bool = False
    load: bool = False
    grid: bool = False
    battery_power: bool = False
    battery_soc: bool = False
    battery_soh: bool = False
    lifetime_counters: bool = False
    grid_voltage: bool = False

    @classmethod
    def from_reading(cls, reading: "PartialReading") -> "Capabilities":
        return cls(
            solar=reading.solar_power_kw is not None,
            load=reading.home_load_power_kw is not None,
            grid=reading.grid_import_power_kw is not None and reading.grid_export_power_kw is not None,
            battery_power=(
                reading.battery_charge_power_kw is not None and reading.battery_discharge_power_kw is not None
            ),
            battery_soc=reading.battery_soc_percent is not None,
            battery_soh=reading.battery_soh_percent is not None,
            lifetime_counters=any(
                value is not None
                for value in (
                    reading.solar_energy_total_kwh,
                    reading.home_consumption_total_kwh,
                    reading.total_import_kwh,
                    reading.total_export_kwh,
                )
            ),
            grid_voltage=reading.grid_voltage_v is not None,
        )


class PartialReading(BaseModel):
    """
    One vendor sample in canonical names and units. `None` means "the vendor did not say".

    Power is non-negative and already split by direction: use `split_signed` for vendors that report one
    signed number. Lifetime counters are the meter's cumulative kWh (they may reset when an inverter is
    replaced or reset; the normalizer handles that).
    """

    model_config = ConfigDict(extra="forbid")

    timestamp: datetime

    solar_power_kw: float | None = None
    home_load_power_kw: float | None = None
    grid_import_power_kw: float | None = None
    grid_export_power_kw: float | None = None
    battery_charge_power_kw: float | None = None
    battery_discharge_power_kw: float | None = None

    battery_soc_percent: float | None = None
    battery_soh_percent: float | None = None
    battery_temperature_c: float | None = None

    solar_energy_total_kwh: float | None = None
    home_consumption_total_kwh: float | None = None
    total_import_kwh: float | None = None
    total_export_kwh: float | None = None

    grid_voltage_v: float | None = None
    grid_frequency_hz: float | None = None
    grid_available: bool | None = None

    # Vendor fields we do not model yet. Stored under `vendor_extra` in the record, never mixed into canonical keys.
    vendor_extra: dict[str, Any] = Field(default_factory=dict)


class HomeFacts(BaseModel):
    """What the normalizer needs to know about the home (from onboarding), not from the vendor."""

    household_id: str
    provider: str
    timezone: str = "Asia/Kolkata"
    has_battery: bool = False
    battery_usable_kwh: float | None = None
    # Longest gap that still counts as one interval. Past it, power × time would invent energy for a gap
    # with no data, so the interval energy is not credited from power.
    max_interval_seconds: float = 3600.0


class AdapterError(Exception):
    """A vendor call failed. `retryable` says whether the worker should try again on the next poll."""

    def __init__(self, message: str, *, retryable: bool = True, auth: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.auth = auth


@runtime_checkable
class InverterAdapter(Protocol):
    provider: str
    # Seconds between polls that the vendor's rate limit allows (the worker never polls faster).
    min_poll_interval_s: int

    async def fetch_latest(self, credentials: dict[str, Any]) -> list[PartialReading]:
        """Return the newest sample(s), oldest first. Raise `AdapterError` on failure."""
        ...


def split_signed(value: float | None, *, positive_means: Literal["in", "out"]) -> tuple[float | None, float | None]:
    """
    Split one signed power into (inbound, outbound), both ≥ 0.

    Vendors sign power differently: Fronius `P_Grid` is + for import, SolarEdge storage power is + for charge.
    `positive_means="in"` returns (value, 0) for a positive value. `None` stays unknown on both sides.
    """
    if value is None:
        return None, None
    magnitude = abs(float(value))
    positive = float(value) >= 0
    if positive_means == "in":
        return (magnitude, 0.0) if positive else (0.0, magnitude)
    return (0.0, magnitude) if positive else (magnitude, 0.0)
