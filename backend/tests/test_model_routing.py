"""
Model routing (doc 20): the policy, the circuit breaker, the executor and where they are wired. No network, fake models.

The first guarantee tested is the one everything else rests on: with AI_ROUTING_TIERS empty nothing changes (no router,
the request's model port is the very same object, no hint is read, a record has no routing keys).
"""
from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableLambda
from langgraph.checkpoint.memory import InMemorySaver
from prometheus_client import REGISTRY
from pydantic import BaseModel, SecretStr

from app.agents_platform.api.admission import Admission
from app.agents_platform.budgets.service import BudgetStatus
from app.agents_platform.budgets.tiers import Tier
from app.agents_platform.contracts import AgentName, AgentResult, AgentStatus
from app.agents_platform.evals.stubs import CLEAN_DRAFT, ScriptedLLM, StubAgent, default_stub_agents
from app.agents_platform.model_routing import (
    answer_hint,
    budget_fraction,
    build_router,
    describe_routing,
    request_facts,
    request_llm,
)
from app.agents_platform.orchestration.runtime import SupervisorRuntime
from app.agents_platform.orchestration.supervisor import build_supervisor
from app.agents_platform.platform import build_platform
from app.agents_platform.preflight.checks import Status, check_routing, run_checks
from app.agents_platform.registry.flags import FlagSnapshot
from app.agents_platform.response import to_response
from app.ai.config import AISettings, LLMRole, ModelTarget
from app.ai.errors import LLMInvocationError, LLMNotConfiguredError
from app.ai.llm.gated import GatedLLM
from app.ai.llm.gateway import LangChainStructuredLLM, StructuredResult, TokenUsage
from app.ai.llm.health import BreakerState, CircuitBreaker
from app.ai.llm.routed import ModelRouter, RoutedLLM
from app.ai.llm.routing import (
    DEFAULT_TIER,
    HINT_METADATA_KEY,
    ModelTier,
    RequestFacts,
    RouteHint,
    RoutingTable,
    blended_price,
    cap_for_plan,
    decide,
    hint_from_config,
    last_line_after_failure,
    order_by_price,
    parse_option,
    parse_plans,
    parse_tiers,
    step_down_for_budget,
    wanted_tier,
    with_route_hint,
)
from app.modules.assistant.domain.answers import AnswerDraft
from app.modules.assistant.graph.state import llm_record

FAST = ModelTarget(provider="groq", model="fast-a")
FAST_B = ModelTarget(provider="openai", model="fast-b")
STANDARD = ModelTarget(provider="openrouter", model="standard-a")
STRONG = ModelTarget(provider="anthropic", model="strong-a")
ROLE_DEFAULT = ModelTarget(provider="google_genai", model="role-default")
FALLBACK = ModelTarget(provider="openai", model="fallback-model")
TIERS = json.dumps({"fast": ["groq:fast-a"], "standard": ["openrouter:standard-a"], "strong": ["anthropic:strong-a"]})
PLUS = RequestFacts(plan="plus")
FREE = RequestFacts(plan="free")


def table(**tiers: tuple[ModelTarget, ...]) -> RoutingTable:
    return RoutingTable(tiers={ModelTier(k): v for k, v in tiers.items()})


FULL = table(fast=(FAST,), standard=(STANDARD,), strong=(STRONG,))


def settings(**kw) -> AISettings:
    return AISettings(_env_file=None, **kw)


# ======================================================================================= the "no change" guarantee


def test_with_no_tiers_there_is_no_router_and_the_request_model_is_the_same_object():
    assert build_router(settings()) is None
    platform = build_platform(settings())
    assert platform.router is None
    base = ScriptedLLM()
    admission = Admission(tier=Tier.PLUS, flags=FlagSnapshot())
    assert request_llm(base, admission, platform.router) is base


def test_with_no_tiers_decide_returns_none_for_every_role_and_hint():
    for role in LLMRole:
        for hint in (None, RouteHint(agents=3, planning=True, regeneration=True)):
            assert decide(role, hint, PLUS, RoutingTable()) is None


def test_an_unrouted_call_record_has_exactly_the_keys_it_always_had():
    result = StructuredResult(output=CLEAN_DRAFT, model="m", usage=TokenUsage(1, 2, 3), latency_ms=4)
    assert set(llm_record(LLMRole.ANSWER, result)) == {
        "role", "model", "latency_ms", "input_tokens", "output_tokens", "total_tokens"
    }
    routed = llm_record(LLMRole.ANSWER, replace(result, tier="strong", route_reason="planning"))
    assert routed["tier"] == "strong" and routed["route_reason"] == "planning"


def test_the_hint_does_not_mutate_the_graph_config():
    config: dict[str, Any] = {"metadata": {"request_id": "r"}, "configurable": {"thread_id": "t"}}
    hinted = with_route_hint(config, RouteHint(agents=2))
    assert config == {"metadata": {"request_id": "r"}, "configurable": {"thread_id": "t"}}
    assert hinted["metadata"]["request_id"] == "r" and hinted["configurable"] == {"thread_id": "t"}
    assert hint_from_config(hinted) == RouteHint(agents=2)


