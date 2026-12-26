"""
Recommendations over HTTP (tracker 4.4).

  GET  /v2/assistant/recommendations                list (`?status=`, `?include_expired=`, `?limit=`); default: the open
                                                    list (new and seen, not expired, not snoozed)
  GET  /v2/assistant/recommendations/history        acted and dismissed items of the last `?days=` days, expired or not,
                                                    with how many were acted on in that window
  GET  /v2/assistant/recommendations/{id}
  POST /v2/assistant/recommendations/{id}/seen      mark seen (idempotent)
  POST /v2/assistant/recommendations/{id}/snooze    "Remind me later": seen, hidden for `?hours=` (1-72, default 4);
                                                    409 if the user already acted on or dismissed it
  POST /v2/assistant/recommendations/{id}/dismiss   dismiss (idempotent; 409 if the user already acted on it)
  POST /v2/assistant/recommendations/{id}/acted     "I did this" (idempotent; 409 if the user dismissed it)

`acted` is also set, without this call, when the user confirms a device action or approves an automation rule that
matches the advice (see `ambient/recommender/acting.py`). It is never set by a model.

The home is the caller's primary home, or `?household_id=` for another home they own (same resolution as the memory and
automation APIs). An id that is unknown, another user's or another home's is a 404, never a 403. A malformed id or
filter is a 400. Optimizer-backed items are hidden from a user whose plan does not include the optimizer agent.

Do not add `from __future__ import annotations` in this file: FastAPI resolves the annotations of dependencies.
"""
import uuid
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.ambient.common import utcnow
from app.agents_platform.ambient.recommender.models import Status
from app.agents_platform.ambient.recommender.schemas import (
    RecommendationHistoryOut,
    RecommendationListOut,
    RecommendationOut,
)
from app.agents_platform.ambient.recommender.service import RecommendationService
from app.agents_platform.budgets.tiers import user_tier
from app.agents_platform.contracts import AgentName
from app.agents_platform.registry.entitlements import EntitlementRules
from app.ai.config import ai_settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.modules.energy.access import require_my_completed_system
from app.modules.onboarding.models import SolarSystem

router = APIRouter(prefix="/v2/assistant/recommendations", tags=["assistant-recommendations"])


def get_recommendation_service(db: AsyncSession = Depends(get_db)) -> RecommendationService:
    return RecommendationService(db)


def optimizer_allowed(user: User) -> bool:
    """The plan-tier rule for the optimizer agent, applied to what the user may read."""
    rules = EntitlementRules.from_settings(ai_settings)
    return rules.for_tier(user_tier(user.plan_tier, ai_settings)).allows(AgentName.OPTIMIZER)


@router.get("", response_model=RecommendationListOut, summary="Recommendations for a home")
async def list_recommendations(
    status: Literal["new", "seen", "dismissed", "acted"] | None = Query(default=None, description="Default: new and seen"),
    include_expired: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=50),
    user: User = Depends(get_current_user),
    system: SolarSystem = Depends(require_my_completed_system),
    service: RecommendationService = Depends(get_recommendation_service),
) -> RecommendationListOut:
    rows = await service.list(
        user.id,
        system.household_id,
        status=Status(status) if status else None,
        include_expired=include_expired,
        limit=limit,
        allow_optimizer=optimizer_allowed(user),
    )
    now = utcnow()
    return RecommendationListOut(
        household_id=system.household_id, items=[RecommendationOut.from_row(r, now) for r in rows], count=len(rows)
    )


@router.get("/history", response_model=RecommendationHistoryOut, summary="What you acted on or dismissed recently")
async def recommendation_history(
    days: int = Query(default=30, ge=1, le=90),
    limit: int = Query(default=50, ge=1, le=100),
    user: User = Depends(get_current_user),
    system: SolarSystem = Depends(require_my_completed_system),
    service: RecommendationService = Depends(get_recommendation_service),
) -> RecommendationHistoryOut:
    history = await service.history(user.id, system.household_id, days=days, limit=limit, allow_optimizer=optimizer_allowed(user))
    now = utcnow()
    return RecommendationHistoryOut(
        household_id=system.household_id,
        days=history.days,
        items=[RecommendationOut.from_row(r, now) for r in history.items],
        count=len(history.items),
        acted_count=history.acted_count,
    )


@router.get("/{recommendation_id}", response_model=RecommendationOut)
async def get_recommendation(
    recommendation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    system: SolarSystem = Depends(require_my_completed_system),
    service: RecommendationService = Depends(get_recommendation_service),
) -> RecommendationOut:
    row = await service.get(user.id, system.household_id, recommendation_id, allow_optimizer=optimizer_allowed(user))
    return RecommendationOut.from_row(row, utcnow())


@router.post("/{recommendation_id}/seen", response_model=RecommendationOut, summary="Mark a recommendation as seen")
async def mark_seen(
    recommendation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    system: SolarSystem = Depends(require_my_completed_system),
    service: RecommendationService = Depends(get_recommendation_service),
) -> RecommendationOut:
    row = await service.mark_seen(user.id, system.household_id, recommendation_id, allow_optimizer=optimizer_allowed(user))
    return RecommendationOut.from_row(row, utcnow())


@router.post("/{recommendation_id}/snooze", response_model=RecommendationOut, summary="Remind me later")
async def snooze(
    recommendation_id: uuid.UUID,
    hours: int = Query(default=4, ge=1, le=72),
    user: User = Depends(get_current_user),
    system: SolarSystem = Depends(require_my_completed_system),
    service: RecommendationService = Depends(get_recommendation_service),
) -> RecommendationOut:
    row = await service.snooze(
        user.id, system.household_id, recommendation_id, duration=timedelta(hours=hours), allow_optimizer=optimizer_allowed(user)
    )
    return RecommendationOut.from_row(row, utcnow())


@router.post("/{recommendation_id}/dismiss", response_model=RecommendationOut, summary="Dismiss a recommendation")
async def dismiss(
    recommendation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    system: SolarSystem = Depends(require_my_completed_system),
    service: RecommendationService = Depends(get_recommendation_service),
) -> RecommendationOut:
    row = await service.dismiss(user.id, system.household_id, recommendation_id, allow_optimizer=optimizer_allowed(user))
    return RecommendationOut.from_row(row, utcnow())


@router.post("/{recommendation_id}/acted", response_model=RecommendationOut, summary="Say you followed a recommendation")
async def mark_acted(
    recommendation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    system: SolarSystem = Depends(require_my_completed_system),
    service: RecommendationService = Depends(get_recommendation_service),
) -> RecommendationOut:
    row = await service.mark_acted(user.id, system.household_id, recommendation_id, allow_optimizer=optimizer_allowed(user))
    return RecommendationOut.from_row(row, utcnow())
