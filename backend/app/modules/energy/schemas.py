"""
Pydantic contracts for telemetry ingest and dashboard read APIs.

Field names match `simulator/models.py` so a TelemetryRecord JSON line can be
POSTed unchanged. Extra keys (scenario, location, warnings, …) are kept so
the generator can grow without a backend deploy.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.energy.insights import derive_device_priority


class ExtensibleModel(BaseModel):
    """Records that may gain optional keys over time."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)


_HOUSEHOLD_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


class WeatherRecord(ExtensibleModel):
    timestamp: datetime
    temperature_c: float
    humidity_percent: float = Field(ge=0, le=100)
    cloud_cover_percent: float = Field(ge=0, le=100)
    precipitation_mm: float = Field(ge=0)
    precipitation_probability_percent: float = Field(ge=0, le=100)
    wind_speed_kmh: float = Field(ge=0)
    shortwave_radiation_wm2: float = Field(ge=0)
    direct_radiation_wm2: float = Field(ge=0)
    diffuse_radiation_wm2: float = Field(ge=0)
    weather_code: int | None = None
    sunrise: datetime | None = None
    sunset: datetime | None = None
    source: str = "open-meteo"
    data_quality: str = "simulated"

    @field_validator("timestamp", "sunrise", "sunset", mode="before")
    @classmethod
    def _parse_dt(cls, value: datetime | str | None) -> datetime | None:
        if value is None or value == "":
            return None
        if isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if isinstance(value, datetime):
            return _aware(value)
        return value

    @field_validator(
        "shortwave_radiation_wm2",
        "direct_radiation_wm2",
        "diffuse_radiation_wm2",
        "precipitation_mm",
        "wind_speed_kmh",
        mode="before",
    )
    @classmethod
    def _never_negative(cls, value: float | None) -> float:
        if value is None:
            return 0.0
        return max(0.0, float(value))

    @field_validator(
        "humidity_percent",
        "cloud_cover_percent",
        "precipitation_probability_percent",
        mode="before",
    )
    @classmethod
    def _clamp_percent(cls, value: float | None) -> float:
        if value is None:
            return 0.0
        return min(100.0, max(0.0, float(value)))


class DeviceReading(ExtensibleModel):
    device_id: str = Field(min_length=1, max_length=64)
    device_name: str = Field(min_length=1, max_length=120)
    device_type: str = Field(min_length=1, max_length=64)
    rated_power_kw: float = Field(ge=0)
    current_state: str = Field(min_length=1, max_length=32)
    current_power_kw: float = Field(ge=0)
    energy_interval_kwh: float = Field(ge=0)
    critical: bool
    controllable: bool
    device_priority: str = "flexible"

    @model_validator(mode="after")
    def _stamp_priority(self) -> DeviceReading:
        self.device_priority = derive_device_priority(
            critical=self.critical, rated_power_kw=self.rated_power_kw
        )
        return self


class EnergyFlows(ExtensibleModel):
    solar_to_home_kw: float = Field(ge=0)
    solar_to_battery_kw: float = Field(ge=0)
    solar_to_grid_kw: float = Field(ge=0)
    battery_to_home_kw: float = Field(ge=0)
    grid_to_home_kw: float = Field(ge=0)
    unserved_load_kw: float = Field(ge=0)
    solar_curtailed_kw: float = Field(ge=0, default=0.0)
    grid_to_battery_kw: float = Field(ge=0, default=0.0)


class BatteryStatusOut(BaseModel):
    # None = the inverter does not report this value (see `LiveEnergyOut.field_quality`); never 0.
    soc_percent: float | None
    soh_percent: float | None
    charge_power_kw: float
    discharge_power_kw: float
    energy_available_kwh: float | None
    status: str
    temperature_c: float | None = None
    fault_code: str | None = None


class GridStatusOut(BaseModel):
    status: str
    available: bool = Field(
        default=True,
        description=(
            "False while the grid cannot supply the home: an outage-like status "
            "(outage, off, disconnected, islanded) or an off-grid home."
        ),
    )
    import_power_kw: float
    export_power_kw: float
    total_import_kwh: float
    total_export_kwh: float
    voltage_v: float | None = None
    frequency_hz: float | None = None


class SolarSnapshotOut(BaseModel):
    power_kw: float
    energy_today_kwh: float
    energy_total_kwh: float
    energy_interval_kwh: float


class LoadSnapshotOut(BaseModel):
    power_kw: float
    consumption_today_kwh: float
    consumption_total_kwh: float
    consumption_interval_kwh: float