def test_the_kill_switch_or_a_spent_budget_wins_over_routing():
    router = build_router(settings(AI_ROUTING_TIERS=TIERS))
    off = Admission(tier=Tier.PLUS, flags=FlagSnapshot(), degraded_reason="budget_exhausted")
    port = request_llm(FakeTargeted(), off, router)
    assert isinstance(port, GatedLLM) and not port.is_available(LLMRole.ANSWER)


# ======================================================================================================== parsing


def test_parse_tiers_reads_lists_and_single_strings_and_splits_on_the_first_colon():
    parsed = parse_tiers('{"fast": "groq:llama", "strong": ["openrouter:vendor/model:free", "Anthropic:claude-x"]}')
    assert parsed[ModelTier.FAST] == (ModelTarget(provider="groq", model="llama"),)
    assert parsed[ModelTier.STRONG] == (
        ModelTarget(provider="openrouter", model="vendor/model:free"),
        ModelTarget(provider="anthropic", model="claude-x"),
    )
    assert parse_tiers("  ") == {}


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ("{not json", "not valid JSON"),
        ('["fast"]', "JSON object"),
        ('{"turbo": ["groq:m"]}', "unknown tier"),
        ('{"fast": []}', "non-empty list"),
        ('{"fast": ["groq-only"]}', "provider:model"),
        ('{"fast": [":m"]}', "both a provider and a model"),
        ('{"fast": ["groq:m", "GROQ:m"]}', "listed twice"),
        ('{"fast": [7]}', "provider:model"),
    ],
)
def test_parse_tiers_refuses_what_it_cannot_route(raw, message):
    with pytest.raises(ValueError, match=message):
        parse_tiers(raw)


def test_parse_option_needs_a_string():
    with pytest.raises(ValueError):
        parse_option(None, "fast")


def test_plans_and_providers_are_closed_sets_checked_at_startup():
    assert parse_plans("plus, FREE", ["free", "plus"]) == frozenset({"plus", "free"})
    assert parse_plans("", ["free", "plus"]) == frozenset()
    with pytest.raises(ValueError, match="unknown plan"):
        parse_plans("gold", ["free", "plus"])
    with pytest.raises(ValueError, match="unknown provider 'skynet'"):
        build_router(settings(AI_ROUTING_TIERS='{"fast": ["skynet:m"]}'))
    with pytest.raises(ValueError, match="unknown plan"):
        build_router(settings(AI_ROUTING_TIERS=TIERS, AI_ROUTING_STRONG_PLANS="gold"))
    with pytest.raises(ValueError, match="not valid JSON"):
        build_platform(settings(AI_ROUTING_TIERS="{"))


def test_a_configured_router_is_on_the_platform_with_the_settings_values():
    router = build_platform(settings(AI_ROUTING_TIERS=TIERS, AI_ROUTING_LOW_BUDGET_FRACTION=0.2)).router
    assert router is not None and router.table.options(ModelTier.STRONG) == (STRONG,)
    assert router.table.low_budget_fraction == 0.2 and router.table.strong_plans == frozenset({"plus"})


# ========================================================================================================== rules


def test_rule_1_judge_is_never_routed_and_classifications_are_fast():
    assert wanted_tier(LLMRole.JUDGE, RouteHint()) is None
    assert decide(LLMRole.JUDGE, None, PLUS, FULL) is None
    assert wanted_tier(LLMRole.ROUTER, None) == (ModelTier.FAST, "classification")
    assert wanted_tier(LLMRole.GUARD, RouteHint(agents=3, planning=True)) == (ModelTier.FAST, "classification")


@pytest.mark.parametrize(
    ("hint", "tier", "reason"),
    [
        (None, ModelTier.STANDARD, "default"),
        (RouteHint(agents=1), ModelTier.STANDARD, "simple"),
        (RouteHint(agents=0), ModelTier.STANDARD, "simple"),
        (RouteHint(agents=2), ModelTier.STRONG, "multi_agent"),
        (RouteHint(agents=1, planning=True), ModelTier.STRONG, "planning"),
        (RouteHint(agents=1, regeneration=True), ModelTier.STRONG, "regeneration"),
        (RouteHint(agents=3, planning=True, regeneration=True), ModelTier.STRONG, "regeneration"),
        (RouteHint(agents=2, planning=True), ModelTier.STRONG, "planning"),
    ],
)
def test_rule_2_answer_complexity(hint, tier, reason):
    assert wanted_tier(LLMRole.ANSWER, hint) == (tier, reason)


def test_rule_3_only_strong_plans_get_strong():
    assert cap_for_plan(ModelTier.STRONG, "free", frozenset({"plus"})) == (ModelTier.STANDARD, True)
    assert cap_for_plan(ModelTier.STRONG, " PLUS ", frozenset({"plus"})) == (ModelTier.STRONG, False)
    assert cap_for_plan(ModelTier.STANDARD, "free", frozenset({"plus"})) == (ModelTier.STANDARD, False)
    decision = decide(LLMRole.ANSWER, RouteHint(agents=2), FREE, FULL)
    assert decision is not None and decision.tier == "standard" and decision.reason == "multi_agent+plan_cap"
    assert decide(LLMRole.ANSWER, RouteHint(agents=2), PLUS, FULL).tier == "strong"


