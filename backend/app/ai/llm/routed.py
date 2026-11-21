"""
The executor for model routing: a per-request `StructuredLLM` that asks the policy (`routing.decide`) which model to use,
skips models whose circuit breaker is open, and keeps the existing role chain (primary + AI_FALLBACK_LLM) as the last line.

    ModelRouter   process singleton (lives on `Platform`): the validated table, the prices, the breaker
    RoutedLLM     one per request: the router plus that request's plan and remaining budget

One call, routed:

    decision None (routing off, or the JUDGE role)        → inner.ainvoke(role)            exactly as before
    first candidate whose breaker allows a call            → inner.ainvoke_target(candidate) (no fallback inside)
        it fails                                           → breaker counts it; then the last line:
                                                              the role chain, or AI_FALLBACK alone when the failed
                                                              candidate IS the role's model (never call it twice)
    no candidate allowed (all open) / tier unconfigured    → inner.ainvoke(role), tier `default`

A failed routed ROUTER or GUARD call is not retried (`routing.last_line_after_failure`): its caller already answers
without the model (rules, "classifier unavailable").

So a routed call sends at most two requests before the role chain's own fallback (doc 20, MR1), and once a model's
breaker is open it costs nothing until its probe.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from typing import Any, NoReturn, Protocol, runtime_checkable

from langchain_core.messages import BaseMessage
from langchain_core.runnables import RunnableConfig

from app.ai.config import AISettings, LLMRole, ModelTarget
from app.ai.errors import LLMInvocationError, LLMNotConfiguredError
from app.ai.llm.gateway import StructuredLLM, StructuredResult, T
from app.ai.llm.health import BreakerState, CircuitBreaker
from app.ai.llm.providers import PROVIDERS
from app.ai.llm.routing import (
    DEFAULT_TIER,
    ModelTier,
    RequestFacts,
    RouteDecision,
    RouteHint,
    RouteReason,
    RoutingTable,
    build_table,
    decide,
    hint_from_config,
    join_reason,
    last_line_after_failure,
    order_by_price,
    target_key,
)
from app.core.metrics import LLM_BREAKER_TRANSITIONS, LLM_ROUTE_DECISIONS

logger = logging.getLogger("volta.ai.routing")


@runtime_checkable
class TargetedLLM(Protocol):
    """A StructuredLLM that can also call one named model with no fallback (`LangChainStructuredLLM` is one)."""

    def is_available(self, role: LLMRole) -> bool: ...

    async def ainvoke(
        self, role: LLMRole, schema: type[T], messages: Sequence[BaseMessage], *, config: RunnableConfig | None = None
    ) -> StructuredResult[T]: ...

    def role_target(self, role: LLMRole) -> ModelTarget: ...

    def fallback_target(self) -> ModelTarget | None: ...

    async def ainvoke_target(
        self,
        target: ModelTarget,
        role: LLMRole,
        schema: type[T],
        messages: Sequence[BaseMessage],
        *,
        config: RunnableConfig | None = None,
    ) -> StructuredResult[T]: ...


def _same(a: ModelTarget | None, b: ModelTarget | None) -> bool:
    if a is None or b is None:
        return False
    return (a.provider.strip().lower(), a.model.strip()) == (b.provider.strip().lower(), b.model.strip())


def _count_transition(key: str, state: BreakerState) -> None:
    LLM_BREAKER_TRANSITIONS.labels(model=key, state=state.value).inc()
    log = logger.warning if state is BreakerState.OPEN else logger.info
    log("model breaker %s model=%s", state.value, key)


class ModelRouter:
    def __init__(
        self,
        table: RoutingTable,
        *,
        breaker: CircuitBreaker,
        prices: Mapping[str, tuple[float, float]] | None = None,
    ) -> None:
        self.table = table
        self.breaker = breaker
        self.prices: Mapping[str, tuple[float, float]] = dict(prices or {})
        self._warned_untargeted = False

    @classmethod
    def from_settings(
        cls,
        settings: AISettings,
        *,
        plans: Sequence[str],
        prices: Mapping[str, tuple[float, float]] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> ModelRouter | None:
        """The router for this deployment, or None when routing is off. Raises ValueError on bad configuration."""
        table = build_table(settings, plans=plans, providers=tuple(PROVIDERS))
        if not table.enabled:
            return None
        breaker = CircuitBreaker(
            failure_threshold=settings.AI_ROUTING_BREAKER_FAILURES,
            cooldown_seconds=settings.AI_ROUTING_BREAKER_COOLDOWN_SECONDS,
            clock=clock,
            on_transition=_count_transition,
        )
        logger.info(
            "model routing on: %s",
            ", ".join(f"{t.value}={[target_key(o) for o in table.options(t)]}" for t in ModelTier if table.options(t)),
        )
        return cls(table, breaker=breaker, prices=prices)

    def decide(self, role: LLMRole, hint: RouteHint | None, facts: RequestFacts) -> RouteDecision | None:
        return decide(role, hint, facts, self.table, self.prices)

    def for_request(self, llm: StructuredLLM, facts: RequestFacts) -> StructuredLLM:
        """`llm` routed for one request. A model port that cannot call a named model is returned unchanged."""
        if not isinstance(llm, TargetedLLM):
            if not self._warned_untargeted:
                logger.warning("model routing skipped: %s cannot call a named model", type(llm).__name__)
                self._warned_untargeted = True
            return llm
        return RoutedLLM(llm, self, facts)

    def describe(self) -> dict[str, object]:
        """For the admin platform page: the tiers in preference order, the rules' settings and breaker states."""
        return {
            "enabled": True,
            "tiers": {
                t.value: [target_key(o) for o in self.decide_order(t)] for t in ModelTier if self.table.options(t)
            },
            "strong_plans": sorted(self.table.strong_plans),
            "low_budget_fraction": self.table.low_budget_fraction,
            "breakers": self.breaker.snapshot(),
        }

    def decide_order(self, tier: ModelTier) -> tuple[ModelTarget, ...]:
        """A tier's options in the order a call tries them (cheapest first when every option is priced)."""
        return order_by_price(self.table.options(tier), self.prices)


