"""
Model routing policy: which model tier serves one LLM call, decided from facts known before the call.

Pure functions only (no I/O, no clock, no LangChain), so every rule is unit-tested and the offline replay
(`app.agents_platform.evals.routing_replay`) can run the whole trajectory dataset through it with zero model calls.
The executor that acts on a decision (circuit breaker, last-line fallback, metrics) is `app.ai.llm.routed`.

    tiers      fast · standard · strong, each one or more equivalent `provider:model` options (AI_ROUTING_TIERS)
    off        AI_ROUTING_TIERS empty: `decide` returns None and every call uses the role's model exactly as before

The rules, applied in this order (doc 20 §2):

    1. role     JUDGE is never routed (it has its own explicit, stronger model). ROUTER and GUARD are short
                classifications: fast.
    2. answer   no hint (an agent's own call, ambient polish)          standard  `default`
                one agent, first attempt                             standard  `simple`
                two or more agents                                   strong    `multi_agent`
                a planning agent (forecast, optimizer, bill/tariff)  strong    `planning`
                a regeneration after a failed grounding check        strong    `regeneration`
    3. plan     a plan not in AI_ROUTING_STRONG_PLANS never gets strong: capped to standard  `+plan_cap`
    4. budget   the user's remaining budget below AI_ROUTING_LOW_BUDGET_FRACTION steps down to fast  `+low_budget`
                (before the budget is spent: spent still means no model at all, as admission decides)
    5. resolve  a tier with no configured option means "the role's own model" (tier `default`, `+unconfigured`), so
                configuring only `strong` never moves simple questions onto it.
    6. cost     within one tier, when EVERY option has a price, options are ordered cheapest first; otherwise the
                configured order is kept. A price is never assumed for a model that has none.
"""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from app.ai.config import AISettings, LLMRole, ModelTarget


class ModelTier(StrEnum):
    FAST = "fast"
    STANDARD = "standard"
    STRONG = "strong"


# Tier label for a call served by the role's own model (routing off for this tier, or every routed option unhealthy).
DEFAULT_TIER = "default"

# Config metadata key the answer node uses to pass per-call facts down to the router (`with_route_hint`).
HINT_METADATA_KEY = "volta_route_hint"

# Token mix of a typical answer call, used only to weigh input against output price when ordering equivalent options.
# The input figure is the measured size of the v6 answer prompt (AI_BUDGET_RESERVE_TOKENS comment, about 1,160); the
# output figure is a typical answer, well below the 800-token ceiling. A weighting, not a price.
TYPICAL_INPUT_TOKENS = 1_200
TYPICAL_OUTPUT_TOKENS = 300


class RouteReason(StrEnum):
    CLASSIFICATION = "classification"
    DEFAULT = "default"
    SIMPLE = "simple"
    MULTI_AGENT = "multi_agent"
    PLANNING = "planning"
    REGENERATION = "regeneration"
    # Modifiers, appended with "+".
    PLAN_CAP = "plan_cap"
    LOW_BUDGET = "low_budget"
    UNCONFIGURED = "unconfigured"
    BREAKER_OPEN = "breaker_open"
    ROUTED_FAILED = "routed_failed"


@dataclass(frozen=True)
class RouteHint:
    """Per-call complexity, known by the caller before it calls (the answer node knows its agents and attempt)."""

    agents: int = 1
    planning: bool = False
    regeneration: bool = False


@dataclass(frozen=True)
class RequestFacts:
    """Per-request facts, known at admission. `budget_fraction` None = unknown or unlimited (never steps down)."""

    plan: str = "free"
    budget_fraction: float | None = None


@dataclass(frozen=True)
class RoutingTable:
    tiers: Mapping[ModelTier, tuple[ModelTarget, ...]] = field(default_factory=dict)
    strong_plans: frozenset[str] = frozenset({"plus"})
    low_budget_fraction: float = 0.1

    @property
    def enabled(self) -> bool:
        return any(self.tiers.get(tier) for tier in ModelTier)

    def options(self, tier: ModelTier) -> tuple[ModelTarget, ...]:
        return tuple(self.tiers.get(tier, ()))


@dataclass(frozen=True)
class RouteDecision:
    """
    `tier` is a ModelTier value, or DEFAULT_TIER when the role's own model serves the call. `candidates` are the
    tier's options in preference order (empty for DEFAULT_TIER). `reason` is the base rule plus "+modifier"s.
    """

    tier: str
    reason: str
    candidates: tuple[ModelTarget, ...] = ()


# --------------------------------------------------------------------------------------------- parsing