def test_rule_4_a_nearly_spent_budget_steps_down_to_fast():
    assert step_down_for_budget(ModelTier.STRONG, 0.05, 0.1) == (ModelTier.FAST, True)
    assert step_down_for_budget(ModelTier.STANDARD, 0.1, 0.1) == (ModelTier.STANDARD, False)  # at the line: not below
    assert step_down_for_budget(ModelTier.STANDARD, None, 0.1) == (ModelTier.STANDARD, False)  # unknown: never guess
    assert step_down_for_budget(ModelTier.FAST, 0.0, 0.1) == (ModelTier.FAST, False)
    decision = decide(LLMRole.ANSWER, RouteHint(agents=2), RequestFacts(plan="free", budget_fraction=0.02), FULL)
    assert decision.tier == "fast" and decision.reason == "multi_agent+plan_cap+low_budget"
    assert decide(LLMRole.ROUTER, None, RequestFacts(budget_fraction=0.0), FULL).reason == "classification"


def test_rule_5_an_unconfigured_tier_means_the_role_model_not_another_tier():
    only_strong = table(strong=(STRONG,))
    simple = decide(LLMRole.ANSWER, RouteHint(agents=1), PLUS, only_strong)
    assert simple.tier == DEFAULT_TIER and simple.candidates == () and simple.reason == "simple+unconfigured"
    assert decide(LLMRole.ANSWER, RouteHint(agents=2), PLUS, only_strong).candidates == (STRONG,)
    assert decide(LLMRole.ROUTER, None, PLUS, only_strong).tier == DEFAULT_TIER


def test_rule_6_cost_orders_only_when_every_option_is_priced():
    options = (FAST, FAST_B)
    cheap_b = {"fast-a": (1.0, 4.0), "fast-b": (0.1, 0.4)}
    assert order_by_price(options, cheap_b) == (FAST_B, FAST)
    assert order_by_price(options, {"fast-b": (0.1, 0.4)}) == options  # fast-a unpriced: never guessed
    assert order_by_price(options, {}) == options
    assert order_by_price(options, {"fast-a": (1.0, 1.0), "fast-b": (1.0, 1.0)}) == options  # a tie keeps config order
    # Output tokens weigh in: cheaper input but much dearer output loses.
    assert order_by_price(options, {"fast-a": (0.2, 0.2), "fast-b": (0.1, 10.0)}) == (FAST, FAST_B)
    decision = decide(LLMRole.ROUTER, None, PLUS, table(fast=options), cheap_b)
    assert decision.candidates == (FAST_B, FAST)
    assert blended_price((1.0, 4.0)) == pytest.approx((1.0 * 1200 + 4.0 * 300) / 1_000_000)


def test_only_answers_get_a_last_line_after_a_routed_failure():
    assert last_line_after_failure(LLMRole.ANSWER)
    assert not last_line_after_failure(LLMRole.ROUTER) and not last_line_after_failure(LLMRole.GUARD)


def test_a_malformed_hint_is_no_hint():
    assert hint_from_config(None) is None
    assert hint_from_config({"metadata": {HINT_METADATA_KEY: "strong please"}}) is None
    odd = hint_from_config({"metadata": {HINT_METADATA_KEY: {"agents": True, "planning": "yes", "regeneration": 1}}})
    assert odd == RouteHint(agents=1, planning=False, regeneration=False)


# ======================================================================================================== breaker


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def breaker(clock: Clock, transitions: list | None = None) -> CircuitBreaker:
    hook = (lambda k, s: transitions.append((k, s))) if transitions is not None else None
    return CircuitBreaker(failure_threshold=3, cooldown_seconds=30, clock=clock, on_transition=hook)


def test_consecutive_failures_open_the_breaker_and_a_success_resets_the_count():
    clock, seen = Clock(), []
    b = breaker(clock, seen)
    b.record_failure("m")
    b.record_failure("m")
    b.record_success("m")
    b.record_failure("m")
    b.record_failure("m")
    assert b.state("m") is BreakerState.CLOSED and b.allow("m")
    b.record_failure("m")
    assert b.state("m") is BreakerState.OPEN and not b.allow("m")
    assert seen == [("m", BreakerState.OPEN)]
    assert b.allow("other"), "breakers are per model"


def test_after_the_cooldown_exactly_one_probe_goes_through():
    clock, seen = Clock(), []
    b = breaker(clock, seen)
    for _ in range(3):
        b.record_failure("m")
    clock.now += 29.9
    assert not b.allow("m")
    clock.now += 0.1
    assert b.allow("m") and b.state("m") is BreakerState.HALF_OPEN
    assert not b.allow("m"), "a second call while the probe is out is refused"
    b.record_success("m")
    assert b.state("m") is BreakerState.CLOSED and b.allow("m")
    assert seen == [("m", BreakerState.OPEN), ("m", BreakerState.HALF_OPEN), ("m", BreakerState.CLOSED)]


