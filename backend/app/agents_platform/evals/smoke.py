"""
Real-model smoke run (tracker 3.10c): about 27 realistic questions through the whole supervisor, with a hard cap on model calls.

    python -m app.agents_platform.evals.smoke --max-calls 40                      # DRY RUN: prints the plan, calls nothing
    python -m app.agents_platform.evals.smoke --max-calls 40 --execute            # spends up to 40 real model calls
    python -m app.agents_platform.evals.smoke --max-calls 40 --execute --report out.json --limit 10

The model, its key and the prompt versions come from the same `.env` the API reads (`AI_LLM_*`, `AI_PROMPT_*`).

What runs. The real supervisor graph (input guard, classification, planning, parallel agents, one answer call, output gate,
grounding) in this process, over the synthetic home of `synthetic_home.py` (three days of telemetry, a battery, appliances).
The Energy Insight, Forecast, Optimizer and Bill & Tariff agents are the real ones reading that data. **Stubbed**, because they
need a database: Knowledge (canned manual passages), Device Action, Memory and Automation Rule (fixed replies). So this run
checks routing for every agent, and the real model's *answers* for the data agents and for Knowledge's canned passages. It does
not exercise the database-backed agents, the HTTP layer, budgets or kill switches; use `parity` against a running API for those.

What it checks per question: the route and the exact set of agents against `smoke_questions.jsonl`, whether the model was used,
the grounding result (`meta.grounding`: numbers in the answer that are not in the facts), the fallback reason, tokens and latency.
It does NOT judge wording: that is the L3 judge (`python -m app.agents_platform.evals.judge`), a separate and costlier run.

Cost control is enforced, not promised:

* `--max-calls` is required and has no default; `--execute` is required to send anything. Without it this is a dry run that
  builds no model client and prints what a run would cost.
* `--execute` refuses to start when no API key is configured for the answer model.
* Every model call goes through `CallCappedLLM`, which refuses a call it cannot afford *before* sending it and counts a call as
  spent when it is sent (a failed request can still be billed). Retries and the fallback model are switched off, so one counted
  call is one request on the wire.
* A question is only started when its expected calls fit in what is left. The cap is checked per call as well, so a question
  that needs one call more than expected (a regeneration, a router call the rules did not predict) is stopped by the wrapper and
  degrades to the deterministic answer, which the report marks.
* Three failed model calls in a row stop the run (a wrong key must not walk through the budget).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from langchain_core.messages import BaseMessage
from langgraph.checkpoint.memory import InMemorySaver

from app.agents_platform.agents.bill_tariff.agent import BillTariffAgent
from app.agents_platform.agents.energy_insight import EnergyInsightAgent
from app.agents_platform.agents.forecast.agent import ForecastAgent
from app.agents_platform.agents.insight_engine import InsightEngine
from app.agents_platform.agents.optimizer.agent import OptimizerAgent
from app.agents_platform.agents.planning_data import AuthorizedData, GatewayPlanningData
from app.agents_platform.contracts import AgentName, Plan
from app.agents_platform.evals.budget import ModelCallBudget
from app.agents_platform.evals.cases import ROUTES
from app.agents_platform.evals.stubs import StubAgent
from app.agents_platform.evals.synthetic_home import (
    HOUSEHOLD,
    IST,
    SyntheticGateway,
    build_history,
    seeded_service,
    synthetic_profile,
)
from app.agents_platform.guardrails.input_guard import Decision, InputGuard
from app.agents_platform.guardrails.policy import AuthorizedTools
from app.agents_platform.model_routing import build_router
from app.agents_platform.orchestration.command_intents import detect_command
from app.agents_platform.orchestration.runtime import SupervisorRuntime
from app.agents_platform.orchestration.supervisor import build_supervisor
from app.agents_platform.registry.prompts import resolve_prompts
from app.ai.config import AISettings, LLMRole, ModelTarget, get_ai_settings
from app.ai.errors import LLMInvocationError
from app.ai.llm.factory import ChatModelFactory
from app.ai.llm.gateway import LangChainStructuredLLM, StructuredLLM, StructuredResult
from app.ai.llm.routed import TargetedLLM
from app.ai.llm.routing import RequestFacts
from app.modules.assistant.domain.intents import classify_by_rules
from app.modules.assistant.evals.cases import EvalDatasetError
from app.modules.assistant.tools.registry import build_energy_tools

DEFAULT_QUESTIONS_PATH = Path(__file__).with_name("smoke_questions.jsonl")
MAX_CONSECUTIVE_ERRORS = 3
STUBBED_AGENTS = (AgentName.KNOWLEDGE, AgentName.DEVICE_ACTION, AgentName.MEMORY, AgentName.AUTOMATION_RULE)

_KEYS = frozenset({"id", "question", "route", "agents", "tags", "follows"})
_REQUIRED = frozenset({"id", "question", "route", "agents"})

# A short manual the stubbed Knowledge agent "retrieves", so a document question has something real to quote.
_MANUAL_PASSAGES = {
    "passages": [
        {
            "document_id": "smoke-manual",
            "title": "Inverter manual (smoke-run sample)",
            "doc_type": "manual",
            "page": 31,
            "score": 0.9,
            "excerpt": "Fault code E04 means over-temperature in the power stage. Let the inverter cool, check the vents, and call your installer if it repeats.",
        },
        {
            "document_id": "smoke-warranty",
            "title": "Warranty terms (smoke-run sample)",
            "doc_type": "warranty",
            "page": 2,
            "score": 0.8,
            "excerpt": "The warranty covers manufacturing defects in the inverter for ten years and in the battery for five years from installation.",
        },
    ]
}


class SmokeSetupError(RuntimeError):
    """The run cannot start safely. The message says what to set."""


# --- the question set --------------------------------------------------------------------------------


@dataclass(frozen=True)
class SmokeQuestion:
    id: str
    question: str
    route: str
    agents: frozenset[str]
    tags: tuple[str, ...] = ()
    follows: str | None = None  # id of the question whose conversation this one continues


def parse_questions(lines: Iterable[str], *, source: str = "questions") -> list[SmokeQuestion]:
    valid_agents = {a.value for a in AgentName}
    questions: list[SmokeQuestion] = []
    for number, raw in enumerate(lines, start=1):
        if not raw.strip():
            continue
        where = f"{source}:{number}"
        try:
            row = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise EvalDatasetError(f"{where}: invalid JSON ({exc.msg})") from exc
        if not isinstance(row, dict) or (row.keys() - _KEYS) or (_REQUIRED - row.keys()):
            raise EvalDatasetError(f"{where}: each line needs {sorted(_REQUIRED)} and may add only {sorted(_KEYS - _REQUIRED)}")
        if not isinstance(row["id"], str) or not row["id"].strip() or not isinstance(row["question"], str) or len(row["question"].strip()) < 2:
            raise EvalDatasetError(f"{where}: id and question must be non-empty strings")
        agents = row["agents"]
        if not isinstance(agents, list) or not set(agents) <= valid_agents or len(set(agents)) != len(agents):
            raise EvalDatasetError(f"{where}: agents must be distinct names from {sorted(valid_agents)}")
        if row["route"] not in ROUTES:
            raise EvalDatasetError(f"{where}: route must be one of {sorted(ROUTES)}")
        if (row["route"] == "refusal") != (not agents) or (row["route"] == "multi") != (len(agents) > 1):
            raise EvalDatasetError(f"{where}: route and agents disagree (a refusal runs no agent, multi means more than one)")
        follows = row.get("follows")
        if follows is not None and follows not in {q.id for q in questions}:
            raise EvalDatasetError(f"{where}: follows must name an earlier question")
        tags = row.get("tags", [])
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            raise EvalDatasetError(f"{where}: tags must be a list of strings")
        questions.append(
            SmokeQuestion(row["id"], row["question"], row["route"], frozenset(agents), tuple(tags), follows)
        )
    ids = [q.id for q in questions]
    if len(set(ids)) != len(ids):
        raise EvalDatasetError(f"{source}: duplicate ids {sorted({i for i in ids if ids.count(i) > 1})}")
    if not questions:
        raise EvalDatasetError(f"{source}: no questions")
    return questions


def load_questions(path: Path = DEFAULT_QUESTIONS_PATH) -> list[SmokeQuestion]:
    return parse_questions(path.read_text(encoding="utf-8").splitlines(), source=path.name)


# --- cost -------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Estimate:
    expected: int  # what the question normally costs
    worst: int  # the most it can cost: every retry the graph allows


def estimate(question: SmokeQuestion, settings: AISettings) -> Estimate:
    """
    Calls a question costs. A command (remember, automation rule), a device command and an input the guard blocks are
    decided by rules and cost nothing here (the command agents are stubs); otherwise the router model is asked when the
    rules are not confident (never for a follow-up), and an answered route costs one answer call, up to
    `AI_ANSWER_MAX_ATTEMPTS` when grounding forces a regeneration.
    """
    if detect_command(question.question) is not None or question.route == "exclusive":
        return Estimate(0, 0)
    if InputGuard(settings).inspect(question.question, request_id="smoke-estimate").decision is Decision.BLOCK:
        return Estimate(0, 0)  # refused by the guard's rules before any model is asked
    # A follow-up is resolved from the conversation's memory by rules, so it never reaches the router.
    router = 0 if question.follows or classify_by_rules(question.question).confident else 1
    answered = question.route in ("single", "multi")
    guard = 1 if settings.AI_GUARD_CLASSIFIER_ENABLED else 0
    return Estimate(
        expected=router + (1 if answered else 0),
        worst=router + guard + (settings.AI_ANSWER_MAX_ATTEMPTS if answered else 0),
    )


class CallCappedLLM:
    """
    Wraps the model so no call can exceed the budget, whatever asks for it.

    A call is checked before it is sent and counted when it is sent. When the budget is spent the call raises
    `LLMInvocationError`, which the graph already handles by falling back to the deterministic answer, so a question
    that outgrows its estimate degrades instead of spending.
    """

    def __init__(self, inner: StructuredLLM, budget: ModelCallBudget) -> None:
        self._inner = inner
        self._budget = budget
        self.consecutive_errors = 0
        self.refused = 0

    @property
    def tripped(self) -> bool:
        return self.consecutive_errors >= MAX_CONSECUTIVE_ERRORS

    def is_available(self, role: LLMRole) -> bool:
        return self._inner.is_available(role)

    async def ainvoke(
        self, role: LLMRole, schema: type, messages: Sequence[BaseMessage], *, config: Any = None
    ) -> StructuredResult:
        return await self._spend(lambda: self._inner.ainvoke(role, schema, messages, config=config))

    async def _spend(self, send: Callable[[], Awaitable[StructuredResult]]) -> StructuredResult:
        """Check the cap, charge one call, send it. Every request to a provider goes through here."""
        if self.tripped or not self._budget.can_afford(1):
            self.refused += 1
            raise LLMInvocationError("model-call budget reached (smoke run cap)")
        self._budget.charge(1)
        try:
            result = await send()
        except Exception:
            self.consecutive_errors += 1
            raise
        self.consecutive_errors = 0
        return result


class CallCappedTargetedLLM(CallCappedLLM):
    """
    The cap for a model that model routing can steer (doc 20): a call to a named model is charged exactly like any other,
    so a routed attempt and its last-line retry are two charged calls and the cap still holds for every request sent.
    """

    def __init__(self, inner: TargetedLLM, budget: ModelCallBudget) -> None:
        super().__init__(inner, budget)
        self._targeted = inner

    def role_target(self, role: LLMRole) -> ModelTarget:
        return self._targeted.role_target(role)

    def fallback_target(self) -> ModelTarget | None:
        return self._targeted.fallback_target()

    async def ainvoke_target(
        self, target: ModelTarget, role: LLMRole, schema: type, messages: Sequence[BaseMessage], *, config: Any = None
    ) -> StructuredResult:
        return await self._spend(lambda: self._targeted.ainvoke_target(target, role, schema, messages, config=config))


# --- report -----------------------------------------------------------------------------------------


@dataclass
class QuestionOutcome:
    id: str
    question: str
    expected_route: str
    expected_agents: list[str]
    route: str = ""
    agents: list[str] = field(default_factory=list)
    intents: list[str] = field(default_factory=list)
    method: str = ""
    matched: bool = False
    calls: int = 0
    tokens: int = 0
    latency_ms: int = 0
    llm_used: bool = False
    fallback_reason: str | None = None
    confidence: str = ""
    guard: str = ""
    grounding_ungrounded: list[str] = field(default_factory=list)
    answer: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    error: str | None = None
    capped: bool = False  # the cap stopped a call this question needed
    answer_tier: str | None = None  # the routing tier that wrote the answer (doc 20); None when routing is off


@dataclass
class SmokeReport:
    max_calls: int
    calls_used: int = 0
    answer_model: str = ""
    router_model: str = ""
    prompt_version: str = ""
    stubbed_agents: list[str] = field(default_factory=lambda: [a.value for a in STUBBED_AGENTS])
    outcomes: list[QuestionOutcome] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)
    stopped_early: str | None = None

    def summary(self) -> dict[str, Any]:
        asked = self.outcomes
        latencies = sorted(o.latency_ms for o in asked)
        return {
            "asked": len(asked),
            "skipped": len(self.skipped),
            "routed_as_expected": sum(o.matched for o in asked),
            "mismatched": [o.id for o in asked if not o.matched],
            "errors": [o.id for o in asked if o.error],
            "model_answers": sum(o.llm_used for o in asked),
            "fell_back_to_facts": [o.id for o in asked if o.fallback_reason and not o.llm_used and o.expected_route in ("single", "multi")],
            "ungrounded_answers": [o.id for o in asked if o.grounding_ungrounded],
            "capped": [o.id for o in asked if o.capped],
            "calls_used": self.calls_used,
            "total_tokens": sum(o.tokens for o in asked),
            "median_latency_ms": latencies[len(latencies) // 2] if latencies else 0,
        }

    @property
    def passed(self) -> bool:
        s = self.summary()
        return bool(self.outcomes) and not self.stopped_early and not s["mismatched"] and not s["errors"] and not s["capped"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "dry_run": False,
            "max_calls": self.max_calls,
            "calls_used": self.calls_used,
            "answer_model": self.answer_model,
            "router_model": self.router_model,
            "prompt_version": self.prompt_version,
            "stubbed_agents": self.stubbed_agents,
            "stopped_early": self.stopped_early,
            "summary": self.summary(),
            "skipped": self.skipped,
            "questions": [asdict(o) for o in self.outcomes],
        }


# --- the run ----------------------------------------------------------------------------------------


async def synthetic_agents(llm: StructuredLLM, settings: AISettings) -> dict[AgentName, Any]:
    """Real data agents over the synthetic home; the database-backed agents are stubs (see the module docstring)."""
    last_tick = datetime(2026, 11, 14, 12, 0, tzinfo=IST)
    now = last_tick + timedelta(minutes=1)
    service = await seeded_service(build_history(last_tick, days=3, interval_minutes=5))
    gateway = SyntheticGateway(service, HOUSEHOLD, profile=synthetic_profile())
    clock = lambda: now.astimezone(timezone.utc)  # noqa: E731

    def tools_for(agent: AgentName, question: str):
        return AuthorizedTools(
            agent,
            build_energy_tools(
                gateway,
                trend_window_minutes=settings.AI_TREND_WINDOW_MINUTES,
                trend_history_limit=settings.AI_TREND_HISTORY_LIMIT,
            ),
        )

    engine = InsightEngine(tools_for=tools_for, llm=llm, settings=settings, now=clock)
    data = GatewayPlanningData(gateway)
    stale = settings.AI_STALE_DATA_SECONDS
    return {
        AgentName.ENERGY_INSIGHT: EnergyInsightAgent(engine, request_id="smoke"),
        AgentName.KNOWLEDGE: StubAgent(AgentName.KNOWLEDGE, facts=_MANUAL_PASSAGES),
        AgentName.DEVICE_ACTION: StubAgent(AgentName.DEVICE_ACTION, fallback_reason="device_action"),
        AgentName.FORECAST: ForecastAgent(AuthorizedData(AgentName.FORECAST, data), now=clock, stale_threshold_seconds=stale),
        AgentName.OPTIMIZER: OptimizerAgent(AuthorizedData(AgentName.OPTIMIZER, data), now=clock, stale_threshold_seconds=stale),
        AgentName.BILL_TARIFF: BillTariffAgent(AuthorizedData(AgentName.BILL_TARIFF, data), now=clock),
        AgentName.MEMORY: StubAgent(AgentName.MEMORY, fallback_reason="memory_saved"),
        AgentName.AUTOMATION_RULE: StubAgent(AgentName.AUTOMATION_RULE, fallback_reason="automation_rule_proposed"),
    }


def _tokens(state: dict[str, Any]) -> int:
    calls = [*state.get("llm_calls", []), *(c for r in state.get("results", []) for c in r.get("llm_calls", []))]
    return sum(c.get("total_tokens", 0) for c in calls)


async def _ask(
    graph, runtime: SupervisorRuntime, guard: InputGuard, settings: AISettings, thread: str, question: str
) -> dict[str, Any]:
    guarded = guard.inspect(question, request_id="smoke")
    async with asyncio.timeout(settings.AI_SUPERVISOR_DEADLINE_SECONDS):
        return await graph.ainvoke(
            {"question": guarded.text, "request_id": "smoke", "guard": guarded.to_state()},
            context=runtime,
            config={"configurable": {"thread_id": thread}},
        )


async def run_smoke(
    questions: Sequence[SmokeQuestion],
    llm: StructuredLLM,
    settings: AISettings,
    budget: ModelCallBudget,
    *,
    agents: dict[AgentName, Any] | None = None,
    routing_plan: str = "plus",
) -> SmokeReport:
    """
    Ask each question once, in order. `llm` is wrapped so the cap holds for every call. Never raises for a question's
    failure: it is recorded and the next question runs, until the budget or the consecutive-error limit stops the run.

    With AI_ROUTING_TIERS set, every call is routed as the service would route it for a `routing_plan` user with a full
    budget (doc 20); the cap sits under the router, so each request actually sent is charged.
    """
    capped = CallCappedTargetedLLM(llm, budget) if isinstance(llm, TargetedLLM) else CallCappedLLM(llm, budget)
    router = build_router(settings)
    model: StructuredLLM = router.for_request(capped, RequestFacts(plan=routing_plan)) if router is not None else capped
    answer_target, router_target = settings.target(LLMRole.ANSWER), settings.target(LLMRole.ROUTER)
    prompts = resolve_prompts(settings)
    report = SmokeReport(
        max_calls=budget.maximum,
        answer_model=f"{answer_target.provider}:{answer_target.model}",
        router_model=f"{router_target.provider}:{router_target.model}",
        prompt_version=prompts.answer_version,
    )
    agents = agents if agents is not None else await synthetic_agents(model, settings)
    graph = build_supervisor(InMemorySaver())
    guard = InputGuard(settings)
    threads: dict[str, str] = {}

    for question in questions:
        if capped.tripped:
            report.stopped_early = f"{MAX_CONSECUTIVE_ERRORS} model calls failed in a row"
            report.skipped.append({"id": question.id, "reason": report.stopped_early})
            continue
        thread = threads.get(question.follows) if question.follows else None
        if question.follows and thread is None:
            report.skipped.append({"id": question.id, "reason": f"the question it follows ({question.follows}) did not run"})
            continue
        need = estimate(question, settings).expected
        if not budget.can_afford(need):
            report.skipped.append({"id": question.id, "reason": f"needs about {need} call(s), {budget.remaining} left"})
            continue
        thread = thread or f"smoke:{question.id}"
        threads[question.id] = thread

        runtime = SupervisorRuntime(agents=agents, llm=model, settings=settings, prompts=prompts)  # type: ignore[arg-type]
        outcome = QuestionOutcome(question.id, question.question, question.route, sorted(question.agents))
        before, refused_before, started = budget.used, capped.refused, time.perf_counter()
        try:
            state = await _ask(graph, runtime, guard, settings, thread, question.question)
        except Exception as exc:  # a failed question is a result, not a crash; only the type is kept (no provider text)
            outcome.error = type(exc).__name__
        else:
            plan = Plan.model_validate(state.get("plan") or {})
            outcome.route = plan.route
            outcome.agents = sorted(r["agent"] for r in state.get("results", []))
            outcome.intents = list(state.get("intents", []))
            outcome.method = state.get("classification_method", "")
            outcome.llm_used = bool(state.get("llm_used"))
            outcome.fallback_reason = None if outcome.llm_used else state.get("fallback_reason")
            outcome.confidence = state.get("confidence", "")
            outcome.guard = (state.get("guard") or {}).get("decision", "")
            outcome.grounding_ungrounded = list((state.get("grounding") or {}).get("ungrounded", []))
            outcome.answer = dict(state.get("answer") or {})
            outcome.warnings = list(state.get("warnings", []))
            outcome.tokens = _tokens(state)
            outcome.answer_tier = next((c.get("tier") for c in reversed(state.get("llm_calls", [])) if c.get("role") == "answer"), None)
            outcome.matched = outcome.route == question.route and set(outcome.agents) == set(question.agents)
        outcome.latency_ms = int((time.perf_counter() - started) * 1000)
        outcome.calls = budget.used - before
        outcome.capped = capped.refused > refused_before
        report.outcomes.append(outcome)

    report.calls_used = budget.used
    if report.stopped_early is None and capped.tripped:
        report.stopped_early = f"{MAX_CONSECUTIVE_ERRORS} model calls failed in a row"
    return report


# --- command line -----------------------------------------------------------------------------------


def eval_settings(base: AISettings) -> AISettings:
    """One counted call must be one request: no client retries and no fallback model."""
    return base.model_copy(update={"AI_LLM_MAX_RETRIES": 0, "AI_FALLBACK_LLM_MODEL": ""})


def build_llm(settings: AISettings) -> StructuredLLM:
    """The real model client. Building it sends nothing; the first request is the first `ainvoke`."""
    return LangChainStructuredLLM(ChatModelFactory(settings))


def key_configured(settings: AISettings, factory: Callable[[AISettings], StructuredLLM] = build_llm) -> bool:
    return factory(settings).is_available(LLMRole.ANSWER)


def render_plan(questions: Sequence[SmokeQuestion], settings: AISettings, budget: ModelCallBudget, *, key_ok: bool) -> str:
    estimates = [estimate(q, settings) for q in questions]
    expected, worst = sum(e.expected for e in estimates), sum(e.worst for e in estimates)
    answer, router = settings.target(LLMRole.ANSWER), settings.target(LLMRole.ROUTER)
    lines = [
        f"{len(questions)} questions; expected {expected} model calls, at most {worst}; cap {budget.maximum}",
        f"answer model {answer.provider}:{answer.model}   router model {router.provider}:{router.model}   "
        f"API key {'configured' if key_ok else 'MISSING'}",
        "stubbed agents (need a database): " + ", ".join(a.value for a in STUBBED_AGENTS),
    ]
    if expected > budget.maximum:
        lines.append(f"the cap is below the expected cost: questions will be skipped once {budget.maximum} calls are spent")
    router_plan = build_router(settings)
    if router_plan is not None:
        tiers = router_plan.describe()["tiers"]
        lines.append(
            "model routing ON (plan plus): " + "; ".join(f"{t}={','.join(m)}" for t, m in tiers.items())  # type: ignore[union-attr]
            + ". A failed routed answer is retried once on the role model: each attempt is charged"
        )
    for q, e in zip(questions, estimates):
        follows = f" (follows {q.follows})" if q.follows else ""
        lines.append(f"  {q.id:<38} {q.route:<9} {','.join(sorted(q.agents)) or '-':<42} ~{e.expected} call(s){follows}")
    return "\n".join(lines)


def render_report(report: SmokeReport) -> str:
    s = report.summary()
    lines = [
        f"model calls used: {report.calls_used} of {report.max_calls}   answer model {report.answer_model}   prompt {report.prompt_version}",
        f"{s['asked']} asked, {s['skipped']} skipped, {s['routed_as_expected']} routed as expected, {s['model_answers']} answered by the model, {s['total_tokens']} tokens",
    ]
    for o in report.outcomes:
        mark = "ok  " if o.matched and not o.error else "FAIL"
        extra = f" error={o.error}" if o.error else (" CAPPED" if o.capped else "")
        lines.append(f"{mark} {o.id:<38} route {o.route or '-':<9} agents {','.join(o.agents) or '-'}  calls {o.calls}{extra}")
        if not o.matched and not o.error:
            lines.append(f"       expected {o.expected_route} {o.expected_agents}")
    for skipped in report.skipped:
        lines.append(f"SKIPPED {skipped['id']}: {skipped['reason']}")
    for name in ("fell_back_to_facts", "ungrounded_answers", "capped"):
        if s[name]:
            lines.append(f"{name.replace('_', ' ')}: {', '.join(s[name])}")
    if report.stopped_early:
        lines.append(f"STOPPED EARLY: {report.stopped_early}")
    return "\n".join(lines)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.agents_platform.evals.smoke", description=__doc__.split("\n\n")[0])
    parser.add_argument("--max-calls", type=int, required=True, help="hard cap on real model calls for the whole run (no default)")
    parser.add_argument("--execute", action="store_true", help="really call the model; without it nothing is sent")
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS_PATH)
    parser.add_argument("--limit", type=int, help="use only the first N questions")
    parser.add_argument("--report", type=Path, help="write the JSON report here (default with --execute: smoke_report.json)")
    return parser


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main(
    argv: Sequence[str] | None = None,
    *,
    settings: AISettings | None = None,
    llm_factory: Callable[[AISettings], StructuredLLM] = build_llm,
    runner: Callable[..., Awaitable[SmokeReport]] = run_smoke,
) -> int:
    args = _parser().parse_args(argv)  # a missing --max-calls exits with status 2 here, before anything else happens
    if args.max_calls < 1:
        print("error: --max-calls must be at least 1", file=sys.stderr)
        return 2
    try:
        questions = load_questions(args.questions)
    except (EvalDatasetError, OSError) as exc:
        print(f"dataset error: {exc}", file=sys.stderr)
        return 2
    questions = questions[: args.limit] if args.limit else questions
    settings = eval_settings(settings or get_ai_settings())
    budget = ModelCallBudget(args.max_calls)

    key_ok = key_configured(settings, llm_factory)
    print(render_plan(questions, settings, budget, key_ok=key_ok))
    if not args.execute:
        print("\nDRY RUN: nothing was sent. Add --execute to spend up to the cap.")
        if args.report:
            _write(args.report, {"dry_run": True, "max_calls": budget.maximum, "questions": [q.id for q in questions]})
        return 0
    if not key_ok:
        target = settings.target(LLMRole.ANSWER)
        print(
            f"error: no API key is configured for the answer model ({target.provider}:{target.model}); set it in .env first",
            file=sys.stderr,
        )
        return 2

    llm = llm_factory(settings)  # built only after every refusal above
    report = asyncio.run(runner(questions, llm, settings, budget))
    print("\n" + render_report(report))
    _write(args.report or Path("smoke_report.json"), report.to_dict())
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
