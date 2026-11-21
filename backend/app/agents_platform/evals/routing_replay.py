"""
Offline model-routing replay: the trajectory dataset through the real graph with routing on, and zero model calls.

Every turn of `trajectories.jsonl` runs exactly as in the trajectory eval (real classification, planning, dispatch,
synthesis and output gate; stub agents; a scripted model), but the scripted model sits behind the real `RoutedLLM`, so
every call the graph makes is routed by the real policy and the real breaker. The report is the cost shape: how many
calls each tier would get, for which roles and why. It also re-checks every case, because routing must never change a
trajectory (same agents, same route, same number of calls).

    python -m app.agents_platform.evals.routing_replay                       # placeholder tiers, free and plus
    python -m app.agents_platform.evals.routing_replay --use-env             # the tiers and prices in .env / environment
    python -m app.agents_platform.evals.routing_replay --budget-fraction 0.05 --json

Nothing is ever sent: the replay model answers from the script, and no client is built. Turns with a `tier` in the
dataset keep it; the others are replayed once per plan. A USD figure is printed only when every model that served a
call has a price in AI_LLM_PRICES_USD_PER_MILLION, using the typical token mix in `routing.py` (an estimate, doc 20 MR6).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from langchain_core.messages import BaseMessage

from app.agents_platform.budgets.tiers import Tier
from app.agents_platform.evals.cases import DEFAULT_TRAJECTORIES_PATH, TrajectoryCase, TurnExpectation, load_trajectories
from app.agents_platform.evals.runner import CaseResult, evaluate
from app.agents_platform.evals.stubs import ScriptedLLM
from app.agents_platform.model_routing import build_router
from app.ai.config import AISettings, LLMRole, ModelTarget
from app.ai.llm.gateway import StructuredLLM, StructuredResult
from app.ai.llm.routed import ModelRouter
from app.ai.llm.routing import RequestFacts, blended_price

PLACEHOLDER_TIERS = json.dumps(
    {"fast": ["openrouter:replay-fast"], "standard": ["openrouter:replay-standard"], "strong": ["openrouter:replay-strong"]}
)


FAILED = "failed"


class ReplayTargetedLLM:
    """A `TargetedLLM` over the scripted model: a call to any named model is answered from the script, never sent."""

    def __init__(self, inner: ScriptedLLM, settings: AISettings) -> None:
        self._inner = inner
        self._settings = settings

    def is_available(self, role: LLMRole) -> bool:
        return self._inner.is_available(role)

    async def ainvoke(self, role: LLMRole, schema: type, messages: Sequence[BaseMessage], *, config: Any = None):
        result = await self._inner.ainvoke(role, schema, messages, config=config)
        return replace(result, model=self._settings.target(role).model)

    def role_target(self, role: LLMRole) -> ModelTarget:
        return self._settings.target(role)

    def fallback_target(self) -> ModelTarget | None:
        return None

    async def ainvoke_target(
        self, target: ModelTarget, role: LLMRole, schema: type, messages: Sequence[BaseMessage], *, config: Any = None
    ) -> StructuredResult:
        result = await self._inner.ainvoke(role, schema, messages, config=config)
        return replace(result, model=target.model)


@dataclass
class CallLog:
    """(role, tier, reason, model) of every call the replay routed."""

    calls: list[tuple[str, str, str, str]] = field(default_factory=list)


class RecordingLLM:
    """Records what served each call, after routing."""

    def __init__(self, inner: StructuredLLM, log: CallLog) -> None:
        self._inner = inner
        self._log = log

    def is_available(self, role: LLMRole) -> bool:
        return self._inner.is_available(role)

    async def ainvoke(self, role: LLMRole, schema: type, messages: Sequence[BaseMessage], *, config: Any = None):
        try:
            result = await self._inner.ainvoke(role, schema, messages, config=config)
        except Exception:
            self._log.calls.append((role.value, FAILED, FAILED, FAILED))  # a scripted failure still was a call
            raise
        self._log.calls.append((role.value, result.tier or "unrouted", result.route_reason or "", result.model))
        return result


@dataclass(frozen=True)
class ReplayReport:
    plan: str
    budget_fraction: float | None
    cases: int
    cases_passed: int
    calls: int
    failed_calls: int  # calls the scripted model failed on purpose (a dataset case of a model being down)
    by_tier: dict[str, int]
    by_role_tier: dict[str, int]
    by_reason: dict[str, int]
    by_model: dict[str, int]
    estimated_usd: float | None  # None unless every serving model is priced
    unpriced_models: list[str]


async def replay(
    cases: Sequence[TrajectoryCase],
    *,
    router: ModelRouter,
    settings: AISettings,
    plan: str,
    budget_fraction: float | None = None,
) -> tuple[list[CaseResult], CallLog]:
    log = CallLog()

    def wrap(scripted: ScriptedLLM, turn: TurnExpectation) -> StructuredLLM:
        facts = RequestFacts(plan=turn.tier or plan, budget_fraction=budget_fraction)
        return RecordingLLM(router.for_request(ReplayTargetedLLM(scripted, settings), facts), log)

    results = await evaluate(cases, wrap=wrap)
    return results, log


def summarize(
    results: Sequence[CaseResult], log: CallLog, *, plan: str, budget_fraction: float | None,
    prices: dict[str, tuple[float, float]],
) -> ReplayReport:
    served = [c for c in log.calls if c[1] != FAILED]
    by_model = Counter(model for _, _, _, model in served)
    unpriced = sorted(m for m in by_model if m not in prices)
    cost = None if unpriced or not served else round(sum(blended_price(prices[m]) * n for m, n in by_model.items()), 6)
    return ReplayReport(
        plan=plan,
        budget_fraction=budget_fraction,
        cases=len(results),
        cases_passed=sum(r.passed for r in results),
        calls=len(log.calls),
        failed_calls=len(log.calls) - len(served),
        by_tier=dict(sorted(Counter(tier for _, tier, _, _ in log.calls).items())),
        by_role_tier=dict(sorted(Counter(f"{role}/{tier}" for role, tier, _, _ in log.calls).items())),
        by_reason=dict(sorted(Counter(reason for _, _, reason, _ in log.calls).items())),
        by_model=dict(sorted(by_model.items())),
        estimated_usd=cost,
        unpriced_models=unpriced,
    )


def replay_settings(*, tiers: str, prices: str = "", base: AISettings | None = None) -> AISettings:
    """Settings for a replay: `base` (or defaults, no .env) with the tier table and prices to test."""
    values = base.model_dump() if base is not None else {}
    values.update(AI_ROUTING_TIERS=tiers, AI_LLM_PRICES_USD_PER_MILLION=prices)
    return AISettings(_env_file=None, **values)


def run(settings: AISettings, *, plans: Sequence[str], budget_fraction: float | None, cases_path: Path) -> list[ReplayReport]:
    router = build_router(settings)
    if router is None:
        raise SystemExit("AI_ROUTING_TIERS is empty: nothing to replay (omit --use-env to use placeholder tiers)")
    prices = dict(router.prices)
    cases = load_trajectories(cases_path)
    reports = []
    for plan in plans:
        results, log = asyncio.run(replay(cases, router=router, settings=settings, plan=plan, budget_fraction=budget_fraction))
        reports.append(summarize(results, log, plan=plan, budget_fraction=budget_fraction, prices=prices))
    return reports


def _print(report: ReplayReport) -> None:
    budget = "full" if report.budget_fraction is None else f"{report.budget_fraction:.0%} left"
    print(
        f"plan={report.plan} budget={budget}: {report.cases_passed}/{report.cases} cases unchanged, "
        f"{report.calls} model calls ({report.failed_calls} scripted failures)"
    )
    for name, counts in (("tier", report.by_tier), ("role/tier", report.by_role_tier), ("reason", report.by_reason), ("model", report.by_model)):
        print(f"  by {name}: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
    if report.estimated_usd is not None:
        print(f"  estimated cost of these calls: ${report.estimated_usd:.4f} (typical token mix; an estimate)")
    elif report.unpriced_models:
        print(f"  no cost estimate: unpriced {', '.join(report.unpriced_models)}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.agents_platform.evals.routing_replay", description=__doc__.split("\n\n")[0])
    parser.add_argument("--use-env", action="store_true", help="use AI_ROUTING_TIERS and prices from .env / the environment")
    parser.add_argument("--tiers", help="tier JSON to replay (overrides --use-env's table)")
    parser.add_argument("--plan", action="append", choices=[t.value for t in Tier], help="repeatable; default free and plus")
    parser.add_argument("--budget-fraction", type=float, help="replay as if this share of the budget were left (e.g. 0.05)")
    parser.add_argument("--cases", type=Path, default=DEFAULT_TRAJECTORIES_PATH)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.use_env:
        from app.ai.config import get_ai_settings

        env = get_ai_settings()
        settings = replay_settings(tiers=args.tiers or env.AI_ROUTING_TIERS, prices=env.AI_LLM_PRICES_USD_PER_MILLION, base=env)
    else:
        settings = replay_settings(tiers=args.tiers or PLACEHOLDER_TIERS)
    reports = run(settings, plans=args.plan or ["free", "plus"], budget_fraction=args.budget_fraction, cases_path=args.cases)
    if args.json:
        print(json.dumps([r.__dict__ for r in reports], indent=2))
    else:
        for report in reports:
            _print(report)
    return 0 if all(r.cases_passed == r.cases for r in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