def test_a_failed_probe_reopens_for_a_full_cooldown():
    clock = Clock()
    b = breaker(clock)
    for _ in range(3):
        b.record_failure("m")
    clock.now += 30
    assert b.allow("m")
    b.record_failure("m")
    assert b.state("m") is BreakerState.OPEN
    clock.now += 29
    assert not b.allow("m")
    clock.now += 1
    assert b.allow("m")


def test_a_probe_that_never_reports_back_is_replaced_after_a_cooldown():
    clock = Clock()
    b = breaker(clock)
    for _ in range(3):
        b.record_failure("m")
    clock.now += 30
    assert b.allow("m")  # the probe, then the request is cancelled: nothing is recorded
    clock.now += 29
    assert not b.allow("m")
    clock.now += 1
    assert b.allow("m"), "a lost probe must not hold the breaker half-open forever"


def test_a_late_failure_while_open_does_not_extend_the_cooldown():
    clock = Clock()
    b = breaker(clock)
    for _ in range(3):
        b.record_failure("m")
    clock.now += 20
    b.record_failure("m")
    clock.now += 10
    assert b.allow("m")


def test_breaker_validates_its_settings_and_snapshots_state():
    with pytest.raises(ValueError):
        CircuitBreaker(failure_threshold=0, cooldown_seconds=1)
    with pytest.raises(ValueError):
        CircuitBreaker(failure_threshold=1, cooldown_seconds=0)
    clock = Clock()
    b = breaker(clock)
    b.record_failure("m")
    assert b.snapshot() == {"m": {"state": "closed", "failures": 1}}


# ======================================================================================================= executor


class FakeTargeted:
    """A TargetedLLM. `fail` lists `provider:model` keys (or "role" for the role chain) that raise."""

    def __init__(self, *, fail: set[str] | None = None, fallback: ModelTarget | None = None, error: Exception | None = None):
        self.fail = fail or set()
        self.fallback = fallback
        self.error = error or LLMInvocationError("down")
        self.calls: list[str] = []

    def is_available(self, role: LLMRole) -> bool:
        return True

    def role_target(self, role: LLMRole) -> ModelTarget:
        return ROLE_DEFAULT

    def fallback_target(self) -> ModelTarget | None:
        return self.fallback

    def _result(self, model: str) -> StructuredResult:
        return StructuredResult(output=CLEAN_DRAFT, model=model, usage=TokenUsage(10, 5, 15), latency_ms=1)

    async def ainvoke(self, role, schema, messages, *, config=None):
        self.calls.append("role")
        if "role" in self.fail:
            raise self.error
        return self._result(ROLE_DEFAULT.model)

    async def ainvoke_target(self, target, role, schema, messages, *, config=None):
        key = f"{target.provider}:{target.model}"
        self.calls.append(key)
        if key in self.fail:
            raise self.error
        return self._result(target.model)


def router(t: RoutingTable = FULL, clock: Clock | None = None, prices=None) -> ModelRouter:
    return ModelRouter(t, breaker=breaker(clock or Clock()), prices=prices)


def hinted(**kw) -> dict:
    return with_route_hint({}, RouteHint(**kw))


async def ask(llm, role=LLMRole.ANSWER, config=None):
    return await llm.ainvoke(role, AnswerDraft, [HumanMessage("q")], config=config)


def decisions(role: str, tier: str, reason: str) -> float:
    return REGISTRY.get_sample_value(
        "volta_llm_route_decisions_total", {"role": role, "tier": tier, "reason": reason}
    ) or 0.0


async def test_the_chosen_candidate_serves_the_call_and_the_result_says_so():
    inner = FakeTargeted()
    before = decisions("answer", "strong", "planning")
    result = await ask(RoutedLLM(inner, router(), PLUS), config=hinted(planning=True))
    assert inner.calls == ["anthropic:strong-a"]
    assert (result.model, result.tier, result.route_reason) == ("strong-a", "strong", "planning")
    assert decisions("answer", "strong", "planning") == before + 1


async def test_the_judge_and_an_unconfigured_tier_go_through_the_role_chain():
    inner = FakeTargeted()
    judged = await ask(RoutedLLM(inner, router(), PLUS), role=LLMRole.JUDGE)
    assert inner.calls == ["role"] and judged.tier is None, "the judge is never routed nor labelled"
    inner = FakeTargeted()
    result = await ask(RoutedLLM(inner, router(table(strong=(STRONG,))), PLUS), config=hinted(agents=1))
    assert inner.calls == ["role"] and (result.tier, result.route_reason) == ("default", "simple+unconfigured")


