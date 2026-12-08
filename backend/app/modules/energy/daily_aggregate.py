"""
Window aggregation for daily summaries, plus data-coverage accounting.

A day of 1 Hz telemetry is ~30-90k ticks of ~4 KB JSON each. Pulling every
payload into Python to add up six columns took tens of seconds per request,
so the Timescale path sums the typed columns in SQL instead. The in-memory
path (tests, no Timescale) walks records with the same rules.

Coverage is the sum of the tick intervals (each tick's interval kWh / kW, the
same inference ingest uses), compared with the minutes of the local day that
have elapsed. Counting distinct wall-clock minutes instead under-reported any
logger slower than one tick a minute (a 5-minute logger looked 20% covered).
It tells the UI a day is *partial* (home created mid-day, ingest outage, today
so far) without guessing from kWh.

Peak demand is the highest 15-minute average of home load (how a DISCOM meter
reads maximum demand), not the single highest 1 Hz tick, which a kettle or a
motor's inrush can set for one second.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.energy.schemas import EnergyTotals, TelemetryRecord

# A day is "complete" once ticks cover at least this share of its elapsed minutes.
PARTIAL_COVERAGE_THRESHOLD = 0.9

# A tick whose interval cannot be inferred (no solar and no load) counts as one minute.
DEFAULT_INTERVAL_HOURS = 60.0 / 3600.0

# Maximum-demand window, in seconds (15 minutes, the Indian DISCOM metering interval).
DEMAND_WINDOW_SECONDS = 15 * 60

# SQL twin of `tick_interval_hours` over the typed columns of telemetry_ticks.
# `0 < kwh / kw <= 1` is written as `0 < kwh <= kw` so no division happens on a guard.
TICK_INTERVAL_HOURS_SQL = f"""
    CASE
        WHEN solar_power_kw > 1e-6
             AND solar_energy_interval_kwh > 0
             AND solar_energy_interval_kwh <= solar_power_kw
            THEN solar_energy_interval_kwh / solar_power_kw
        WHEN home_load_power_kw > 1e-6
             AND home_consumption_interval_kwh > 0
             AND home_consumption_interval_kwh <= home_load_power_kw
            THEN home_consumption_interval_kwh / home_load_power_kw
        ELSE {DEFAULT_INTERVAL_HOURS!r}
    END
