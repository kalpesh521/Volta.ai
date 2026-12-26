"""
Operator endpoints for the agent platform. Suryaa admins only.

  GET    /v2/assistant/admin/platform        what is on: flags (and where each value comes from), prompt versions, models,
                                             guard and budget settings
  GET    /v2/assistant/admin/stats           real counts from the database: users, homes, AI questions today
  PUT    /v2/assistant/admin/flags/{flag}    switch a flag on or off for every API pod (a kill switch), no deploy
  DELETE /v2/assistant/admin/flags/{flag}    remove the override and fall back to the environment baseline
  GET    /v2/assistant/admin/users/{id}/tier   a user's plan tier, limits and usage today and this month
  PUT    /v2/assistant/admin/users/{id}/tier   move a user to another plan tier, effective on their next request

Flag names are a closed set (see `registry/flags.py`); an unknown name is a 400, so a typo cannot silently fail
to switch anything off. Likewise an unknown tier is a 400: the tier column is free text, and a typo must never
silently demote (or promote) a customer. Every change is logged with the admin's id and counted.

While plan tiers are switched off (`PLAN_TIERS_ENABLED`, the default) both tier endpoints answer 404 and are left out of
the API schema, and the platform status shows one budget for everyone instead of a limit per tier.
"""
import logging
import uuid
from datetime import datetime, time, timezone
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.api.deps import get_platform
from app.agents_platform.budgets.tiers import Tier, daily_token_limit, monthly_token_limit, tiers_enabled
from app.agents_platform.history.models import AssistantMessage
from app.agents_platform.model_routing import describe_routing
from app.agents_platform.platform import Platform
from app.agents_platform.registry.flags import FlagSnapshot, parse_disabled
from app.agents_platform.registry.models import describe_models
from app.ai.config import ai_settings
from app.ai.llm.gateway import StructuredLLM
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.exceptions import AppError
from app.core.metrics import ADMIN_TIER_CHANGES
from app.models.user import User
from app.modules.assistant.deps import get_structured_llm
from app.modules.knowledge.access import require_suryaa_admin
from app.modules.onboarding.models import SolarSystem

logger = logging.getLogger("volta.agents.admin")

router = APIRouter(prefix="/v2/assistant/admin", tags=["assistant-v2-admin"])


class FlagChange(BaseModel):
    enabled: bool


class TierChange(BaseModel):
    tier: str


class UserTier(BaseModel):
    user_id: uuid.UUID
    tier: str
    previous_tier: str | None = None
    daily_limit: int
    daily_used: int
    monthly_limit: int
    monthly_used: int


class ModelRow(BaseModel):
    role: str
    provider: str
    model: str
    available: bool


class PromptRow(BaseModel):
    active: str
    registered: list[str]


FlagSource = Literal["environment", "override"]


class PlatformStatus(BaseModel):
    flags: dict[str, bool]
    # "override": a runtime override (PUT /flags/{flag}) currently changes the value from the environment baseline, so
    # DELETE /flags/{flag} would change it back. "environment": the value is the baseline (AI_FLAGS_DISABLED).
    flag_sources: dict[str, FlagSource] = {}
    prompts: dict[str, PromptRow]
    models: list[ModelRow]
    guard: dict[str, object]
    budget: dict[str, object]
    online: dict[str, object]
    stores: dict[str, str]
    # Model routing (doc 20): tiers in the order a call tries them, the rule settings and per-model breaker states.
    routing: dict[str, object] = {}


def _admin(user: User = Depends(get_current_user)) -> User:
    return require_suryaa_admin(user)


def flag_sources(snapshot: FlagSnapshot, baseline_disabled: frozenset[str]) -> dict[str, FlagSource]:
    """Where each flag's current value comes from. An override equal to the baseline changes nothing, so it reads as the baseline."""
    baseline = FlagSnapshot(baseline_disabled)
    return {
        flag: "override" if enabled != baseline.enabled(flag) else "environment"
        for flag, enabled in snapshot.as_dict().items()
    }


