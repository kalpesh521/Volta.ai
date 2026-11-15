"""Which homes are due for a Recommender run: the ones without today's marker, and the ones with a fresh major event."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.ambient.common import HouseholdTarget
from app.agents_platform.ambient.recommender.tables import RecommenderRun
from app.agents_platform.budgets.tiers import Tier
from app.models.user import User
from app.modules.assistant.notifications.models import HomeNotification
from app.modules.onboarding.models import SolarSystem

# Notification kinds (written by the automation executor and the alert rules) that mark a change worth re-advising on.
MAJOR_EVENT_KINDS = frozenset({"grid_outage", "low_battery", "high_grid_import", "automation_alert"})


def _targets(rows) -> list[HouseholdTarget]:
    return [HouseholdTarget(user_id=u, household_id=h, tier=Tier.parse(t)) for h, u, t in rows]


async def due_daily(db: AsyncSession, *, run_key: str, limit: int) -> list[HouseholdTarget]:
    """Completed homes with no run for `run_key`, in a stable order so a restart continues where it left off."""
    done = exists().where(RecommenderRun.household_id == SolarSystem.household_id, RecommenderRun.run_key == run_key)
    rows = await db.execute(
        select(SolarSystem.household_id, SolarSystem.user_id, User.plan_tier)
        .join(User, User.id == SolarSystem.user_id)
        .where(SolarSystem.is_complete.is_(True), ~done)
        .order_by(SolarSystem.household_id)
        .limit(limit)
    )
    return _targets(rows.all())


async def due_after_events(db: AsyncSession, *, since: datetime, run_key: str, limit: int) -> list[HouseholdTarget]:
    """Homes with a major-event notification since `since` and no event run for `run_key` yet."""
    done = exists().where(RecommenderRun.household_id == SolarSystem.household_id, RecommenderRun.run_key == run_key)
    event = exists().where(
        HomeNotification.household_id == SolarSystem.household_id,
        HomeNotification.kind.in_(sorted(MAJOR_EVENT_KINDS)),
        HomeNotification.created_at >= since,
    )
    rows = await db.execute(
        select(SolarSystem.household_id, SolarSystem.user_id, User.plan_tier)
        .join(User, User.id == SolarSystem.user_id)
        .where(SolarSystem.is_complete.is_(True), event, ~done)
        .order_by(SolarSystem.household_id)
        .limit(limit)
    )
    return _targets(rows.all())
