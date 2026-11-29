"""
Energy business logic: normalize ingest, project live views, aggregate kWh.

The store is in-memory. Aggregation walks the ring buffer — sufficient until
a time-series table exists. Monthly summaries are not offered here because
the buffer cannot represent a month.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.config import settings
from app.core.exceptions import EnergyNotFoundError
from app.modules.energy.daily_aggregate import (
    WindowAggregate,
    aggregate_records,
    aggregate_timescale,
    coverage_ratio,
    expected_minutes,
    is_partial,
)
from app.modules.energy.hourly_aggregate import (
    HourAggregate,
    aggregate_hours_records,
    aggregate_hours_timescale,
)
from app.modules.energy.insights import (
    combined_text,
    daily_summary_text,
    estimated_savings_inr,
    live_snapshot_text,
    tariff_from_system,
)
from app.modules.energy.profile import build_simulator_profile
from app.modules.energy.schemas import (
    AssistantContextOut,
    BatteryStatusOut,
    DailySummaryOut,
    DevicesOut,
    EnergyFlows,
    GridStatusOut,
    HistoryOut,
    HomeLocationOut,
    HourlyBucketOut,
    HourlySummaryOut,
    LiveEnergyOut,
    LoadSnapshotOut,
    SolarSnapshotOut,
    TelemetryRecord,
    WeatherOut,
)
from app.modules.energy.store import EnergyStore
from app.modules.energy.timescale_store import TimescaleTelemetryStore
from app.modules.energy.redis_live import RedisLiveStore
from app.modules.onboarding.enums import SystemType
from app.modules.onboarding.models import SolarSystem

logger = logging.getLogger("volta.energy")

_DEFAULT_INTERVAL_HOURS = 60.0 / 3600.0


def _round_kwh(value: float) -> float:
    return round(value, 6)


def _extra(record: TelemetryRecord) -> dict[str, Any]:
    extra = record.model_extra or {}
    return extra if isinstance(extra, dict) else {}


def infer_interval_hours(record: TelemetryRecord) -> float:
    """
    Recover the tick length so charge/discharge kWh can be derived from kW.

    Prefer solar or load interval energy / power (what the simulator already
    computed). Fall back to one simulated minute.
    """
    if record.solar_power_kw > 1e-6:
        hours = record.solar_energy_interval_kwh / record.solar_power_kw
        if 0 < hours <= 1.0:
            return hours
    if record.home_load_power_kw > 1e-6:
        hours = record.home_consumption_interval_kwh / record.home_load_power_kw
        if 0 < hours <= 1.0:
            return hours
    return _DEFAULT_INTERVAL_HOURS


def apply_energy_balance(record: TelemetryRecord, tolerance_kw: float) -> TelemetryRecord:
    """Recompute AC-bus check so a producer cannot self-certify a bad tick."""
    inputs = (
        record.solar_power_kw
        + record.grid_import_power_kw
        + record.battery_discharge_power_kw
    )
    outputs = (
        record.home_load_power_kw
        + record.grid_export_power_kw
        + record.battery_charge_power_kw
    )
    error = inputs - outputs
    valid = abs(error) <= tolerance_kw
    payload = record.model_dump()
    payload["energy_balance_error_kw"] = round(error, 6)
    payload["energy_balance_valid"] = valid
    payload["energy_balance_status"] = "valid" if valid else "warning"
    warnings = list(payload.get("warnings") or [])
    if not valid:
        msg = f"energy_balance_error_kw={error:.4f} exceeds tolerance={tolerance_kw:.4f}"
        if msg not in warnings:
            warnings.append(msg)
        logger.warning("household=%s %s", record.household_id, msg)
    payload["warnings"] = warnings
    return TelemetryRecord.model_validate(payload)


def normalize_record(record: TelemetryRecord, tolerance_kw: float) -> TelemetryRecord:
    hours = infer_interval_hours(record)
    payload = record.model_dump()

    if record.grid_import_interval_kwh <= 0 and record.grid_import_power_kw > 0:
        payload["grid_import_interval_kwh"] = _round_kwh(record.grid_import_power_kw * hours)
    if record.grid_export_interval_kwh <= 0 and record.grid_export_power_kw > 0:
        payload["grid_export_interval_kwh"] = _round_kwh(record.grid_export_power_kw * hours)
    if record.battery_charge_interval_kwh <= 0 and record.battery_charge_power_kw > 0:
        payload["battery_charge_interval_kwh"] = _round_kwh(record.battery_charge_power_kw * hours)
    if record.battery_discharge_interval_kwh <= 0 and record.battery_discharge_power_kw > 0:
        payload["battery_discharge_interval_kwh"] = _round_kwh(
            record.battery_discharge_power_kw * hours
        )

    normalized = TelemetryRecord.model_validate(payload)
    return apply_energy_balance(normalized, tolerance_kw)


def _live_text(record: TelemetryRecord) -> str:
    return live_snapshot_text(
        timestamp=record.timestamp,
        solar_kw=record.solar_power_kw,
        load_kw=record.home_load_power_kw,
        battery_soc_percent=record.battery_soc_percent,
        battery_status=record.battery_status,
        grid_status=record.grid_status,
        import_kw=record.grid_import_power_kw,
        export_kw=record.grid_export_power_kw,
        energy_balance_status=record.energy_balance_status,
        data_quality=record.data_quality,
    )


def _household_tz(record: TelemetryRecord) -> tzinfo:
    """
    Zone that defines the household's calendar day.

    Prefer the IANA zone on the tick's location (e.g. Asia/Kolkata) so day
    boundaries do not depend on how a producer serialised the timestamp
    (a UTC "Z" tick would otherwise make the day start at 05:30 IST).
    """
    loc = _extra(record).get("location")
    if isinstance(loc, dict):
        name = loc.get("timezone")
        if isinstance(name, str) and name.strip():
            try:
                return ZoneInfo(name.strip())
            except (ZoneInfoNotFoundError, ValueError):
                logger.warning("unknown household timezone %r", name)
    return record.timestamp.tzinfo or timezone.utc


def _tz_name(tz: tzinfo, sample: datetime) -> str:
    name = getattr(tz, "key", None)
    if isinstance(name, str) and name:
        return name
    return sample.astimezone(tz).tzname() or "UTC"


def _savings_unavailable_reason(
    system: SolarSystem | None, reading_count: int, savings: float | None
) -> str | None:
    if reading_count == 0:
        return "no_data"
    if savings is not None:
        return None
    if system is not None and system.system_type == SystemType.OFF_GRID.value:
        return "off_grid"
    return "no_tariff"


def to_battery(record: TelemetryRecord) -> BatteryStatusOut:
    extra = _extra(record)
    fault = extra.get("battery_fault_code")
    return BatteryStatusOut(
        soc_percent=record.battery_soc_percent,
        soh_percent=record.battery_soh_percent,
        charge_power_kw=record.battery_charge_power_kw,
        discharge_power_kw=record.battery_discharge_power_kw,
        energy_available_kwh=record.battery_energy_available_kwh,
        status=record.battery_status,
        temperature_c=extra.get("battery_temperature_c"),
        # The simulator reports 0 for "no fault".
        fault_code=str(fault) if fault not in (None, "", 0, "0") else None,
    )


def to_grid(record: TelemetryRecord) -> GridStatusOut:
    extra = _extra(record)
    return GridStatusOut(
        status=record.grid_status,
        import_power_kw=record.grid_import_power_kw,
        export_power_kw=record.grid_export_power_kw,
        total_import_kwh=record.total_import_kwh,
        total_export_kwh=record.total_export_kwh,
        voltage_v=extra.get("grid_voltage_v"),
        frequency_hz=extra.get("grid_frequency_hz"),
    )


def _location_out(extra: dict[str, Any]) -> HomeLocationOut | None:
    loc = extra.get("location")
    if isinstance(loc, str) and loc.strip():
        text = loc.strip()
        return HomeLocationOut(name=text, label=text, query=text)
    if not isinstance(loc, dict):
        return None
    name = loc.get("name") or loc.get("query")
    if not name and loc.get("latitude") is None:
        return None
    admin1 = loc.get("admin1")
    country = loc.get("country")
    parts = [str(name)] if name else []
    if admin1 and admin1 != name:
        parts.append(str(admin1))
    if country:
        parts.append(str(country))
    return HomeLocationOut(
        name=str(name) if name else None,
        label=", ".join(parts) if parts else None,
        latitude=loc.get("latitude"),
        longitude=loc.get("longitude"),
        timezone=loc.get("timezone"),
        admin1=str(admin1) if admin1 else None,
        country=str(country) if country else None,
        query=str(loc["query"]) if loc.get("query") else None,
        source=str(loc["source"]) if loc.get("source") else None,
    )


def _is_gps_or_unnamed(loc: object) -> bool:
    if loc is None:
        return True
    if isinstance(loc, str):
        return not loc.strip()
    if not isinstance(loc, dict):
        return True
    name = str(loc.get("name") or "").strip()
    return loc.get("source") == "browser-gps" or name in {"", "Current location"}


def stamp_onboarding_place(
    record: TelemetryRecord, place: str | None
) -> TelemetryRecord:
    """Keep the onboarding city on the tick when GPS leftover coords are stored."""
    text = (place or "").strip()
    if not text:
        return record
    extra = _extra(record)
    if not _is_gps_or_unnamed(extra.get("location")):
        return record
    payload = record.model_dump()
    payload["location"] = {
        "name": text,
        "label": text,
        "query": text,
        "source": "onboarding",
    }
    return TelemetryRecord.model_validate(payload)


def to_live(record: TelemetryRecord) -> LiveEnergyOut:
    extra = _extra(record)
    warnings = extra.get("warnings") or []
    if not isinstance(warnings, list):
        warnings = []
    scenario = extra.get("scenario")
    return LiveEnergyOut(
        household_id=record.household_id,
        timestamp=record.timestamp,
        data_source=record.data_source,
        data_quality=record.data_quality,
        solar=SolarSnapshotOut(
            power_kw=record.solar_power_kw,
            energy_today_kwh=record.solar_energy_today_kwh,
            energy_total_kwh=record.solar_energy_total_kwh,
            energy_interval_kwh=record.solar_energy_interval_kwh,
        ),
        load=LoadSnapshotOut(
            power_kw=record.home_load_power_kw,
            consumption_today_kwh=record.home_consumption_today_kwh,
            consumption_total_kwh=record.home_consumption_total_kwh,
            consumption_interval_kwh=record.home_consumption_interval_kwh,
        ),
        battery=to_battery(record),
        grid=to_grid(record),
        flows=EnergyFlows(
            solar_to_home_kw=record.solar_to_home_kw,
            solar_to_battery_kw=record.solar_to_battery_kw,
            solar_to_grid_kw=record.solar_to_grid_kw,
            battery_to_home_kw=record.battery_to_home_kw,
            grid_to_home_kw=record.grid_to_home_kw,
            unserved_load_kw=record.unserved_load_kw,
            solar_curtailed_kw=float(extra.get("solar_curtailed_kw") or 0.0),
            grid_to_battery_kw=float(extra.get("grid_to_battery_kw") or 0.0),
        ),
        devices=list(record.devices),
        weather=record.weather,
        location=_location_out(extra),
        energy_balance_status=record.energy_balance_status,
        energy_balance_error_kw=record.energy_balance_error_kw,
        energy_balance_valid=record.energy_balance_valid,
        scenario=str(scenario) if scenario else None,
        warnings=[str(item) for item in warnings],
        text=_live_text(record),
    )


class EnergyService:
    def __init__(
        self,
        store: EnergyStore,
        timescale: TimescaleTelemetryStore | None = None,
        redis_live: RedisLiveStore | None = None,
    ) -> None:
        self.store = store
        self.timescale = timescale
        self.redis_live = redis_live
        self._tolerance_kw = settings.ENERGY_BALANCE_TOLERANCE_KW

    async def ingest(self, record: TelemetryRecord) -> TelemetryRecord:
        normalized = normalize_record(record, self._tolerance_kw)
        await self.store.put(normalized)
        if self.timescale is not None:
            await self.timescale.upsert(normalized)
        if self.redis_live is not None:
            try:
                await self.redis_live.set_and_publish(normalized)
            except Exception:
                logger.exception("redis live update failed after ingest")
        return normalized

    async def _require_latest(self, household_id: str) -> TelemetryRecord:
        if self.redis_live is not None:
            latest = await self.redis_live.get_latest(household_id)
            if latest is not None:
                return latest
        if self.timescale is not None:
            latest = await self.timescale.get_latest(household_id)
            if latest is not None:
                return latest
        latest = await self.store.get_latest(household_id)
        if latest is None:
            raise EnergyNotFoundError(
                f"No telemetry found for household '{household_id}'."
            )
        return latest

    async def get_live(
        self, household_id: str, onboarding_location: str | None = None
    ) -> LiveEnergyOut:
        record = stamp_onboarding_place(
            await self._require_latest(household_id), onboarding_location
        )
        return to_live(record)

    async def get_battery(self, household_id: str) -> BatteryStatusOut:
        return to_battery(await self._require_latest(household_id))

    async def get_grid(self, household_id: str) -> GridStatusOut:
        return to_grid(await self._require_latest(household_id))

    async def get_devices(self, household_id: str) -> DevicesOut:
        latest = await self._require_latest(household_id)
        return DevicesOut(
            household_id=latest.household_id,
            timestamp=latest.timestamp,
            devices=list(latest.devices),
        )

    async def get_weather(self, household_id: str) -> WeatherOut:
        latest = await self._require_latest(household_id)
        return WeatherOut(
            household_id=latest.household_id,
            timestamp=latest.timestamp,
            weather=latest.weather,
        )

    async def get_history(self, household_id: str, limit: int = 120) -> HistoryOut:
        cap = min(limit, 2000)
        if self.timescale is not None:
            records = await self.timescale.get_history(household_id, limit=cap)
            if records:
                return HistoryOut(
                    household_id=household_id,
                    count=len(records),
                    records=records,
                )
        await self._require_latest(household_id)
        records = await self.store.get_history(household_id, limit=cap)
        return HistoryOut(
            household_id=household_id,
            count=len(records),
            records=records,
        )

    async def _aggregate_window(
        self, household_id: str, start: datetime, end: datetime, tz: tzinfo
    ) -> WindowAggregate:
        sessions = getattr(self.timescale, "_sessions", None) if self.timescale else None
        if sessions is not None:
            # Sum typed columns in SQL — never ship a day of JSON payloads to Python.
            return await aggregate_timescale(sessions, household_id, start, end)
        if self.timescale is not None:
            rows = await self.timescale.fetch_range(household_id, start, end)
        else:
            history = await self.store.get_history(household_id)
            rows = [row for row in history if start <= row.timestamp.astimezone(tz) < end]
        return aggregate_records(rows)

    async def get_daily(
        self,
        household_id: str,
        day: date | None = None,
        system: SolarSystem | None = None,
        now: datetime | None = None,
    ) -> DailySummaryOut:
        latest = await self._require_latest(household_id)
        tz = _household_tz(latest)
        target = day or latest.timestamp.astimezone(tz).date()
        start = datetime(target.year, target.month, target.day, tzinfo=tz)
        end = datetime.combine(target + timedelta(days=1), datetime.min.time(), tzinfo=tz)
        agg = await self._aggregate_window(household_id, start, end, tz)
        totals = agg.totals
        tz_name = _tz_name(tz, start)
        tariff = tariff_from_system(system)
        savings = (
            estimated_savings_inr(
                solar_generation_kwh=totals.solar_generation_kwh,
                grid_export_kwh=totals.grid_export_kwh,
                tariff=tariff,
            )
            if agg.reading_count
            else None
        )
        elapsed = expected_minutes(start, end, now or datetime.now(timezone.utc))
        ratio = coverage_ratio(agg.covered_minutes, elapsed)
        narrative = daily_summary_text(
            day=target,
            timezone_name=tz_name,
            reading_count=agg.reading_count,
            solar_generation_kwh=totals.solar_generation_kwh,
            home_consumption_kwh=totals.home_consumption_kwh,
            grid_import_kwh=totals.grid_import_kwh,
            grid_export_kwh=totals.grid_export_kwh,
            battery_charge_kwh=totals.battery_charge_kwh,
            battery_discharge_kwh=totals.battery_discharge_kwh,
            peak_load=agg.peak_load_kw,
            estimated_savings=savings,
            tariff=tariff,
        )
        return DailySummaryOut(
            household_id=household_id,
            date=target,
            timezone=tz_name,
            reading_count=agg.reading_count,
            period_start=agg.first_at,
            period_end=agg.last_at,
            peak_load_kw=agg.peak_load_kw,
            estimated_savings=savings,
            tariff_rate=tariff.tariff_rate,
            export_credit_inr_per_kwh=tariff.export_credit_inr_per_kwh,
            savings_method=tariff.savings_method,
            savings_unavailable_reason=_savings_unavailable_reason(
                system, agg.reading_count, savings
            ),
            covered_minutes=agg.covered_minutes,
            expected_minutes=elapsed,
            coverage_ratio=ratio,
            is_partial=is_partial(agg.reading_count, ratio),
            text=narrative,
            **totals.model_dump(),
        )

    async def _aggregate_hours(
        self, household_id: str, start: datetime, end: datetime
    ) -> list[HourAggregate]:
        sessions = getattr(self.timescale, "_sessions", None) if self.timescale else None
        if sessions is not None:
            # GROUP BY hour in SQL — never ship a day of JSON payloads to Python.
            return await aggregate_hours_timescale(sessions, household_id, start, end)
        if self.timescale is not None:
            rows = await self.timescale.fetch_range(household_id, start, end)
        else:
            rows = await self.store.get_history(household_id)
        return aggregate_hours_records(rows, start, end)

    async def get_hourly(
        self,
        household_id: str,
        day: date | None = None,
        now: datetime | None = None,
    ) -> HourlySummaryOut:
        latest = await self._require_latest(household_id)
        tz = _household_tz(latest)
        target = day or latest.timestamp.astimezone(tz).date()
        start = datetime(target.year, target.month, target.day, tzinfo=tz)
        end = datetime.combine(target + timedelta(days=1), datetime.min.time(), tzinfo=tz)
        hours = await self._aggregate_hours(household_id, start, end)
        at = now or datetime.now(timezone.utc)
        out: list[HourlyBucketOut] = []
        for hour in hours:
            elapsed = expected_minutes(hour.hour_start, hour.hour_start + timedelta(hours=1), at)
            out.append(
                HourlyBucketOut(
                    hour_start=hour.hour_start,
                    reading_count=hour.reading_count,
                    covered_minutes=hour.covered_minutes,
                    expected_minutes=elapsed,
                    coverage_ratio=coverage_ratio(hour.covered_minutes, elapsed),
                    **hour.totals.model_dump(),
                )
            )
        return HourlySummaryOut(
            household_id=household_id,
            date=target,
            timezone=_tz_name(tz, start),
            reading_count=sum(hour.reading_count for hour in hours),
            covered_minutes=sum(hour.covered_minutes for hour in hours),
            buckets=out,
        )

    async def get_assistant_context(
        self,
        system: SolarSystem,
        day: date | None = None,
    ) -> AssistantContextOut:
        """Profile always; live and daily when ticks exist."""
        profile = build_simulator_profile(system)
        live: LiveEnergyOut | None = None
        daily: DailySummaryOut | None = None
        try:
            live = await self.get_live(system.household_id, system.location)
        except EnergyNotFoundError:
            live = None
        try:
            daily = await self.get_daily(
                system.household_id, day=day, system=system
            )
        except EnergyNotFoundError:
            daily = None
        return AssistantContextOut(
            household_id=system.household_id,
            generated_at=datetime.now(timezone.utc),
            profile=profile,
            live=live,
            daily=daily,
            text=combined_text(
                profile.text,
                live.text if live else None,
                daily.text if daily else None,
            ),
        )
