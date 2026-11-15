"""Which homes still need a report for a period."""
from __future__ import annotations

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.ambient.common import HouseholdTarget
from app.agents_platform.ambient.reporter.periods import Period
from app.agents_platform.ambient.reporter.tables import ReportRow
from app.agents_platform.budgets.tiers import Tier
from app.models.user import User
from app.modules.onboarding.models import SolarSystem


async def homes_without_report(
    db: AsyncSession, period: Period, *, after: str | None, limit: int, household_id: str | None = None
) -> list[HouseholdTarget]:
    """
    Completed homes with no report for `period`, ordered by household id. `after` is a keyset cursor (the last id of the
    previous page), so a run walks every home once however many there are, without OFFSET.
    """
    done = exists().where(
        ReportRow.household_id == SolarSystem.household_id,
        ReportRow.period_kind == period.kind.value,
        ReportRow.period_start == period.start,
    )
    query = (
        select(SolarSystem.household_id, SolarSystem.user_id, User.plan_tier)
        .join(User, User.id == SolarSystem.user_id)
        .where(SolarSystem.is_complete.is_(True), ~done)
        .order_by(SolarSystem.household_id)
        .limit(limit)
    )
    if after is not None:
        query = query.where(SolarSystem.household_id > after)
    if household_id is not None:
        query = query.where(SolarSystem.household_id == household_id)
    rows = (await db.execute(query)).all()
    return [HouseholdTarget(user_id=u, household_id=h, tier=Tier.parse(t)) for h, u, t in rows]
