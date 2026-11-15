"""
Daily history totals for the ambient agents, read through the existing energy service.

This repository has no Timescale continuous aggregates: the only history reads are `EnergyService.get_daily(...)`
(one range query per local day on the telemetry hypertable, or the in-memory ring buffer without Timescale). The
ambient agents therefore aggregate per day with that API and sum in Python. A weekly report is 7 reads and a monthly
one up to 31, plus the same again for the comparison period; that is acceptable for a nightly or monthly batch and is
the reason continuous aggregates are a follow-up (tracker 4.4c), not a prerequisite.

`DayTotals` is a plain value: the pure engines of both agents depend on it and never on the energy service.
"""
from __future__ import annotations

import asyncio
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from app.modules.energy.schemas import DailySummaryOut


@dataclass(frozen=True)
class DayTotals:
    day: date
    solar_kwh: float
    consumption_kwh: float
    import_kwh: float
    export_kwh: float
    peak_load_kw: float = 0.0
    reading_count: int = 0

    @property
    def self_consumed_kwh(self) -> float:
        """Solar that was not exported: used at home or stored in the battery. Never negative."""
        return max(0.0, self.solar_kwh - self.export_kwh)


@dataclass(frozen=True)
class Totals:
    """A sum of days, with how many days it really covers."""

    days_with_data: int
    solar_kwh: float
    consumption_kwh: float
    import_kwh: float
    export_kwh: float

    @property
    def self_consumption_percent(self) -> float | None:
        """Share of generated solar that stayed in the home (not exported). None when nothing was generated."""
        if self.solar_kwh <= 0:
            return None
        return max(0.0, min(100.0, (self.solar_kwh - self.export_kwh) / self.solar_kwh * 100.0))


def sum_days(days: Iterable[DayTotals]) -> Totals:
    rows = [d for d in days]
    return Totals(
        days_with_data=len(rows),
        solar_kwh=sum(d.solar_kwh for d in rows),
        consumption_kwh=sum(d.consumption_kwh for d in rows),
        import_kwh=sum(d.import_kwh for d in rows),
        export_kwh=sum(d.export_kwh for d in rows),
    )


def day_from_summary(summary: DailySummaryOut) -> DayTotals | None:
    """None for a day with no readings: it is a gap in the data, not a day of zero energy."""
    if summary.reading_count <= 0:
        return None
    return DayTotals(
        day=summary.date,
        solar_kwh=summary.solar_generation_kwh,
        consumption_kwh=summary.home_consumption_kwh,
        import_kwh=summary.grid_import_kwh,
        export_kwh=summary.grid_export_kwh,
        peak_load_kw=summary.peak_load_kw,
        reading_count=summary.reading_count,
    )


class DailySource(Protocol):
    async def daily(self, day: date | None = None) -> DailySummaryOut | None: ...


async def load_days(source: DailySource, days: Sequence[date], *, concurrency: int = 4) -> list[DayTotals]:
    """Totals for the days that have readings, oldest first. A day whose read fails is a gap (never an error)."""
    gate = asyncio.Semaphore(max(1, concurrency))

    async def one(day: date) -> DayTotals | None:
        async with gate:
            try:
                summary = await source.daily(day)
            except (OSError, TimeoutError, ConnectionError):
                return None
        return None if summary is None else day_from_summary(summary)

    found = await asyncio.gather(*(one(d) for d in days))
    return sorted((d for d in found if d is not None), key=lambda d: d.day)