def target_key(target: ModelTarget) -> str:
    """The one spelling of a model used for breaker state, metrics and logs: `provider:model`."""
    return f"{target.provider}:{target.model}"


def parse_option(raw: object, where: str) -> ModelTarget:
    """`provider:model`. Split on the FIRST colon: model ids may contain one (`some/model:free`), provider ids never do."""
    if not isinstance(raw, str) or ":" not in raw:
        raise ValueError(f"AI_ROUTING_TIERS {where}: each option must be a 'provider:model' string, got {raw!r}")
    provider, model = (part.strip() for part in raw.split(":", 1))
    if not provider or not model:
        raise ValueError(f"AI_ROUTING_TIERS {where}: {raw!r} needs both a provider and a model")
    return ModelTarget(provider=provider.lower(), model=model)


def parse_tiers(raw: str) -> dict[ModelTier, tuple[ModelTarget, ...]]:
    """
    The tier table from the setting's JSON, e.g. {"fast": ["groq:llama-3.1-8b-instant"], "strong": ["anthropic:m"]}.

    Raises ValueError saying exactly what is wrong, so a typo stops startup instead of a request. Empty = no routing.
    """
    if not raw.strip():
        return {}
    try:
        data: Any = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"AI_ROUTING_TIERS is not valid JSON: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise ValueError("AI_ROUTING_TIERS must be a JSON object keyed by tier (fast, standard, strong)")
    known = {t.value for t in ModelTier}
    if unknown := set(data) - known:
        raise ValueError(f"AI_ROUTING_TIERS has unknown tier(s) {sorted(unknown)}; use {sorted(known)}")
    table: dict[ModelTier, tuple[ModelTarget, ...]] = {}
    for name, options in data.items():
        if isinstance(options, str):
            options = [options]
        if not isinstance(options, list) or not options:
            raise ValueError(f"AI_ROUTING_TIERS {name}: must be a non-empty list of 'provider:model' strings")
        parsed = tuple(parse_option(option, name) for option in options)
        if len({target_key(t) for t in parsed}) != len(parsed):
            raise ValueError(f"AI_ROUTING_TIERS {name}: an option is listed twice")
        table[ModelTier(name)] = parsed
    return table


def parse_plans(raw: str, known: Sequence[str]) -> frozenset[str]:
    """Comma-separated plan tiers allowed the strong tier. A plan that does not exist stops startup (no silent typo)."""
    plans = frozenset(p.strip().lower() for p in raw.split(",") if p.strip())
    if unknown := plans - set(known):
        raise ValueError(f"AI_ROUTING_STRONG_PLANS has unknown plan(s) {sorted(unknown)}; use {sorted(known)}")
    return plans


def build_table(settings: AISettings, *, plans: Sequence[str], providers: Sequence[str]) -> RoutingTable:
    """The validated table from settings. `plans` and `providers` are the closed sets to check names against."""
    table = RoutingTable(
        tiers=parse_tiers(settings.AI_ROUTING_TIERS),
        strong_plans=parse_plans(settings.AI_ROUTING_STRONG_PLANS, plans),
        low_budget_fraction=settings.AI_ROUTING_LOW_BUDGET_FRACTION,
    )
    validate_providers(table, providers)
    return table


def validate_providers(table: RoutingTable, known_providers: Sequence[str]) -> None:
    """Every option names a provider the factory can build. Checked at startup; keys are checked by preflight."""
    for tier in ModelTier:
        for target in table.options(tier):
            if target.provider not in known_providers:
                raise ValueError(
                    f"AI_ROUTING_TIERS {tier.value}: unknown provider '{target.provider}'; "
                    f"supported: {', '.join(sorted(known_providers))}"
                )


# --------------------------------------------------------------------------------------------- the rules


def wanted_tier(role: LLMRole, hint: RouteHint | None) -> tuple[ModelTier, RouteReason] | None:
    """Rules 1 and 2: the tier the call's own complexity asks for. None = this role is never routed."""
    if role is LLMRole.JUDGE:
        return None
    if role in (LLMRole.ROUTER, LLMRole.GUARD):
        return ModelTier.FAST, RouteReason.CLASSIFICATION
    if hint is None:
        return ModelTier.STANDARD, RouteReason.DEFAULT
    if hint.regeneration:
        return ModelTier.STRONG, RouteReason.REGENERATION
    if hint.planning:
        return ModelTier.STRONG, RouteReason.PLANNING
    if hint.agents >= 2:
        return ModelTier.STRONG, RouteReason.MULTI_AGENT
    return ModelTier.STANDARD, RouteReason.SIMPLE