async def test_a_routed_answer_failure_falls_back_to_the_role_chain_and_counts_against_the_breaker():
    clock = Clock()
    r = router(clock=clock)
    inner = FakeTargeted(fail={"anthropic:strong-a"})
    result = await ask(RoutedLLM(inner, r, PLUS), config=hinted(agents=2))
    assert inner.calls == ["anthropic:strong-a", "role"]
    assert (result.tier, result.route_reason) == ("default", "multi_agent+routed_failed")
    assert r.breaker.snapshot()["anthropic:strong-a"]["failures"] == 1


async def test_an_open_breaker_skips_the_model_without_calling_it():
    clock = Clock()
    r = router(clock=clock)
    for _ in range(3):
        await ask(RoutedLLM(FakeTargeted(fail={"anthropic:strong-a"}), r, PLUS), config=hinted(agents=2))
    assert r.breaker.state("anthropic:strong-a") is BreakerState.OPEN
    inner = FakeTargeted()
    result = await ask(RoutedLLM(inner, r, PLUS), config=hinted(agents=2))
    assert inner.calls == ["role"], "an open model costs nothing"
    assert (result.tier, result.route_reason) == ("default", "multi_agent+breaker_open")
    clock.now += 30
    probe = FakeTargeted()
    result = await ask(RoutedLLM(probe, r, PLUS), config=hinted(agents=2))
    assert probe.calls == ["anthropic:strong-a"] and result.tier == "strong"
    assert r.breaker.state("anthropic:strong-a") is BreakerState.CLOSED


async def test_the_next_equivalent_option_is_used_when_the_first_is_open():
    r = router(table(fast=(FAST, FAST_B)))
    for _ in range(3):
        r.breaker.record_failure("groq:fast-a")
    inner = FakeTargeted()
    result = await ask(RoutedLLM(inner, r, PLUS), role=LLMRole.ROUTER)
    assert inner.calls == ["openai:fast-b"] and result.tier == "fast" and result.model == "fast-b"


async def test_a_routed_classification_failure_is_not_retried():
    inner = FakeTargeted(fail={"groq:fast-a"})
    with pytest.raises(LLMInvocationError):
        await ask(RoutedLLM(inner, router(), PLUS), role=LLMRole.GUARD)
    assert inner.calls == ["groq:fast-a"]


async def test_when_the_failed_model_is_the_role_model_only_the_fallback_is_tried():
    t = table(standard=(ROLE_DEFAULT,))
    inner = FakeTargeted(fail={"google_genai:role-default"}, fallback=FALLBACK)
    result = await ask(RoutedLLM(inner, router(t), PLUS), config=hinted(agents=1))
    assert inner.calls == ["google_genai:role-default", "openai:fallback-model"], "never the failed model twice"
    assert result.model == "fallback-model" and result.route_reason == "simple+routed_failed"

    no_fallback = FakeTargeted(fail={"google_genai:role-default"}, error=LLMNotConfiguredError("no key"))
    with pytest.raises(LLMNotConfiguredError):
        await ask(RoutedLLM(no_fallback, router(t), PLUS), config=hinted(agents=1))
    assert no_fallback.calls == ["google_genai:role-default"]


async def test_an_unexpected_error_type_is_raised_as_one_the_callers_handle():
    t = table(standard=(ROLE_DEFAULT,))
    inner = FakeTargeted(fail={"google_genai:role-default"}, error=RuntimeError("boom"))
    with pytest.raises(LLMInvocationError, match="RuntimeError"):
        await ask(RoutedLLM(inner, router(t), PLUS), config=hinted(agents=1))


async def test_a_breaker_transition_is_counted():
    r = ModelRouter.from_settings(
        settings(AI_ROUTING_TIERS=TIERS, AI_ROUTING_BREAKER_FAILURES=1), plans=["free", "plus"], clock=Clock()
    )
    before = REGISTRY.get_sample_value("volta_llm_breaker_transitions_total", {"model": "groq:fast-a", "state": "open"}) or 0
    with pytest.raises(LLMInvocationError):
        await ask(RoutedLLM(FakeTargeted(fail={"groq:fast-a"}), r, PLUS), role=LLMRole.ROUTER)
    after = REGISTRY.get_sample_value("volta_llm_breaker_transitions_total", {"model": "groq:fast-a", "state": "open"})
    assert after == before + 1


def test_a_model_port_that_cannot_target_is_returned_unchanged():
    base = ScriptedLLM()
    assert router().for_request(base, PLUS) is base
    assert isinstance(router().for_request(FakeTargeted(), PLUS), RoutedLLM)


def test_describe_shows_tiers_in_call_order_and_breakers():
    r = router(table(fast=(FAST, FAST_B)), prices={"fast-a": (1.0, 1.0), "fast-b": (0.1, 0.1)})
    r.breaker.record_failure("openai:fast-b")
    shown = describe_routing(r)
    assert shown["tiers"] == {"fast": ["openai:fast-b", "groq:fast-a"]}
    assert shown["breakers"] == {"openai:fast-b": {"state": "closed", "failures": 1}}
    assert describe_routing(None)["enabled"] is False


# ================================================================================================ platform facts


