"""
Admission: the checks that decide, before any work starts, whether a request runs and how.

    cool-down   a user whose inputs keep being refused as injection attempts waits           → 429 + Retry-After
    kill switch `ai.llm.enabled` off                                                       → runs without the model
    budget      daily (per user) or monthly (per tenant) tokens used up: `degrade` (runs without the model) or
                `reject` (429 until the next UTC day / month)

The dependency only *checks* the budget. The hold on an admitted request's tokens is taken by the service the moment it
takes over (`hold_budget`, atomic with a second check), because the service is what guarantees the hold is settled or
released. A dependency cannot: the rate limiter and a client that disconnects can end a request after admission and
before the handler, and that would leak a hold until it expires.

Runs as a FastAPI dependency, so all four endpoints (and both the plain and the streamed form) share one
implementation and a refusal is a plain HTTP error before the first byte is streamed.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, replace

from app.agents_platform.api.schemas import BudgetOut, MonthlyBudgetOut
from app.agents_platform.budgets.service import MONTHLY, BudgetStatus, Reservation
from app.agents_platform.budgets.tiers import Tier, tiers_enabled, user_tier
from app.agents_platform.platform import Platform
from app.agents_platform.registry.flags import LLM_FLAG, FlagSnapshot
from app.core.exceptions import AppError
from app.core.metrics import BUDGET_EVENTS, KILL_SWITCH_HITS
from app.models.user import User

logger = logging.getLogger("volta.agents.admission")

DEGRADED_BUDGET = "budget_exhausted"  # the daily budget
DEGRADED_BUDGET_MONTHLY = "budget_exhausted_monthly"
DEGRADED_LLM_OFF = "llm_disabled"


class RetryLaterError(AppError):
    status_code = 429

    def __init__(self, message: str, *, code: str, retry_after: int) -> None:
        super().__init__(message, code=code, details={"retry_after_seconds": retry_after})
        self.headers = {"Retry-After": str(retry_after)}


@dataclass(frozen=True)
class Admission:
    tier: Tier
    flags: FlagSnapshot
    budget: BudgetStatus | None = None
    degraded_reason: str | None = None

    @property
    def llm_allowed(self) -> bool:
        return self.degraded_reason is None

    @property
    def reservation(self) -> Reservation | None:
        """The budget hold this request carries, if any. Settle or release it exactly once (both are idempotent)."""
        return self.budget.reservation if self.budget is not None else None


async def admit(user: User, platform: Platform) -> Admission:
    settings = platform.settings
    wait = await platform.abuse.remaining(user.id)
    if wait:
        raise RetryLaterError(
            "Too many of your messages were refused. Please wait before asking again.",
            code="assistant_cooldown",
            retry_after=wait,
        )

    tier = user_tier(user.plan_tier, settings)  # the same tier for everyone while plan tiers are off
    flags = await platform.flags.snapshot()
    degraded: str | None = None
    if not flags.llm_enabled:
        KILL_SWITCH_HITS.labels(flag=LLM_FLAG).inc()
        degraded = DEGRADED_LLM_OFF

    status: BudgetStatus | None = None
    if settings.AI_BUDGET_ENABLED:
        status = await platform.budget.status(user.id, tier)
        if not status.known:
            BUDGET_EVENTS.labels(tier=tier.value, outcome="store_error").inc()
        elif status.exhausted:
            monthly = status.exhausted_by == MONTHLY
            suffix = "_monthly" if monthly else ""
            if settings.AI_BUDGET_EXHAUSTED_ACTION == "reject":
                BUDGET_EVENTS.labels(tier=tier.value, outcome=f"rejected{suffix}").inc()
                raise RetryLaterError(
                    "You have used this month's AI allowance. It resets on the 1st."
                    if monthly
                    else "You have used today's AI allowance. It resets at midnight UTC.",
                    code="token_budget_exceeded_monthly" if monthly else "token_budget_exceeded",
                    retry_after=status.monthly_seconds_until_reset if monthly else status.seconds_until_reset,
                )
            BUDGET_EVENTS.labels(tier=tier.value, outcome=f"degraded{suffix}").inc()
            degraded = degraded or (DEGRADED_BUDGET_MONTHLY if monthly else DEGRADED_BUDGET)
        else:
            BUDGET_EVENTS.labels(tier=tier.value, outcome="ok").inc()
    return Admission(tier=tier, flags=flags, budget=status, degraded_reason=degraded)


def degraded_warning(reason: str) -> str:
    if reason == DEGRADED_BUDGET:
        return "You have used today's AI allowance, so this is a verified summary written without the AI model."
    if reason == DEGRADED_BUDGET_MONTHLY:
        return "You have used this month's AI allowance, so this is a verified summary written without the AI model."
    return "The AI model is temporarily switched off, so this is a verified summary."


async def hold_budget(platform: Platform, admission: Admission, user_id: uuid.UUID) -> Admission:
    """
    Take the request's token hold, atomically with a second budget check, and return the admission to run with.

    Nothing is held when budgets are off or the model is off for this request (it will spend no tokens). If the budget was
    spent by a concurrent request since admission checked it, the request is degraded to the deterministic answer, exactly
    as if admission had seen it spent; it is not rejected, because the response is already committed to running.
    """
    if admission.budget is None or not admission.llm_allowed:
        return admission
    status = await platform.budget.admit(user_id, admission.tier, reserve=True)
    if not status.known:
        return admission  # fail-open, nothing held (the outage was already counted at admission)
    if status.exhausted:
        monthly = status.exhausted_by == MONTHLY
        BUDGET_EVENTS.labels(tier=admission.tier.value, outcome=f"degraded{'_monthly' if monthly else ''}").inc()
        return replace(admission, budget=status, degraded_reason=DEGRADED_BUDGET_MONTHLY if monthly else DEGRADED_BUDGET)
    return replace(admission, budget=status)


async def settle_and_report(
    platform: Platform, admission: Admission, user_id: uuid.UUID, used_tokens: int
) -> BudgetOut | None:
    """
    Replace the request's hold with the tokens it really used and describe the budget for the response, or None when
    budgets are off. `remaining` is what is left after this request, from the headroom admission saw.
    """
    status = admission.budget
    if status is None:
        return None
    await platform.budget.settle(user_id, admission.tier, status.reservation, used_tokens)
    return BudgetOut(
        tier=admission.tier.value if tiers_enabled(platform.settings) else None,  # no tier named while tiers are off
        daily_limit=status.limit,
        remaining=max(0, status.remaining - used_tokens),
        resets_in_seconds=status.seconds_until_reset,
        degraded=admission.degraded_reason is not None,
        degraded_reason=admission.degraded_reason,
        monthly=MonthlyBudgetOut(
            limit=status.monthly_limit,
            remaining=max(0, status.monthly_remaining - used_tokens),
            resets_in_seconds=status.monthly_seconds_until_reset,
        )
        if status.monthly_limit
        else None,
    )