def cap_for_plan(tier: ModelTier, plan: str, strong_plans: frozenset[str]) -> tuple[ModelTier, bool]:
    """Rule 3: the strong tier is a plan entitlement. Returns the tier and whether it was capped."""
    if tier is ModelTier.STRONG and plan.strip().lower() not in strong_plans:
        return ModelTier.STANDARD, True
    return tier, False


def step_down_for_budget(tier: ModelTier, fraction: float | None, threshold: float) -> tuple[ModelTier, bool]:
    """Rule 4: a nearly spent budget buys the cheap tier instead of running out a few calls later."""
    if fraction is not None and fraction < threshold and tier is not ModelTier.FAST:
        return ModelTier.FAST, True
    return tier, False


def blended_price(price: tuple[float, float]) -> float:
    """USD for a typical call from a (input, output) per-million price. Used only to compare options."""
    input_price, output_price = price
    return (input_price * TYPICAL_INPUT_TOKENS + output_price * TYPICAL_OUTPUT_TOKENS) / 1_000_000


def order_by_price(
    options: tuple[ModelTarget, ...], prices: Mapping[str, tuple[float, float]]
) -> tuple[ModelTarget, ...]:
    """
    Rule 6: cheapest first, but only when every option has a price. One unpriced option keeps the configured order:
    putting it first or last would both be a guess about its price. `sorted` is stable, so equal prices keep config order.
    """
    if len(options) < 2 or not all(option.model in prices for option in options):
        return options
    return tuple(sorted(options, key=lambda option: blended_price(prices[option.model])))


def decide(
    role: LLMRole,
    hint: RouteHint | None,
    facts: RequestFacts,
    table: RoutingTable,
    prices: Mapping[str, tuple[float, float]] | None = None,
) -> RouteDecision | None:
    """
    The routing decision for one call, or None when routing does not apply (table empty, or a role that is never
    routed): the caller then behaves exactly as it did before routing existed.
    """
    if not table.enabled:
        return None
    wanted = wanted_tier(role, hint)
    if wanted is None:
        return None
    tier, base = wanted
    modifiers: list[RouteReason] = []
    tier, capped = cap_for_plan(tier, facts.plan, table.strong_plans)
    if capped:
        modifiers.append(RouteReason.PLAN_CAP)
    tier, stepped = step_down_for_budget(tier, facts.budget_fraction, table.low_budget_fraction)
    if stepped:
        modifiers.append(RouteReason.LOW_BUDGET)
    options = table.options(tier)
    if not options:
        modifiers.append(RouteReason.UNCONFIGURED)
        return RouteDecision(DEFAULT_TIER, join_reason(base, *modifiers))
    return RouteDecision(tier.value, join_reason(base, *modifiers), order_by_price(options, prices or {}))


def last_line_after_failure(role: LLMRole) -> bool:
    """
    Whether a failed routed call is retried on the role's own chain. Only answers are: a classification (router, guard)
    already has a no-model path (rules, "classifier unavailable"), so a second attempt would add latency and a call for
    nothing, while the answer is the product and worth one more try before the deterministic text.
    """
    return role is LLMRole.ANSWER


def join_reason(base: RouteReason | str, *modifiers: RouteReason | str) -> str:
    return "+".join([str(base), *(str(m) for m in modifiers)])


# --------------------------------------------------------------------------------------------- hints


def with_route_hint(config: Mapping[str, Any] | None, hint: RouteHint) -> dict[str, Any]:
    """
    A copy of a RunnableConfig carrying `hint` in its metadata. Metadata is the channel because every StructuredLLM
    already receives `config`, so no protocol or fake changes, and the hint also shows up on the LangSmith trace.
    """
    base = dict(config or {})
    base["metadata"] = {
        **dict(base.get("metadata") or {}),
        HINT_METADATA_KEY: {"agents": hint.agents, "planning": hint.planning, "regeneration": hint.regeneration},
    }
    return base


def hint_from_config(config: Mapping[str, Any] | None) -> RouteHint | None:
    """The hint `with_route_hint` stored, or None (an unhinted call). A malformed value is treated as no hint."""
    raw = ((config or {}).get("metadata") or {}).get(HINT_METADATA_KEY)
    if not isinstance(raw, Mapping):
        return None
    agents = raw.get("agents", 1)
    return RouteHint(
        agents=agents if isinstance(agents, int) and not isinstance(agents, bool) else 1,
        planning=raw.get("planning") is True,
        regeneration=raw.get("regeneration") is True,
    )