@router.get("/platform", response_model=PlatformStatus, summary="Flags, prompt versions, models and guardrail settings")
async def platform_status(
    _: User = Depends(_admin),
    platform: Platform = Depends(get_platform),
    llm: StructuredLLM = Depends(get_structured_llm),
) -> PlatformStatus:
    s = platform.settings
    snapshot = await platform.flags.snapshot()
    return PlatformStatus(
        flags=snapshot.as_dict(),
        flag_sources=flag_sources(snapshot, parse_disabled(s.AI_FLAGS_DISABLED)),
        prompts={name: PromptRow(active=row["active"], registered=list(row["registered"]))  # type: ignore[arg-type]
                 for name, row in platform.prompts.as_dict().items()},
        models=[ModelRow(**m.__dict__) for m in describe_models(s, llm)],
        guard={
            "mode": s.AI_GUARD_MODE,
            "pii_mode": s.AI_PII_MODE,
            "output_policy_mode": s.AI_OUTPUT_POLICY_MODE,
            "classifier_enabled": s.AI_GUARD_CLASSIFIER_ENABLED,
            "block_score": s.AI_GUARD_BLOCK_SCORE,
            "grey_score": s.AI_GUARD_GREY_SCORE,
        },
        budget={
            "enabled": s.AI_BUDGET_ENABLED,
            "exhausted_action": s.AI_BUDGET_EXHAUSTED_ACTION,
            **(
                {
                    "daily_tokens": {"free": s.AI_BUDGET_DAILY_TOKENS_FREE, "plus": s.AI_BUDGET_DAILY_TOKENS_PLUS},
                    "monthly_tokens": {"free": s.AI_TENANT_MONTHLY_TOKENS_FREE, "plus": s.AI_TENANT_MONTHLY_TOKENS_PLUS},
                }
                if tiers_enabled(s)
                else {"daily_tokens": s.AI_BUDGET_DAILY_TOKENS_FREE, "monthly_tokens": s.AI_TENANT_MONTHLY_TOKENS_FREE}
            ),
            "reserve_tokens": s.AI_BUDGET_RESERVE_TOKENS,
        },
        online={
            "judge_sample_rate": s.AI_JUDGE_SAMPLE_RATE,
            "canary": {"prompt_version": platform.prompts.canary.version, "fraction": platform.prompts.canary.fraction},
        },
        stores={"platform": s.AI_PLATFORM_STORE, "pii_vault": s.AI_PII_VAULT_BACKEND},
        routing=describe_routing(platform.router),
    )


class PlatformStats(BaseModel):
    users: int
    homes: int
    homes_set_up: int
    ai_questions_today: int
    ai_users_today: int
    day_start: datetime  # midnight IST of the current day, in UTC; "today" counts from here


_IST = ZoneInfo("Asia/Kolkata")


def ist_day_start(now: datetime) -> datetime:
    """Midnight of the current India day, as an aware UTC datetime."""
    local = now.astimezone(_IST)
    return datetime.combine(local.date(), time.min, tzinfo=_IST).astimezone(timezone.utc)


@router.get("/stats", response_model=PlatformStats, summary="Real platform counts: users, homes, AI questions today")
async def platform_stats(_: User = Depends(_admin), db: AsyncSession = Depends(get_db)) -> PlatformStats:
    """Counted by SQL on the application database. Telemetry readings live in TimescaleDB and are not counted here."""
    since = ist_day_start(datetime.now(timezone.utc))

    async def scalar(stmt) -> int:
        return int((await db.execute(stmt)).scalar_one() or 0)

    return PlatformStats(
        users=await scalar(select(func.count()).select_from(User)),
        homes=await scalar(select(func.count()).select_from(SolarSystem)),
        homes_set_up=await scalar(select(func.count()).select_from(SolarSystem).where(SolarSystem.is_complete.is_(True))),
        ai_questions_today=await scalar(
            select(func.count()).select_from(AssistantMessage).where(AssistantMessage.created_at >= since)
        ),
        ai_users_today=await scalar(
            select(func.count(distinct(AssistantMessage.user_id))).where(AssistantMessage.created_at >= since)
        ),
        day_start=since,
    )


