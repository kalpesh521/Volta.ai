"""
Window aggregation for daily summaries, plus data-coverage accounting.

A day of 1 Hz telemetry is ~30-90k ticks of ~4 KB JSON each. Pulling every
payload into Python to add up six columns took tens of seconds per request
(and the Overview fires seven of them), so the Timescale path sums the typed
columns in SQL instead. The in-memory path (tests, no Timescale) walks records.

Coverage is measured in distinct wall-clock minutes that hold at least one
tick, compared with the minutes of the local day that have elapsed. It tells
the UI a day is *partial* (home created mid-day, ingest outage, today so far)
without guessing from kWh.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.energy.schemas import EnergyTotals, TelemetryRecord

# A day is "complete" once ticks cover at least this share of its elapsed minutes.
PARTIAL_COVERAGE_THRESHOLD = 0.9

_AGGREGATE_SQL = text(
    """
    SELECT
        count(*) AS reading_count,
        count(DISTINCT date_trunc('minute', time)) AS covered_minutes,
        min(time) AS first_at,
        max(time) AS last_at,
        coalesce(max(home_load_power_kw), 0) AS peak_load_kw,
        coalesce(sum(solar_energy_interval_kwh), 0) AS solar,
        coalesce(sum(home_consumption_interval_kwh), 0) AS home,
        coalesce(sum(grid_import_interval_kwh), 0) AS imported,
        coalesce(sum(grid_export_interval_kwh), 0) AS exported,
        coalesce(sum(battery_charge_interval_kwh), 0) AS charge,
        coalesce(sum(battery_discharge_interval_kwh), 0) AS discharge
    FROM telemetry_ticks
    WHERE household_id = :household_id
      AND time >= :start
      AND time < :end
    """
)


def _round_kwh(value: float) -> float:
    return round(value, 6)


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
    minutes = {
        row.timestamp.replace(second=0, microsecond=0).timestamp() for row in rows
    }
    return WindowAggregate(
        reading_count=len(rows),
        covered_minutes=len(minutes),
        first_at=rows[0].timestamp if rows else None,
        last_at=rows[-1].timestamp if rows else None,
        peak_load_kw=round(max((row.home_load_power_kw for row in rows), default=0.0), 6),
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
        covered_minutes=int(row["covered_minutes"] or 0),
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