def status(**kw) -> BudgetStatus:
    return BudgetStatus(**{"tier": Tier.FREE, "limit": 1000, "used": 0, "seconds_until_reset": 1, **kw})


def test_budget_fraction_is_the_smaller_share_and_never_guessed():
    assert budget_fraction(None) is None
    assert budget_fraction(status(known=False)) is None
    assert budget_fraction(status(limit=0)) is None
    assert budget_fraction(status(used=900)) == pytest.approx(0.1)
    assert budget_fraction(status(used=100, monthly_limit=10_000, monthly_used=9_500)) == pytest.approx(0.05)
    assert budget_fraction(status(used=1200)) == 0.0


def test_request_facts_come_from_the_admission():
    admission = Admission(tier=Tier.PLUS, flags=FlagSnapshot(), budget=status(tier=Tier.PLUS, used=950))
    assert request_facts(admission) == RequestFacts(plan="plus", budget_fraction=pytest.approx(0.05))
    routed = request_llm(FakeTargeted(), admission, router())
    assert isinstance(routed, RoutedLLM) and routed.facts.plan == "plus"


def result_of(agent: AgentName) -> AgentResult:
    return AgentResult(agent=agent, status=AgentStatus.OK)


def test_answer_hint_counts_agents_and_spots_planning_and_regeneration():
    assert answer_hint([result_of(AgentName.ENERGY_INSIGHT)], 0) == RouteHint(agents=1)
    assert answer_hint([result_of(AgentName.ENERGY_INSIGHT), result_of(AgentName.KNOWLEDGE)], 0) == RouteHint(agents=2)
    for planner in (AgentName.FORECAST, AgentName.OPTIMIZER, AgentName.BILL_TARIFF):
        assert answer_hint([result_of(planner)], 0).planning
    assert answer_hint([result_of(AgentName.ENERGY_INSIGHT)], 1).regeneration


# ============================================================================================ through the graph


class SpyTargeted(FakeTargeted):
    """Answers from a ScriptedLLM (so the graph's gate sees real drafts) and records each routed call."""

    def __init__(self, scripted: ScriptedLLM) -> None:
        super().__init__()
        self.scripted = scripted

    async def ainvoke(self, role, schema, messages, *, config=None):
        self.calls.append("role")
        return await self.scripted.ainvoke(role, schema, messages, config=config)

    async def ainvoke_target(self, target, role, schema, messages, *, config=None):
        self.calls.append(f"{target.provider}:{target.model}")
        return replace(await self.scripted.ainvoke(role, schema, messages, config=config), model=target.model)


async def run_graph(question: str, inner, facts: RequestFacts, agents=None) -> dict:
    llm = RoutedLLM(inner, router(), facts)
    runtime = SupervisorRuntime(
        agents=agents or default_stub_agents(), llm=llm, settings=settings(AI_GROUNDING_MODE="enforce")
    )
    graph = build_supervisor(InMemorySaver())
    return await graph.ainvoke({"question": question, "request_id": "r"}, context=runtime, config={"configurable": {"thread_id": "t"}})


async def test_the_answer_node_hints_a_two_agent_answer_to_the_strong_tier_and_the_response_shows_it():
    spy = SpyTargeted(ScriptedLLM())
    state = await run_graph("What does fault code E04 mean and how is my battery?", spy, PLUS)
    assert spy.calls == ["anthropic:strong-a"]
    response = to_response(
        household_id="h", question="q", conversation_id="c", state=state, request_id="r", latency_ms=1,
        stale_threshold_seconds=600,
    )
    assert (response.meta.model, response.meta.model_tier, response.meta.route_reason) == ("strong-a", "strong", "multi_agent")


async def test_a_one_agent_answer_is_standard_and_its_regeneration_is_strong():
    ungrounded = AnswerDraft(observation="The battery is at 87.3% charge.", explanation="x", recommendation="y", estimated_impact="z")
    agents = default_stub_agents()
    agents[AgentName.ENERGY_INSIGHT] = StubAgent(AgentName.ENERGY_INSIGHT, facts={"battery": {"soc_percent": 62}})
    spy = SpyTargeted(ScriptedLLM([ungrounded, CLEAN_DRAFT]))
    state = await run_graph("Why is the battery discharging?", spy, PLUS, agents=agents)
    assert spy.calls == ["openrouter:standard-a", "anthropic:strong-a"]
    assert [c.get("tier") for c in state["llm_calls"]] == ["standard", "strong"]


async def test_an_unrouted_graph_response_has_no_tier():
    state = await run_graph_plain("Why is the battery discharging?")
    response = to_response(
        household_id="h", question="q", conversation_id="c", state=state, request_id="r", latency_ms=1,
        stale_threshold_seconds=600,
    )
    assert response.meta.llm_used and response.meta.model_tier is None and response.meta.route_reason is None
    assert all("tier" not in c for c in state["llm_calls"])