class TelemetryRecord(ExtensibleModel):
    """One simulator tick. Extra keys are preserved."""

    timestamp: datetime
    household_id: str = Field(pattern=_HOUSEHOLD_ID_PATTERN)
    data_source: str = Field(min_length=1, max_length=32)
    data_quality: str = Field(min_length=1, max_length=32)

    solar_power_kw: float = Field(ge=0)
    solar_energy_interval_kwh: float = Field(ge=0)
    solar_energy_today_kwh: float = Field(ge=0)
    solar_energy_total_kwh: float = Field(ge=0)

    home_load_power_kw: float = Field(ge=0)
    home_consumption_interval_kwh: float = Field(ge=0)
    home_consumption_today_kwh: float = Field(ge=0)
    home_consumption_total_kwh: float = Field(ge=0)

    # None = the home has a battery but its inverter does not report this value. Never read None as 0.
    battery_soc_percent: float | None
    battery_soh_percent: float | None
    battery_charge_power_kw: float = Field(ge=0)
    battery_discharge_power_kw: float = Field(ge=0)
    battery_energy_available_kwh: float | None = Field(default=None, ge=0)
    battery_status: str = Field(min_length=1, max_length=32)

    grid_status: str = Field(min_length=1, max_length=32)
    grid_import_power_kw: float = Field(ge=0)
    grid_export_power_kw: float = Field(ge=0)
    total_import_kwh: float = Field(ge=0)
    total_export_kwh: float = Field(ge=0)

    solar_to_home_kw: float = Field(ge=0)
    solar_to_battery_kw: float = Field(ge=0)
    solar_to_grid_kw: float = Field(ge=0)
    battery_to_home_kw: float = Field(ge=0)
    grid_to_home_kw: float = Field(ge=0)
    unserved_load_kw: float = Field(ge=0)

    energy_balance_status: str = "valid"
    energy_balance_error_kw: float = 0.0
    energy_balance_valid: bool = True

    devices: list[DeviceReading] = Field(default_factory=list)
    weather: WeatherRecord | None = None

    # Interval energy — filled on ingest if the producer omitted them.
    grid_import_interval_kwh: float = Field(default=0.0, ge=0)
    grid_export_interval_kwh: float = Field(default=0.0, ge=0)
    battery_charge_interval_kwh: float = Field(default=0.0, ge=0)
    battery_discharge_interval_kwh: float = Field(default=0.0, ge=0)

    # Real-inverter provenance (connectors/normalizer.py): field name → measured | derived | missing.
    # Empty for the simulator, whose every field is generated.
    field_quality: dict[str, str] = Field(default_factory=dict)
    # Vendor fields we do not model; kept apart so they never shadow a canonical name.
    vendor_extra: dict[str, Any] = Field(default_factory=dict)

    @field_validator("timestamp", mode="before")
    @classmethod
    def _parse_timestamp(cls, value: datetime | str) -> datetime:
        if isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if isinstance(value, datetime):
            return _aware(value)
        raise TypeError("timestamp must be a datetime")

    @field_validator("battery_soc_percent", "battery_soh_percent", mode="before")
    @classmethod
    def _clamp_battery_percent(cls, value: float | None) -> float | None:
        if value is None:
            return None
        return min(100.0, max(0.0, float(value)))

    @field_validator("weather", mode="before")
    @classmethod
    def _empty_weather(cls, value: Any) -> Any:
        if value in (None, {}, ""):
            return None
        return value

    @model_validator(mode="after")
    def _power_invariants(self) -> TelemetryRecord:
        power_fields = (
            "solar_power_kw",
            "home_load_power_kw",
            "battery_charge_power_kw",
            "battery_discharge_power_kw",
            "grid_import_power_kw",
            "grid_export_power_kw",
            "solar_to_home_kw",
            "solar_to_battery_kw",
            "solar_to_grid_kw",
            "battery_to_home_kw",
            "grid_to_home_kw",
            "unserved_load_kw",
        )
        for name in power_fields:
            value = getattr(self, name)
            if value < -1e-9:
                raise ValueError(f"{name} cannot be negative")
            if value < 0:
                setattr(self, name, 0.0)

        if self.grid_import_power_kw > 0.02 and self.grid_export_power_kw > 0.02:
            raise ValueError("grid import and export cannot both be positive in one interval")
        if self.battery_charge_power_kw > 0.02 and self.battery_discharge_power_kw > 0.02:
            raise ValueError("battery charge and discharge cannot both be positive in one interval")
        return self


class HomeLocationOut(BaseModel):
    """Place used for weather/solar. From onboarding, then geocoded."""

    name: str | None = None
    label: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    timezone: str | None = None
    admin1: str | None = None
    country: str | None = None
    query: str | None = None
    source: str | None = None


class LiveEnergyOut(BaseModel):
    household_id: str
    timestamp: datetime
    data_source: str
    data_quality: str
    solar: SolarSnapshotOut
    load: LoadSnapshotOut
    battery: BatteryStatusOut
    grid: GridStatusOut
    flows: EnergyFlows
    devices: list[DeviceReading]
    weather: WeatherRecord | None
    location: HomeLocationOut | None = None
    energy_balance_status: str
    energy_balance_error_kw: float
    energy_balance_valid: bool
    scenario: str | None = None
    warnings: list[str] = Field(default_factory=list)
    text: str = ""
    # TelemetryRecord field name -> measured | derived | missing. Empty for the simulator.
    field_quality: dict[str, str] = Field(default_factory=dict)