"""

_AGGREGATE_SQL = text(
    f"""
    WITH ticks AS (
        SELECT
            time,
            home_load_power_kw,
            solar_energy_interval_kwh,
            home_consumption_interval_kwh,
            grid_import_interval_kwh,
            grid_export_interval_kwh,
            battery_charge_interval_kwh,
            battery_discharge_interval_kwh,
            {TICK_INTERVAL_HOURS_SQL} AS interval_hours
        FROM telemetry_ticks
        WHERE household_id = :household_id
          AND time >= :start
          AND time < :end
    ),
    demand AS (
        SELECT avg(home_load_power_kw) AS kw
        FROM ticks
        GROUP BY time_bucket(INTERVAL '{DEMAND_WINDOW_SECONDS} seconds', time)
    )
    SELECT
        count(*) AS reading_count,
        coalesce(sum(interval_hours), 0) * 60 AS covered_minutes,
        min(time) AS first_at,
        max(time) AS last_at,
        (SELECT coalesce(max(kw), 0) FROM demand) AS peak_load_kw,
        coalesce(sum(solar_energy_interval_kwh), 0) AS solar,
        coalesce(sum(home_consumption_interval_kwh), 0) AS home,
        coalesce(sum(grid_import_interval_kwh), 0) AS imported,
        coalesce(sum(grid_export_interval_kwh), 0) AS exported,
        coalesce(sum(battery_charge_interval_kwh), 0) AS charge,
        coalesce(sum(battery_discharge_interval_kwh), 0) AS discharge
    FROM ticks
    """
)


def _round_kwh(value: float) -> float:
    return round(value, 6)


def tick_interval_hours(record: TelemetryRecord) -> float:
    """
    Recover the tick length from the producer's own numbers.

    Prefer solar or load interval energy / power (what the simulator or logger
    already computed). Fall back to one minute.
    """
    if record.solar_power_kw > 1e-6:
        hours = record.solar_energy_interval_kwh / record.solar_power_kw
        if 0 < hours <= 1.0:
            return hours
    if record.home_load_power_kw > 1e-6:
        hours = record.home_consumption_interval_kwh / record.home_load_power_kw
        if 0 < hours <= 1.0:
            return hours
    return DEFAULT_INTERVAL_HOURS


def covered_minutes_of(records: Iterable[TelemetryRecord]) -> int:
    """Minutes the ticks account for: the sum of their intervals."""
    return int(round(sum(tick_interval_hours(row) for row in records) * 60))


def peak_demand_kw(records: Iterable[TelemetryRecord]) -> float:
    """Highest average home load over a 15-minute window aligned to the epoch (as `time_bucket` aligns them)."""
    windows: dict[int, list[float]] = defaultdict(list)
    for row in records:
        windows[int(row.timestamp.timestamp() // DEMAND_WINDOW_SECONDS)].append(row.home_load_power_kw)
    return round(max((sum(kws) / len(kws) for kws in windows.values()), default=0.0), 6)


@dataclass(frozen=True)
class WindowAggregate:
    reading_count: int
    covered_minutes: int
    first_at: datetime | None
    last_at: datetime | None
    peak_load_kw: float
    totals: EnergyTotals


def _totals(
    solar: float,
    home: float,
    imported: float,
    exported: float,
    charge: float,
    discharge: float,
) -> EnergyTotals:
    return EnergyTotals(
        solar_generation_kwh=_round_kwh(solar),
        home_consumption_kwh=_round_kwh(home),
        grid_import_kwh=_round_kwh(imported),
        grid_export_kwh=_round_kwh(exported),
        battery_charge_kwh=_round_kwh(charge),
        battery_discharge_kwh=_round_kwh(discharge),
    )


def aggregate_records(records: Iterable[TelemetryRecord]) -> WindowAggregate:
    rows = sorted(records, key=lambda row: row.timestamp)
    return WindowAggregate(
        reading_count=len(rows),
        covered_minutes=covered_minutes_of(rows),
        first_at=rows[0].timestamp if rows else None,
        last_at=rows[-1].timestamp if rows else None,
        peak_load_kw=peak_demand_kw(rows),
        totals=_totals(
            sum(row.solar_energy_interval_kwh for row in rows),
            sum(row.home_consumption_interval_kwh for row in rows),
            sum(row.grid_import_interval_kwh for row in rows),
            sum(row.grid_export_interval_kwh for row in rows),
            sum(row.battery_charge_interval_kwh for row in rows),
            sum(row.battery_discharge_interval_kwh for row in rows),
        ),
    )


async def aggregate_timescale(
    sessions: async_sessionmaker[AsyncSession],
    household_id: str,
    start: datetime,
    end: datetime,
) -> WindowAggregate:
    async with sessions() as session:
        result = await session.execute(
            _AGGREGATE_SQL, {"household_id": household_id, "start": start, "end": end}
        )
        row = result.mappings().one()
    count = int(row["reading_count"] or 0)
    tz = start.tzinfo
    first_at = row["first_at"]
    last_at = row["last_at"]
    return WindowAggregate(
        reading_count=count,
        covered_minutes=int(round(float(row["covered_minutes"] or 0))),
        first_at=first_at.astimezone(tz) if first_at is not None and tz else first_at,
        last_at=last_at.astimezone(tz) if last_at is not None and tz else last_at,
        peak_load_kw=round(float(row["peak_load_kw"] or 0.0), 6),
        totals=_totals(
            float(row["solar"] or 0.0),
            float(row["home"] or 0.0),
            float(row["imported"] or 0.0),
            float(row["exported"] or 0.0),
            float(row["charge"] or 0.0),
            float(row["discharge"] or 0.0),
        ),
    )


def expected_minutes(start: datetime, end: datetime, now: datetime) -> int:
    """Minutes of [start, end) that have already happened at `now`."""
    stop = min(end, now)
    if stop <= start:
        return 0
    return int((stop - start) / timedelta(minutes=1))


def coverage_ratio(covered: int, expected: int) -> float | None:
    if expected <= 0:
        return None
    return round(min(1.0, covered / expected), 4)


def is_partial(reading_count: int, ratio: float | None) -> bool:
    """Has data, but not for most of the (elapsed) day."""
    if reading_count == 0 or ratio is None:
        return False
    return ratio < PARTIAL_COVERAGE_THRESHOLD
