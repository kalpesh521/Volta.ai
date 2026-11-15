"""
Report periods (pure). A period is a whole number of local calendar days, cut at local midnight in the service zone.

* weekly   Monday to Sunday (ISO weeks). Key `2026-W46`. The week that contains "today" is never reported: it is not over.
* monthly  a calendar month. Key `2026-10`. Month ends and leap Februaries come from the calendar, not from 30-day maths.

`last_complete_period(kind, today)` takes the *local* date, so a run at 00:30 IST on a Monday reports the week that ended
a few minutes ago even though the UTC date is still Sunday. The caller converts with `common.local_day`.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum


class PeriodKind(StrEnum):
    WEEKLY = "weekly"
    MONTHLY = "monthly"


@dataclass(frozen=True)
class Period:
    kind: PeriodKind
    start: date
    end: date  # inclusive last day

    @property
    def days(self) -> list[date]:
        return [self.start + timedelta(days=n) for n in range(self.length)]

    @property
    def length(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def key(self) -> str:
        if self.kind is PeriodKind.WEEKLY:
            iso = self.start.isocalendar()
            return f"{iso.year}-W{iso.week:02d}"
        return f"{self.start.year}-{self.start.month:02d}"

    @property
    def label(self) -> str:
        if self.kind is PeriodKind.MONTHLY:
            return f"{self.start:%B %Y}"
        if self.start.year != self.end.year:
            return f"{self.start.day} {self.start:%b %Y} to {self.end.day} {self.end:%b %Y}"
        return f"{self.start.day} {self.start:%b} to {self.end.day} {self.end:%b %Y}"


def period_containing(kind: PeriodKind, day: date) -> Period:
    if kind is PeriodKind.WEEKLY:
        start = day - timedelta(days=day.weekday())
        return Period(kind, start, start + timedelta(days=6))
    last = calendar.monthrange(day.year, day.month)[1]
    return Period(kind, day.replace(day=1), day.replace(day=last))


def last_complete_period(kind: PeriodKind, today: date) -> Period:
    """The most recent period that ended before `today` (a local date)."""
    current = period_containing(kind, today)
    return period_containing(kind, current.start - timedelta(days=1))


def previous_period(period: Period) -> Period:
    return period_containing(period.kind, period.start - timedelta(days=1))
