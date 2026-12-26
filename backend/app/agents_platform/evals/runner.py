"""
Deterministic trajectory eval: no network, no database, milliseconds per case.

It runs the real supervisor graph (real classification, planning, dispatch, memory, gate) with stub agents
and a scripted model, and checks each turn against its expectation. On top of what a case states, every turn
is checked against the supervisor's structural invariant: the sequence of graph nodes that its route must
produce. A refactor that skips the output gate, calls the model twice, or runs an exclusive agent beside
another cannot pass.

    python -m app.agents_platform.evals                  # print a summary
    python -m app.agents_platform.evals --report out.json

The exit status is non-zero when any case fails, so CI can gate on it.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

from app.agents_platform.contracts import AgentName, Plan
from app.agents_platform.evals.cases import (
    DEFAULT_TRAJECTORIES_PATH,
    TrajectoryCase,
    TurnExpectation,
    load_trajectories,
)
from app.agents_platform.evals.stubs import ScriptedLLM, default_stub_agents
from app.agents_platform.guardrails.classifier import InjectionVerdict
from app.agents_platform.budgets.tiers import Tier
from app.agents_platform.guardrails.input_guard import InputGuard
from app.agents_platform.orchestration import nodes
from app.agents_platform.orchestration.explain_and_do import offer_text
from app.agents_platform.orchestration.runtime import SupervisorRuntime
from app.agents_platform.orchestration.supervisor import build_supervisor
from app.agents_platform.registry.entitlements import EntitlementRules
from app.agents_platform.registry.flags import FlagSnapshot, agent_flag
from app.ai.config import AISettings, LLMRole
from app.ai.errors import LLMInvocationError
from app.ai.llm.gateway import StructuredLLM
from app.modules.assistant.domain.intents import Intent, IntentClassification

_AGENT_NODES = frozenset(agent.value for agent in AgentName)


@dataclass(frozen=True)
class TurnResult:
    question: str
    passed: bool
    failures: tuple[str, ...]
    path: tuple[str, ...]
    agents: tuple[str, ...]
    method: str
    router_calls: int
    answer_calls: int
    guard_calls: int
    guard: str


@dataclass(frozen=True)
class CaseResult:
    id: str
    passed: bool
    turns: tuple[TurnResult, ...]

    @property
    def failures(self) -> tuple[str, ...]:
        return tuple(f"turn {i}: {f}" for i, t in enumerate(self.turns, start=1) for f in t.failures)


def expected_path(
    route: str, agents: Sequence[str], *, blocked: bool = False, ungated: bool = False
) -> tuple[str, ...]:
    """
    The graph nodes a route must run, in order. Agents run in one parallel step, shown as `a+b`.

    A blocked input is refused by the input guard itself, before classification and planning. `ungated` is a turn whose
    every planned agent was refused by plan tier or switched off: the fixed answer passes straight through synthesis,
    with no model call and no output gate, exactly like an exclusive route.
    """
    head = (nodes.BEGIN_TURN, nodes.INPUT_GUARD, nodes.CLASSIFY, nodes.PLAN)
    if route == "refusal":
        if blocked:
            return (nodes.BEGIN_TURN, nodes.INPUT_GUARD, nodes.REFUSE, nodes.FINALIZE)
        return (*head, nodes.REFUSE, nodes.FINALIZE)
    step = "+".join(sorted(agents))
    tail = (nodes.JOIN, nodes.SYNTHESIZE, nodes.FINALIZE)
    if route == "exclusive" or ungated:
        return (*head, step, *tail)  # an action's draft passes straight through: no model, no output gate
    return (*head, step, nodes.JOIN, nodes.SYNTHESIZE, nodes.OUTPUT_GATE, nodes.FINALIZE)


def _collapse(updates: Sequence[str]) -> tuple[str, ...]:
    """Fold the agent nodes of one fan-out into a single step, whatever order they finished in."""
    path: list[str] = []
    fan_out: list[str] = []
    for name in updates:
        if name in _AGENT_NODES:
            fan_out.append(name)
            continue
        if fan_out:
            path.append("+".join(sorted(fan_out)))
            fan_out = []
        path.append(name)
    if fan_out:
        path.append("+".join(sorted(fan_out)))
    return tuple(path)


async def _run_turn(
    graph, runtime: SupervisorRuntime, llm: ScriptedLLM, thread: str, turn: TurnExpectation, guard: InputGuard
):
    routers_before, answers_before = llm.count(LLMRole.ROUTER), llm.count(LLMRole.ANSWER)
    guards_before = llm.count(LLMRole.GUARD)
    seen: list[str] = []
    final: dict = {}
    # The same fast path the service runs before the graph: normalise, score, mask.
    guarded = guard.inspect(turn.question, request_id="eval")
    async for mode, chunk in graph.astream(
        {"question": guarded.text, "request_id": "eval", "guard": guarded.to_state()},
        context=runtime,
        config={"configurable": {"thread_id": thread}},
        stream_mode=["updates", "values"],
    ):
        if mode == "updates":
            seen.extend(chunk)
        else:
            final = chunk
    return (
        final,
        _collapse(seen),
        llm.count(LLMRole.ROUTER) - routers_before,
        llm.count(LLMRole.ANSWER) - answers_before,
        llm.count(LLMRole.GUARD) - guards_before,
    )


def _entitlements(turn: TurnExpectation, settings: AISettings):
    """
    The plan rules of this deployment for the turn's asker. No `tier` means no plan rules (everything allowed). A turn
    that names a tier exercises the plan rule itself, so it runs as if plan tiers were switched on (PLAN_TIERS_ENABLED).
    """
    if turn.tier is None:
        return None
    tiered = settings.model_copy(update={"PLAN_TIERS_ENABLED": True})
    return EntitlementRules.from_settings(tiered).for_tier(Tier(turn.tier))


def _all_blocked(turn: TurnExpectation, settings: AISettings) -> bool:
    """True when every agent the turn expects is refused by plan tier or switched off."""
    if not turn.agents:
        return False
    entitlements = _entitlements(turn, settings)
    return all(
        agent in turn.disabled or (entitlements is not None and not entitlements.allows(AgentName(agent)))
        for agent in turn.agents
    )


def _check(
    turn: TurnExpectation,
    final: dict,
    path: tuple[str, ...],
    routers: int,
    answers: int,
    guards: int,
    *,
    ungated: bool = False,
) -> list[str]:
    failures: list[str] = []
    ran = {r["agent"] for r in final.get("results", [])}
    if ran != set(turn.agents):
        failures.append(f"agents: expected {sorted(turn.agents)}, ran {sorted(ran)}")
    route = Plan.model_validate(final.get("plan") or {}).route
    if route != turn.route:
        failures.append(f"route: expected {turn.route}, got {route}")
    if turn.intents is not None and tuple(final.get("intents", ())) != turn.intents:
        failures.append(f"intents: expected {list(turn.intents)}, got {final.get('intents')}")
    if turn.method is not None and final.get("classification_method") != turn.method:
        failures.append(f"method: expected {turn.method}, got {final.get('classification_method')}")
    if turn.llm_router_calls is not None and routers != turn.llm_router_calls:
        failures.append(f"router calls: expected {turn.llm_router_calls}, got {routers}")
    if turn.llm_answer_calls is not None and answers != turn.llm_answer_calls:
        failures.append(f"answer calls: expected {turn.llm_answer_calls}, got {answers}")

    decision = (final.get("guard") or {}).get("decision")
    if turn.guard is not None and decision != turn.guard:
        failures.append(f"guard: expected {turn.guard}, got {decision}")
    if turn.offer is not None:
        if final.get("offered_command") != turn.offer:
            failures.append(f"offer: expected {turn.offer!r}, got {final.get('offered_command')!r}")
        elif offer_text(turn.offer) not in (final.get("answer") or {}).get("recommendation", ""):
            failures.append("offer: the command was recognised but the answer does not offer it")
    if turn.llm_guard_calls is not None and guards != turn.llm_guard_calls:
        failures.append(f"guard calls: expected {turn.llm_guard_calls}, got {guards}")

    structural = expected_path(turn.route, sorted(turn.agents), blocked=decision == "block", ungated=ungated)
    if path != structural:
        failures.append(f"path: expected {' > '.join(structural)}, got {' > '.join(path)}")
    return failures


def _verdict(outcome: str | None) -> InjectionVerdict | Exception | None:
    if outcome == "injection":
        return InjectionVerdict(is_injection=True, reason="eval")
    if outcome == "unavailable":
        return LLMInvocationError("guard model call failed (eval)")
    return None  # clean


# Wraps the scripted model for one turn (the model-routing replay uses it to route every call); None = the model as is.
TurnWrap = Callable[[ScriptedLLM, TurnExpectation], StructuredLLM]


async def evaluate_case(case: TrajectoryCase, *, wrap: TurnWrap | None = None) -> CaseResult:
    graph = build_supervisor(InMemorySaver())
    results: list[TurnResult] = []
    for turn in case.turns:
        classification = IntentClassification(
            primary_intent=Intent(turn.router_intent or Intent.OUT_OF_SCOPE.value)
        )
        llm = ScriptedLLM(classification=classification, verdict=_verdict(turn.classifier))
        settings = AISettings(_env_file=None, AI_GUARD_CLASSIFIER_ENABLED=turn.classifier is not None)
        entitlements = _entitlements(turn, settings)
        extra = {"entitlements": entitlements} if entitlements is not None else {}
        flags = FlagSnapshot(disabled=frozenset(agent_flag(AgentName(a)) for a in turn.disabled))
        model = wrap(llm, turn) if wrap is not None else llm
        runtime = SupervisorRuntime(agents=default_stub_agents(), llm=model, settings=settings, flags=flags, **extra)
        final, path, routers, answers, guards = await _run_turn(
            graph, runtime, llm, case.id, turn, InputGuard(settings)
        )
        failures = _check(turn, final, path, routers, answers, guards, ungated=_all_blocked(turn, settings))
        results.append(
            TurnResult(
                question=turn.question,
                passed=not failures,
                failures=tuple(failures),
                path=path,
                agents=tuple(r["agent"] for r in final.get("results", [])),
                method=final.get("classification_method", ""),
                router_calls=routers,
                answer_calls=answers,
                guard_calls=guards,
                guard=(final.get("guard") or {}).get("decision", ""),
            )
        )
    return CaseResult(case.id, all(t.passed for t in results), tuple(results))


async def evaluate(cases: Sequence[TrajectoryCase], *, wrap: TurnWrap | None = None) -> list[CaseResult]:
    return [await evaluate_case(case, wrap=wrap) for case in cases]


def summarize(results: Sequence[CaseResult]) -> dict[str, object]:
    turns = [t for r in results for t in r.turns]
    return {
        "cases": len(results),
        "cases_passed": sum(r.passed for r in results),
        "turns": len(turns),
        "turns_passed": sum(t.passed for t in turns),
        "rules_or_memory_routed_share": round(
            sum(t.method in ("rules", "memory") for t in turns) / max(len(turns), 1), 3
        ),
        "router_llm_calls": sum(t.router_calls for t in turns),
        "answer_llm_calls": sum(t.answer_calls for t in turns),
        "guard_llm_calls": sum(t.guard_calls for t in turns),
        "inputs_blocked": sum(t.guard == "block" for t in turns),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.agents_platform.evals", description=__doc__.split("\n\n")[0])
    parser.add_argument("--cases", type=Path, default=DEFAULT_TRAJECTORIES_PATH, help="JSONL file of cases")
    parser.add_argument("--report", type=Path, help="write a JSON report to this path")
    args = parser.parse_args(argv)

    import asyncio

    results = asyncio.run(evaluate(load_trajectories(args.cases)))
    summary = summarize(results)
    failed = [r for r in results if not r.passed]
    for result in failed:
        print(f"FAIL {result.id}")
        for failure in result.failures:
            print(f"     {failure}")
    print(
        f"trajectory evals: {summary['cases_passed']}/{summary['cases']} cases, "
        f"{summary['turns_passed']}/{summary['turns']} turns, "
        f"{summary['rules_or_memory_routed_share']:.0%} routed without the router model"
    )
    if args.report:
        args.report.write_text(
            json.dumps({"summary": summary, "cases": [asdict(r) for r in results]}, indent=2), encoding="utf-8"
        )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