async def run_graph_plain(question: str) -> dict:
    runtime = SupervisorRuntime(agents=default_stub_agents(), llm=ScriptedLLM(), settings=settings())
    graph = build_supervisor(InMemorySaver())
    return await graph.ainvoke({"question": question, "request_id": "r"}, context=runtime, config={"configurable": {"thread_id": "t"}})


# ============================================================================================ gateway, targeted


class Echo(BaseModel):
    text: str


class _Chat:
    def __init__(self, name: str, error: Exception | None = None) -> None:
        self.name, self.error = name, error

    def with_structured_output(self, schema, include_raw=False, **kwargs):
        async def run(_messages):
            if self.error:
                raise self.error
            return {"raw": AIMessage("", response_metadata={}), "parsed": {"text": self.name}, "parsing_error": None}

        return RunnableLambda(lambda m: None, afunc=run)


class _TargetFactory:
    def __init__(self, chats: dict[str, _Chat], *, enabled: bool = True) -> None:
        self.chats = chats
        self.built: list[str] = []
        self.settings = SimpleNamespace(AI_ENABLED=enabled, fallback_target=lambda: FALLBACK)

    def structured_method(self, target):
        return None

    def build(self, target):
        self.built.append(target.model)
        return self.chats[target.model]

    def target(self, role):
        return ROLE_DEFAULT


async def test_ainvoke_target_calls_exactly_that_model_with_no_fallback_and_caches_it():
    factory = _TargetFactory({"strong-a": _Chat("strong"), "down": _Chat("down", error=TimeoutError())})
    llm = LangChainStructuredLLM(factory)  # type: ignore[arg-type]
    first = await llm.ainvoke_target(STRONG, LLMRole.ANSWER, Echo, [HumanMessage("q")])
    await llm.ainvoke_target(STRONG, LLMRole.ANSWER, Echo, [HumanMessage("q")])
    assert first.output.text == "strong" and first.model == "strong-a" and factory.built == ["strong-a"]
    with pytest.raises(LLMInvocationError, match="TimeoutError"):
        await llm.ainvoke_target(ModelTarget(provider="openai", model="down"), LLMRole.ANSWER, Echo, [HumanMessage("q")])
    assert "fallback-model" not in factory.built, "a targeted call never falls back inside: the router must see the failure"
    assert llm.role_target(LLMRole.ANSWER) == ROLE_DEFAULT and llm.fallback_target() == FALLBACK


async def test_ainvoke_target_respects_ai_enabled():
    llm = LangChainStructuredLLM(_TargetFactory({}, enabled=False))  # type: ignore[arg-type]
    with pytest.raises(LLMNotConfiguredError, match="AI_ENABLED"):
        await llm.ainvoke_target(STRONG, LLMRole.ANSWER, Echo, [HumanMessage("q")])


# ===================================================================================================== preflight


def installed(spec) -> bool:
    return True


def test_preflight_routing_off_passes_and_is_in_the_checklist():
    off = check_routing(settings(), installed=installed)
    assert off.status is Status.PASS and "off" in off.detail
    from app.agents_platform.preflight.checks import Probes
    from app.core.config import Settings

    ids = [c.id for c in run_checks(settings(), Settings(_env_file=None), Probes(), alembic_head=None, tariffs=[], installed=installed)]
    assert "llm.routing" in ids


def test_preflight_routing_fails_on_a_bad_table_a_missing_key_or_package():
    bad = check_routing(settings(AI_ROUTING_TIERS='{"fast": ["skynet:m"]}'), installed=installed)
    assert bad.status is Status.FAIL and "unknown provider" in bad.detail
    keyless = check_routing(settings(AI_ROUTING_TIERS=TIERS, GROQ_API_KEY=None, ANTHROPIC_API_KEY=SecretStr("k"),
                                     OPENROUTER_API_KEY=SecretStr("k")), installed=installed)
    assert keyless.status is Status.FAIL and "GROQ_API_KEY is not set" in keyless.detail and "k" not in keyless.detail.split()
    missing = check_routing(settings(AI_ROUTING_TIERS=TIERS), installed=lambda spec: False)
    assert missing.status is Status.FAIL and "not installed" in missing.detail


def keyed(**kw) -> AISettings:
    base = dict(AI_ROUTING_TIERS=TIERS, GROQ_API_KEY=SecretStr("g"), ANTHROPIC_API_KEY=SecretStr("a"), OPENROUTER_API_KEY=SecretStr("o"))
    return settings(**{**base, **kw})


def test_preflight_routing_passes_with_keys_and_warns_when_the_judge_writes_answers():
    ok = check_routing(keyed(AI_JUDGE_LLM_PROVIDER="openai", AI_JUDGE_LLM_MODEL="judge"), installed=installed)
    assert ok.status is Status.PASS and "strong=anthropic:strong-a" in ok.detail and "breaker 3 failures / 30s" in ok.detail
    judge = check_routing(keyed(AI_JUDGE_LLM_PROVIDER="anthropic", AI_JUDGE_LLM_MODEL="strong-a"), installed=installed)
    assert judge.status is Status.WARN and "judge" in judge.detail


