"""
Calendar windows for token budgets. Pure functions of an instant and a zone, so the boundaries are testable.

* The **daily** budget is a UTC day (unchanged since Phase 2).
* The **monthly** budget is a calendar month in the *service's* time zone (`AI_TENANT_BUDGET_TIMEZONE`, default the
  ambient agents' `AI_AMBIENT_TIMEZONE`, Asia/Kolkata), so "the 1st" is the 1st the household lives, not 05:30 later.
  A month key is `YYYYMM` of the local date; the counter changes the instant the local month does.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

_MIN_SECONDS = 1  # a window that has "0 seconds left" would tell a client to retry immediately


def day_window(now: datetime) -> tuple[str, int]:
    """(`YYYYMMDD`, seconds until the next UTC midnight)."""
    now = now.astimezone(timezone.utc)
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return f"{now:%Y%m%d}", max(_MIN_SECONDS, int((tomorrow - now).total_seconds()))


def month_window(now: datetime, zone: ZoneInfo) -> tuple[str, int]:
    """(`YYYYMM` of the local date, seconds until the local month ends). `now` must be timezone-aware."""
    local = now.astimezone(zone)
    year, month = (local.year + 1, 1) if local.month == 12 else (local.year, local.month + 1)
    boundary = datetime(year, month, 1, tzinfo=zone)
    # Subtract in UTC: two datetimes sharing a ZoneInfo subtract as wall-clock times and would ignore a DST change.
    seconds = (boundary.astimezone(timezone.utc) - now.astimezone(timezone.utc)).total_seconds()
    return f"{local:%Y%m}", max(_MIN_SECONDS, int(seconds))