class RoutedLLM:
    def __init__(self, inner: TargetedLLM, router: ModelRouter, facts: RequestFacts) -> None:
        self._inner = inner
        self._router = router
        self._facts = facts

    @property
    def facts(self) -> RequestFacts:
        return self._facts

    def is_available(self, role: LLMRole) -> bool:
        return self._inner.is_available(role)

    async def ainvoke(
        self,
        role: LLMRole,
        schema: type[T],
        messages: Sequence[BaseMessage],
        *,
        config: RunnableConfig | None = None,
    ) -> StructuredResult[T]:
        decision = self._router.decide(role, hint_from_config(config), self._facts)
        if decision is None:
            return await self._inner.ainvoke(role, schema, messages, config=config)
        breaker = self._router.breaker
        for candidate in decision.candidates:
            key = target_key(candidate)
            if not breaker.allow(key):
                continue
            try:
                result = await self._inner.ainvoke_target(candidate, role, schema, messages, config=config)
            except Exception as exc:  # noqa: BLE001 - any failure counts against this model; the last line decides what the caller sees
                breaker.record_failure(key)
                logger.warning("routed model failed role=%s model=%s error=%s", role.value, key, type(exc).__name__)
                return await self._last_line(role, schema, messages, config, decision, candidate, exc)
            breaker.record_success(key)
            return _served(result, role, decision.tier, decision.reason)
        reason = join_reason(decision.reason, RouteReason.BREAKER_OPEN) if decision.candidates else decision.reason
        result = await self._inner.ainvoke(role, schema, messages, config=config)
        return _served(result, role, DEFAULT_TIER, reason)

    async def _last_line(
        self,
        role: LLMRole,
        schema: type[T],
        messages: Sequence[BaseMessage],
        config: RunnableConfig | None,
        decision: RouteDecision,
        failed: ModelTarget,
        error: Exception,
    ) -> StructuredResult[T]:
        """
        After a routed failure: nothing more for a classification (its caller has a no-model path); for an answer, the
        role chain, unless that chain starts with the model that just failed (then AI_FALLBACK alone, if set).
        """
        if not last_line_after_failure(role):
            _raise(role, error)
        reason = join_reason(decision.reason, RouteReason.ROUTED_FAILED)
        if not _same(failed, self._inner.role_target(role)):
            result = await self._inner.ainvoke(role, schema, messages, config=config)
            return _served(result, role, DEFAULT_TIER, reason)
        fallback = self._inner.fallback_target()
        if fallback is None or _same(fallback, failed):
            _raise(role, error)
        result = await self._inner.ainvoke_target(fallback, role, schema, messages, config=config)
        return _served(result, role, DEFAULT_TIER, reason)


def _raise(role: LLMRole, error: Exception) -> NoReturn:
    """Re-raise as one of the two errors every caller already handles."""
    if isinstance(error, (LLMInvocationError, LLMNotConfiguredError)):
        raise error
    raise LLMInvocationError(f"{role.value} model call failed ({type(error).__name__})") from error


def _served(result: StructuredResult[Any], role: LLMRole, tier: str, reason: str) -> StructuredResult[Any]:
    LLM_ROUTE_DECISIONS.labels(role=role.value, tier=tier, reason=reason).inc()
    return replace(result, tier=tier, route_reason=reason)