class HistoryOut(BaseModel):
    household_id: str
    count: int
    records: list[TelemetryRecord]


class DevicesOut(BaseModel):
    household_id: str
    timestamp: datetime
    devices: list[DeviceReading]


class WeatherOut(BaseModel):
    household_id: str
    timestamp: datetime
    weather: WeatherRecord | None


class EnergyTotals(BaseModel):
    solar_generation_kwh: float
    home_consumption_kwh: float
    grid_import_kwh: float
    grid_export_kwh: float
    battery_charge_kwh: float
    battery_discharge_kwh: float


class DailySummaryOut(EnergyTotals):
    household_id: str
    period: str = "daily"
    date: date
    timezone: str
    reading_count: int
    period_start: datetime | None = None
    period_end: datetime | None = None
    peak_load_kw: float = Field(
        default=0.0,
        description="Highest 15-minute average home load of the day, in kW (maximum demand).",
    )
    has_data: bool = Field(
        default=True,
        description="False when the home has never sent a reading; every total is then zero.",
    )
    estimated_savings: float | None = None
    tariff_rate: float | None = None
    export_credit_inr_per_kwh: float | None = None
    savings_method: str | None = None
    savings_unavailable_reason: str | None = Field(
        default=None,
        description="Why estimated_savings is null: no_data | off_grid | no_tariff.",
    )
    covered_minutes: int = Field(
        default=0, description="Minutes of the local day the readings account for (sum of tick intervals)."
    )
    expected_minutes: int = Field(
        default=0,
        description="Minutes of the local day elapsed so far (1440 for past days, 0 for future).",
    )
    coverage_ratio: float | None = Field(
        default=None, description="covered_minutes / expected_minutes, null when nothing elapsed."
    )
    is_partial: bool = Field(
        default=False,
        description="True when readings exist but cover less than 90% of the elapsed day.",
    )
    text: str = ""


class HourlyBucketOut(EnergyTotals):
    hour_start: datetime
    reading_count: int
    covered_minutes: int = Field(
        default=0, description="Minutes of this hour the readings account for (sum of tick intervals)."
    )
    expected_minutes: int = Field(
        default=0, description="Minutes of this hour elapsed so far (60 for past hours, 0 for future)."
    )
    coverage_ratio: float | None = Field(
        default=None, description="covered_minutes / expected_minutes, null when nothing elapsed."
    )


class HourlySummaryOut(BaseModel):
    household_id: str
    period: str = "hourly"
    date: date
    timezone: str
    reading_count: int = Field(default=0, description="Ticks across all buckets of the day.")
    covered_minutes: int = Field(
        default=0, description="Minutes of the local day the readings account for (sum of tick intervals)."
    )
    has_data: bool = Field(
        default=True,
        description="False when the home has never sent a reading; every bucket is then empty.",
    )
    buckets: list[HourlyBucketOut]


class DailyRangeOut(BaseModel):
    """One daily summary per local calendar day of [start, end], oldest first."""

    household_id: str
    timezone: str
    start: date
    end: date
    has_data: bool = Field(
        default=True, description="False when the home has never sent a reading."
    )
    days: list[DailySummaryOut]


class SimulatorDeviceSpec(BaseModel):
    """One appliance the simulator should run. Shape matches DEVICE_CATALOG_JSON."""

    model_config = ConfigDict(extra="allow")

    device_id: str
    device_name: str
    device_type: str
    rated_power_kw: float = Field(ge=0)
    critical: bool = False
    controllable: bool = True
    device_priority: str = "flexible"
    schedule: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _stamp_priority(self) -> SimulatorDeviceSpec:
        self.device_priority = derive_device_priority(
            critical=self.critical, rated_power_kw=self.rated_power_kw
        )
        return self


class SimulatorProfileOut(BaseModel):
    """Onboarding → generator knobs. Fetched by the simulator at startup."""

    household_id: str
    system_type: str
    panel_type: str
    panel_qty: int
    solar_capacity_kwp: float
    inverter_capacity_kw: float
    battery_present: bool
    battery_capacity_kwh: float
    battery_usable_capacity_kwh: float
    battery_minimum_soc_percent: float
    battery_max_charge_power_kw: float
    battery_max_discharge_power_kw: float
    grid_available: bool
    zero_export_mode: bool
    location: str | None = None
    primary_goal: str = "maximize_self_consumption"
    tariff_type: str | None = None
    tariff_rate: float | None = None
    export_credit_inr_per_kwh: float | None = None
    meter_type: str | None = None
    devices: list[SimulatorDeviceSpec] = Field(default_factory=list)
    text: str = ""
    schema_version: str = "1.1.0"


class SimulatorProfileListOut(BaseModel):
    profiles: list[SimulatorProfileOut]


class AssistantContextOut(BaseModel):
    """Combined live + daily + profile payload for the energy assistant."""

    household_id: str
    generated_at: datetime
    profile: SimulatorProfileOut
    live: LiveEnergyOut | None = None
    daily: DailySummaryOut | None = None
    text: str
