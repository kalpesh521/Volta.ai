"""
Hour-bucket aggregation for the hourly summary.

Same problem and fix as `daily_aggregate`: loading a day of 1 Hz ticks as JSON
payloads to sum six columns per hour took tens of seconds, so the Timescale
path groups the typed columns in SQL. The in-memory path (tests, no
Timescale) walks records with the same bucketing rule.

Bucketing rule (both paths): a tick at `ts` belongs to bucket
`floor((ts - day_start) / 1 hour)`, where `day_start` is local midnight in the
household zone. Bucket `i` starts at `day_start + i hours`. Counting elapsed
hours from local midnight keeps the rule zone-generic: it is correct for
half-hour offsets (IST) and yields 23 / 25 buckets on DST change days.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.energy.daily_aggregate import _totals
from app.modules.energy.schemas import EnergyTotals, TelemetryRecord

HOUR = timedelta(hours=1)


def _utc(ts: datetime) -> datetime:
    # Aware datetimes sharing one tzinfo subtract/compare by wall clock in Python;
    # go through UTC so DST days get real elapsed hours.
    return ts.astimezone(timezone.utc)


def _hour_start(start: datetime, index: int) -> datetime:
    return (_utc(start) + index * HOUR).astimezone(start.tzinfo)

_HOURLY_SQL = text(
    """
    SELECT
        floor(extract(epoch FROM (time - CAST(:start AS timestamptz))) / 3600)::int AS bucket,
        count(*) AS reading_count,
        count(DISTINCT date_trunc('minute', time)) AS covered_minutes,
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
    GROUP BY 1
    ORDER BY 1
    """
)


@dataclass(frozen=True)
class HourAggregate:
    hour_start: datetime
    reading_count: int
    covered_minutes: int
    totals: EnergyTotals


def bucket_count(start: datetime, end: datetime) -> int:
    """Hours in the local day [start, end): 24, or 23 / 25 on DST change days."""
    return max(0, int((_utc(end) - _utc(start)) // HOUR))


def _empty(start: datetime, index: int) -> HourAggregate:
    return HourAggregate(
        hour_start=_hour_start(start, index),
        reading_count=0,
        covered_minutes=0,
        totals=_totals(0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
    )


def aggregate_hours_records(
    records: Iterable[TelemetryRecord], start: datetime, end: datetime
) -> list[HourAggregate]:
    n = bucket_count(start, end)
    lo, hi = _utc(start), _utc(end)
    groups: dict[int, list[TelemetryRecord]] = {}
    for row in records:
        ts = _utc(row.timestamp)
        if not (lo <= ts < hi):
            continue
        index = int((ts - lo) // HOUR)
        if 0 <= index < n:
            groups.setdefault(index, []).append(row)
    out: list[HourAggregate] = []
    for index in range(n):
        group = groups.get(index)
        if not group:
            out.append(_empty(start, index))
            continue
        minutes = {
            row.timestamp.replace(second=0, microsecond=0).timestamp() for row in group
        }
        solar = home = imported = exported = charge = discharge = 0.0
        for row in group:
            solar += row.solar_energy_interval_kwh
            home += row.home_consumption_interval_kwh
            imported += row.grid_import_interval_kwh
            exported += row.grid_export_interval_kwh
            charge += row.battery_charge_interval_kwh
            discharge += row.battery_discharge_interval_kwh
        out.append(
            HourAggregate(
                hour_start=_hour_start(start, index),
                reading_count=len(group),
                covered_minutes=len(minutes),
                totals=_totals(solar, home, imported, exported, charge, discharge),
            )
        )
    return out


async def aggregate_hours_timescale(
    sessions: async_sessionmaker[AsyncSession],
    household_id: str,
    start: datetime,
    end: datetime,
) -> list[HourAggregate]:
    async with sessions() as session:
        result = await session.execute(
            _HOURLY_SQL, {"household_id": household_id, "start": start, "end": end}
        )
        rows = result.mappings().all()
    n = bucket_count(start, end)
    out = [_empty(start, index) for index in range(n)]
    for row in rows:
        index = int(row["bucket"])
        if not 0 <= index < n:
            continue
        out[index] = HourAggregate(
            hour_start=_hour_start(start, index),
            reading_count=int(row["reading_count"] or 0),
            covered_minutes=int(row["covered_minutes"] or 0),
            totals=_totals(
                float(row["solar"] or 0.0),
                float(row["home"] or 0.0),
                float(row["imported"] or 0.0),
                float(row["exported"] or 0.0),
                float(row["charge"] or 0.0),
                float(row["discharge"] or 0.0),
            ),
        )
    return out
