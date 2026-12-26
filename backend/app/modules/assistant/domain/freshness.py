"""
Stale-data guard.

A recommendation built on old telemetry is worse than no recommendation, so
the workflow downgrades confidence and warns when data is older than
`AI_STALE_DATA_SECONDS`.

That threshold assumes the simulator's push-every-few-seconds feed. A real inverter connector polls the vendor
every 5-15 minutes, so its latest reading is normally minutes old: any other `data_source` is held to
2 x `CONNECTOR_STALE_AFTER_SECONDS` instead (`stale_threshold_seconds`).
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum

from pydantic import BaseModel

from app.core.config import settings


SIMULATOR_SOURCE = "simulator"


def is_connector_source(data_source: str | None) -> bool:
    """True for a real inverter feed (a polled connector or a webhook); False for the simulator or an unknown source."""
    source = (data_source or "").strip().lower()
    return bool(source) and source != SIMULATOR_SOURCE


def stale_threshold_seconds(
    data_source: str | None, base_seconds: int, *, connector_stale_after_seconds: int | None = None
) -> int:
    """
    How old a reading from `data_source` may be before it is stale.

    The simulator, and a reading whose source is unknown, keep `base_seconds`. Any other source (a polled inverter
    connector or a webhook) may be up to 2 x `CONNECTOR_STALE_AFTER_SECONDS` old, and never less than `base_seconds`.
    """
    if not is_connector_source(data_source):
        return int(base_seconds)
    if connector_stale_after_seconds is None:
        connector_stale_after_seconds = settings.CONNECTOR_STALE_AFTER_SECONDS
    return max(int(base_seconds), 2 * int(connector_stale_after_seconds))


class FreshnessStatus(StrEnum):
    FRESH = "fresh"
    STALE = "stale"
    MISSING = "missing"


class DataFreshness(BaseModel):
    status: FreshnessStatus
    data_time: datetime | None = None
    age_seconds: int | None = None
    threshold_seconds: int
    message: str | None = None


def _humanize(seconds: int) -> str:
    if seconds < 120:
        return f"{seconds} seconds"
    minutes = seconds // 60
    if minutes < 120:
        return f"{minutes} minutes"
    hours = minutes // 60
    if hours < 48:
        return f"{hours} hours"
    return f"{hours // 24} days"


def assess_freshness(
    data_time: datetime | None,
    *,
    now: datetime,
    threshold_seconds: int,
    data_source: str | None = None,
) -> DataFreshness:
    """`threshold_seconds` is the simulator threshold; pass `data_source` to widen it for a real connector."""
    threshold_seconds = stale_threshold_seconds(data_source, threshold_seconds)
    if data_time is None:
        return DataFreshness(
            status=FreshnessStatus.MISSING,
            threshold_seconds=threshold_seconds,
            message="No telemetry is available for this home yet.",
        )
    stamp = data_time if data_time.tzinfo else data_time.replace(tzinfo=timezone.utc)
    current = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    # Clock skew or a fast-forward simulator can stamp ticks slightly ahead.
    age = max(0, int((current - stamp).total_seconds()))
    if age > threshold_seconds:
        return DataFreshness(
            status=FreshnessStatus.STALE,
            data_time=stamp,
            age_seconds=age,
            threshold_seconds=threshold_seconds,
            message=(
                f"The latest energy data is {_humanize(age)} old, so it may not reflect "
                "what is happening now. Treat this answer as indicative only."
            ),
        )
    return DataFreshness(
        status=FreshnessStatus.FRESH,
        data_time=stamp,
        age_seconds=age,
        threshold_seconds=threshold_seconds,
    )