def test_preflight_routing_says_when_cost_ordering_is_off_and_fails_on_bad_prices():
    two = json.dumps({"fast": ["groq:fast-a", "openrouter:fast-b"]})
    partly = check_routing(keyed(AI_ROUTING_TIERS=two, AI_LLM_PRICES_USD_PER_MILLION='{"fast-a": {"input": 1, "output": 1}}'), installed=installed)
    assert partly.status is Status.PASS and "configured order kept in fast" in partly.detail
    broken = check_routing(keyed(AI_LLM_PRICES_USD_PER_MILLION="{"), installed=installed)
    assert broken.status is Status.FAIL


# =================================================================================================== configuration


def test_the_env_example_documents_every_routing_setting_with_its_default():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / ".env.example").read_text(encoding="utf-8")
    defaults = AISettings.model_fields
    for name in (
        "AI_ROUTING_TIERS", "AI_ROUTING_STRONG_PLANS", "AI_ROUTING_LOW_BUDGET_FRACTION", "AI_ROUTING_BREAKER_FAILURES",
        "AI_ROUTING_BREAKER_COOLDOWN_SECONDS",
    ):
        lines = [line for line in text.splitlines() if line.startswith(f"{name}=")]
        assert len(lines) == 1, name
        value = lines[0].split("=", 1)[1]
        default = defaults[name].default
        assert (type(default)(value) if value else default) == default, name


# ================================================================================ smoke harness (real runs later)


class SmokeTargeted(SpyTargeted):
    """A fake TargetedLLM for the smoke runner. `fail_target` makes routed calls to that model fail."""

    def __init__(self, fail_target: str | None = None) -> None:
        super().__init__(ScriptedLLM())
        self.fail_target = fail_target

    async def ainvoke_target(self, target, role, schema, messages, *, config=None):
        if f"{target.provider}:{target.model}" == self.fail_target:
            self.calls.append(f"{target.provider}:{target.model}!")
            raise LLMInvocationError("down")
        return await super().ainvoke_target(target, role, schema, messages, config=config)


SMOKE_Q = json.dumps({"id": "q", "question": "Why is the battery discharging?", "route": "single", "agents": ["energy_insight"]})


async def test_the_smoke_run_routes_when_tiers_are_set_and_reports_the_tier():
    from app.agents_platform.evals.budget import ModelCallBudget
    from app.agents_platform.evals.smoke import parse_questions, run_smoke

    llm = SmokeTargeted()
    budget = ModelCallBudget(5)
    report = await run_smoke(parse_questions([SMOKE_Q]), llm, settings(AI_ROUTING_TIERS=TIERS), budget)
    assert llm.calls == ["openrouter:standard-a"] and budget.used == 1
    assert report.outcomes[0].answer_tier == "standard"

    unrouted = SmokeTargeted()
    report = await run_smoke(parse_questions([SMOKE_Q]), unrouted, settings(), ModelCallBudget(5))
    assert unrouted.calls == ["role"] and report.outcomes[0].answer_tier is None


async def test_the_smoke_cap_charges_a_routed_attempt_and_its_retry_separately():
    from app.agents_platform.evals.budget import ModelCallBudget
    from app.agents_platform.evals.smoke import parse_questions, run_smoke

    llm = SmokeTargeted(fail_target="openrouter:standard-a")
    budget = ModelCallBudget(5)
    await run_smoke(parse_questions([SMOKE_Q]), llm, settings(AI_ROUTING_TIERS=TIERS), budget)
    assert llm.calls == ["openrouter:standard-a!", "role"] and budget.used == 2

    starved = SmokeTargeted(fail_target="openrouter:standard-a")
    one = ModelCallBudget(1)
    await run_smoke(parse_questions([SMOKE_Q]), starved, settings(AI_ROUTING_TIERS=TIERS), one)
    assert starved.calls == ["openrouter:standard-a!"] and one.used == 1, "the retry is refused by the cap, never sent"


def test_the_smoke_dry_run_plan_says_routing_is_on():
    from app.agents_platform.evals.budget import ModelCallBudget
    from app.agents_platform.evals.smoke import parse_questions, render_plan

    plan = render_plan(parse_questions([SMOKE_Q]), settings(AI_ROUTING_TIERS=TIERS), ModelCallBudget(3), key_ok=True)
    assert "model routing ON (plan plus): fast=groq:fast-a; standard=openrouter:standard-a; strong=anthropic:strong-a" in plan
    assert "model routing" not in render_plan(parse_questions([SMOKE_Q]), settings(), ModelCallBudget(3), key_ok=True)


async def test_the_same_model_name_on_another_provider_is_not_the_role_model():
    """Only provider AND model make "the model that failed is the role model"; then the role chain is still tried."""
    t = table(standard=(ModelTarget(provider="openrouter", model="role-default"),))
    inner = FakeTargeted(fail={"openrouter:role-default"})
    result = await ask(RoutedLLM(inner, router(t), PLUS), config=hinted(agents=1))
    assert inner.calls == ["openrouter:role-default", "role"] and result.route_reason == "simple+routed_failed"
