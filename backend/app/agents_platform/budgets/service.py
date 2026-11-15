"""
Token budgets (gate G3): a daily budget per user and a monthly budget per tenant, with reservation.

Flow, one request:

    admission (FastAPI dependency)   `admit()`: check both budgets and, in the same atomic step, HOLD an estimate
        a budget is at its limit  → `degrade` (answer from facts, no model) or `reject` (429); nothing is held
        otherwise                 → normal request, holding `AI_BUDGET_RESERVE_TOKENS`
    service                          after the answer: `settle()` replaces the hold with the tokens really used
                                     on any failure (exception, timeout, closed stream, refused input): `release()`

**Why reserve.** Checking before the work and debiting after it lets a burst of concurrent requests all see the same
free headroom, so the day overshoots by everything that was in flight. With a hold, a request that is admitted has
already been counted, so the next one sees it. The bound that remains is documented and tested:

    a request is admitted only while (settled + held) < limit, so with every request settling at or below its
    reservation R the total can reach at most  limit - 1 + R  (one request's worth over), and each request that
    uses more than R adds only its own excess.

**Tenant.** There is no organisation table: a household belongs to exactly one user, and that user is the account
that is billed. So the tenant is the household's owner (`tenant_id_for`). Today a tenant and a user are the same id and
the monthly counter simply covers a longer window than the daily one; the seam is one function, for the day a
household can be shared between users.

**Fail-open.** An unreadable store admits the request, holds nothing and counts `store_error`.
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.agents_platform.budgets.store import (
    COUNTER_TTL_SECONDS,
    MONTHLY_COUNTER_TTL_SECONDS,
    BudgetStore,
    ReserveOutcome,
    Scope,
)
from app.agents_platform.budgets.tiers import Tier, daily_token_limit, monthly_token_limit
from app.agents_platform.budgets.windows import day_window, month_window
from app.ai.config import AISettings
from app.core.metrics import BUDGET_EVENTS, BUDGET_RESERVATION_DELTA, BUDGET_RESERVATIONS, BUDGET_TOKENS

logger = logging.getLogger("volta.agents.budget")

DAILY = "daily"
MONTHLY = "monthly"

# A hold must outlive the longest request (the whole-request deadline) with room to settle; after that it expires alone.
HOLD_MARGIN_SECONDS = 30.0


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def tenant_id_for(user_id: uuid.UUID | str) -> str:
    """The tenant a request is billed to: the account that owns the household (see the module docstring)."""
    return str(user_id)


@dataclass
class Reservation:
    """The hold one admitted request carries. Closed once settled or released, so closing twice is harmless."""

    hold_id: str
    tokens: int
    scopes: tuple[Scope, ...]
    tier: Tier
    closed: bool = False


@dataclass(frozen=True)
class BudgetStatus:
    tier: Tier
    limit: int  # the daily limit
    used: int  # the day's settled plus held tokens, not counting this request's own hold
    seconds_until_reset: int  # to the next UTC midnight
    known: bool = True  # False when the store could not be read (fail-open)
    monthly_limit: int = 0  # 0: the monthly budget is switched off
    monthly_used: int = 0
    monthly_seconds_until_reset: int = 0
    exhausted_by: str | None = None  # DAILY or MONTHLY: which budget stopped the request
    reservation: Reservation | None = field(default=None, compare=False)

    @property
    def remaining(self) -> int:
        return max(0, self.limit - self.used)

    @property
    def monthly_remaining(self) -> int:
        return max(0, self.monthly_limit - self.monthly_used)

    @property
    def exhausted(self) -> bool:
        return self.known and self.exhausted_by is not None


class TokenBudget:
    def __init__(
        self, store: BudgetStore, settings: AISettings, *, clock: Callable[[], datetime] = utc_now
    ) -> None:
        self._store = store
        self._settings = settings
        self._clock = clock
        # An unknown zone raises here, so a typo stops startup (the platform is built eagerly).
        self._zone = ZoneInfo((settings.AI_TENANT_BUDGET_TIMEZONE or settings.AI_AMBIENT_TIMEZONE).strip())
        self._hold_ttl = settings.AI_SUPERVISOR_DEADLINE_SECONDS + HOLD_MARGIN_SECONDS

    # --- scopes --------------------------------------------------------------------------------

    def _scopes(self, user_id: uuid.UUID | str, tier: Tier, now: datetime) -> tuple[Scope, ...]:
        day, _ = day_window(now)
        scopes = [Scope(f"{user_id}:{day}", daily_token_limit(tier, self._settings), COUNTER_TTL_SECONDS)]
        monthly = monthly_token_limit(tier, self._settings)
        if monthly > 0:
            month, _ = month_window(now, self._zone)
            scopes.append(Scope(f"tenant:{tenant_id_for(user_id)}:{month}", monthly, MONTHLY_COUNTER_TTL_SECONDS))
        return tuple(scopes)

    def _status(self, tier: Tier, now: datetime, outcome: ReserveOutcome, reservation: Reservation | None) -> BudgetStatus:
        _, day_left = day_window(now)
        _, month_left = month_window(now, self._zone)
        monthly = len(outcome.used) > 1
        exhausted_by = None
        if outcome.exhausted is not None:
            exhausted_by = DAILY if outcome.exhausted == 0 else MONTHLY
        return BudgetStatus(
            tier=tier,
            limit=daily_token_limit(tier, self._settings),
            used=outcome.used[0] if outcome.used else 0,
            seconds_until_reset=day_left,
            known=outcome.known,
            monthly_limit=monthly_token_limit(tier, self._settings) if monthly else 0,
            monthly_used=outcome.used[1] if monthly else 0,
            monthly_seconds_until_reset=month_left if monthly else 0,
            exhausted_by=exhausted_by,
            reservation=reservation,
        )

    # --- one request ---------------------------------------------------------------------------

    async def admit(self, user_id: uuid.UUID | str, tier: Tier, *, reserve: bool = True) -> BudgetStatus:
        """Check both budgets and, unless one is spent, hold `AI_BUDGET_RESERVE_TOKENS` for this request."""
        now = self._clock()
        scopes = self._scopes(user_id, tier, now)
        tokens = self._settings.AI_BUDGET_RESERVE_TOKENS if reserve else 0
        hold_id = uuid.uuid4().hex
        outcome = await self._store.reserve(scopes, hold_id, tokens, self._hold_ttl)
        reservation = None
        if outcome.held:
            reservation = Reservation(hold_id=hold_id, tokens=tokens, scopes=scopes, tier=tier)
            BUDGET_RESERVATIONS.labels(tier=tier.value, outcome="reserved").inc()
        return self._status(tier, now, outcome, reservation)

    async def status(self, user_id: uuid.UUID | str, tier: Tier) -> BudgetStatus:
        """Where a user stands, without holding anything."""
        return await self.admit(user_id, tier, reserve=False)

    async def settle(
        self, user_id: uuid.UUID | str, tier: Tier, reservation: Reservation | None, actual_tokens: int
    ) -> None:
        """Replace the request's hold with what it really used. Without a hold (fail-open, or off) it is a plain debit."""
        if reservation is None:
            await self.debit(user_id, tier, actual_tokens)
            return
        if reservation.closed:
            return
        reservation.closed = True
        actual = max(0, actual_tokens)
        recorded = await self._store.settle(reservation.scopes, reservation.hold_id, reservation.tokens, actual)
        if not recorded:
            BUDGET_EVENTS.labels(tier=tier.value, outcome="store_error").inc()
            return  # the hold expires by itself
        BUDGET_RESERVATIONS.labels(tier=tier.value, outcome="settled").inc()
        if actual:
            BUDGET_TOKENS.labels(tier=tier.value).inc(actual)
        direction, delta = ("under", actual - reservation.tokens) if actual > reservation.tokens else ("over", reservation.tokens - actual)
        if delta:
            BUDGET_RESERVATION_DELTA.labels(tier=tier.value, direction=direction).inc(delta)

    async def release(self, reservation: Reservation | None) -> None:
        """
        Give the hold back and charge nothing, for a request that did not finish. Safe to call at any point and any
        number of times. Tokens a failed request already spent at the provider are not counted: the hold was an
        estimate, and an unfinished request has no usage to report.
        """
        if reservation is None or reservation.closed:
            return
        reservation.closed = True
        if await self._store.settle(reservation.scopes, reservation.hold_id, reservation.tokens, 0):
            BUDGET_RESERVATIONS.labels(tier=reservation.tier.value, outcome="released").inc()

    async def debit(self, user_id: uuid.UUID | str, tier: Tier, tokens: int) -> None:
        """Charge tokens to every budget with no hold: a request that was never admitted through `admit`."""
        if tokens <= 0:
            return
        recorded = True
        for scope in self._scopes(user_id, tier, self._clock()):
            recorded = await self._store.add(scope.key, tokens, scope.ttl_seconds) and recorded
        if recorded:
            BUDGET_TOKENS.labels(tier=tier.value).inc(tokens)
        else:
            BUDGET_EVENTS.labels(tier=tier.value, outcome="store_error").inc()
