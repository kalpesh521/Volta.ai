"""Shared plumbing of the ambient workers: the service calendar, the unit of work, and the energy service."""
from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.budgets.tiers import Tier
from app.core.config import settings as core_settings
from app.core.database import AsyncSessionLocal
from app.modules.energy.service import EnergyService
from app.modules.energy.store import energy_store

Clock = Callable[[], datetime]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def service_zone(name: str) -> ZoneInfo:
    return ZoneInfo(name)


def local_day(now: datetime, zone: ZoneInfo) -> date:
    """The calendar day `now` falls on in the service's zone. A naive `now` is taken as UTC."""
    aware = now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
    return aware.astimezone(zone).date()


@dataclass(frozen=True)
class HouseholdTarget:
    """A home due for work. The tier decides which agents' output the home may receive."""

    user_id: uuid.UUID
    household_id: str
    tier: Tier

    def __str__(self) -> str:  # for logs: the home id only, never the user id
        return self.household_id


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """One unit of work per household: commit on success, roll back on any error."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


@asynccontextmanager
async def open_energy_service() -> AsyncIterator[EnergyService]:
    """
    The energy service as the API builds it in its lifespan: live snapshot from Redis, history from Timescale. A worker
    has no API process to borrow them from. Without `TELEMETRY_IO_ENABLED` it falls back to the in-memory store, which
    is empty in a worker, so every home reports `no_data` (that is the honest answer, not an error).
    """
    timescale = redis_live = None
    if core_settings.TELEMETRY_IO_ENABLED:
        from app.modules.energy.redis_live import RedisLiveStore
        from app.modules.energy.timescale_store import TimescaleTelemetryStore

        timescale = TimescaleTelemetryStore()
        await timescale.connect()
        redis_live = RedisLiveStore()
        await redis_live.connect()
    try:
        yield EnergyService(energy_store, timescale=timescale, redis_live=redis_live)
    finally:
        if timescale is not None:
            await timescale.close()
        if redis_live is not None:
            await redis_live.close()