async def _change(flag: str, apply, admin: User, platform: Platform, action: str) -> dict[str, object]:
    try:
        stored = await apply(flag)
    except ValueError as exc:
        raise AppError(str(exc), code="unknown_flag") from exc
    if not stored:
        raise AppError("The flag store is unavailable, so nothing was changed.", code="flag_store_unavailable", status_code=503)
    logger.warning("feature flag %s by admin=%s flag=%s", action, admin.id, flag)
    return {"flags": (await platform.flags.snapshot()).as_dict()}


@router.put("/flags/{flag}", summary="Switch a flag on or off (kill switch)")
async def set_flag(
    flag: str,
    change: Annotated[FlagChange, Body()],
    admin: User = Depends(_admin),
    platform: Platform = Depends(get_platform),
) -> dict[str, object]:
    return await _change(flag, lambda f: platform.flags.set(f, change.enabled), admin, platform,
                         f"set enabled={change.enabled}")


@router.delete("/flags/{flag}", summary="Remove a flag override")
async def clear_flag(
    flag: str, admin: User = Depends(_admin), platform: Platform = Depends(get_platform)
) -> dict[str, object]:
    return await _change(flag, platform.flags.clear, admin, platform, "override cleared")


# --- plan tiers -----------------------------------------------------------------------------------


def _tiers_on(platform: Platform = Depends(get_platform)) -> None:
    """The tier endpoints exist only while plan tiers are switched on; otherwise they look like any unknown path."""
    if not tiers_enabled(platform.settings):
        raise HTTPException(status_code=404, detail="Not Found")


# Left out of the OpenAPI schema while tiers are off (read once at import, like the rest of the router's shape).
_TIER_ROUTES_IN_SCHEMA = tiers_enabled(ai_settings)


async def _user_tier(user: User, platform: Platform, previous: str | None = None) -> UserTier:
    tier = Tier.parse(user.plan_tier)
    status = await platform.budget.status(user.id, tier)
    s = platform.settings
    return UserTier(
        user_id=user.id,
        tier=tier.value,
        previous_tier=previous,
        daily_limit=daily_token_limit(tier, s),
        daily_used=status.used,
        monthly_limit=monthly_token_limit(tier, s),
        monthly_used=status.monthly_used,
    )


async def _target(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise AppError("No such user.", code="user_not_found", status_code=404)
    return user


@router.get(
    "/users/{user_id}/tier",
    response_model=UserTier,
    summary="A user's plan tier, limits and usage",
    dependencies=[Depends(_tiers_on)],
    include_in_schema=_TIER_ROUTES_IN_SCHEMA,
)
async def get_user_tier(
    user_id: uuid.UUID,
    _: User = Depends(_admin),
    platform: Platform = Depends(get_platform),
    db: AsyncSession = Depends(get_db),
) -> UserTier:
    return await _user_tier(await _target(db, user_id), platform)


@router.put(
    "/users/{user_id}/tier",
    response_model=UserTier,
    summary="Move a user to another plan tier",
    dependencies=[Depends(_tiers_on)],
    include_in_schema=_TIER_ROUTES_IN_SCHEMA,
)
async def set_user_tier(
    user_id: uuid.UUID,
    change: Annotated[TierChange, Body()],
    admin: User = Depends(_admin),
    platform: Platform = Depends(get_platform),
    db: AsyncSession = Depends(get_db),
) -> UserTier:
    """
    Takes effect on the user's next request: the tier is read from the user row on every request and nothing caches it.
    Usage counters are keyed by user and window, not by tier, so a move keeps what the user already spent today and this
    month and simply applies the new limits to it.
    """
    try:
        new = Tier(change.tier.strip().lower())
    except ValueError as exc:
        raise AppError(
            f"Unknown tier {change.tier!r}. Use one of: {', '.join(t.value for t in Tier)}.", code="unknown_tier"
        ) from exc
    user = await _target(db, user_id)
    previous = user.plan_tier
    user.plan_tier = new.value
    await db.flush()
    ADMIN_TIER_CHANGES.labels(from_tier=Tier.parse(previous).value, to_tier=new.value).inc()
    logger.warning("plan tier changed by admin=%s user=%s from=%s to=%s", admin.id, user.id, previous, new.value)
    return await _user_tier(user, platform, previous=previous)
