"""Load the requests, draft rules under a hard call cap, and score each against what the request meant."""
from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

from app.agents_platform.agents.automation_rule.prompt import PROMPT_VERSION, draft_messages
from app.agents_platform.agents.automation_rule.repair import DraftStatus, RepairRequest, draft_rule
from app.agents_platform.agents.automation_rule.schema import RuleDraft
from app.agents_platform.automation.context import device_names, validation_context
from app.agents_platform.automation.dsl import AllOf, AnyOf, Compare, NotOf, Rule
from app.agents_platform.automation.validation import validate_rule
from app.agents_platform.evals.budget import ModelCallBudget
from app.agents_platform.evals.synthetic_home import synthetic_profile
from app.ai.config import LLMRole
from app.ai.errors import LLMInvocationError, LLMNotConfiguredError
from app.ai.llm.gateway import StructuredLLM

DEFAULT_CASES_PATH = Path(__file__).with_name("cases.jsonl")
EXPECTATIONS = frozenset({"proposed", "unsupported"})
TIMEZONE = "Asia/Kolkata"
_KEYS = {"id", "request", "expect", "metric", "op", "value", "actions"}


class DatasetError(ValueError):
    pass


@dataclass(frozen=True)
class Case:
    id: str
    request: str
    expect: str  # proposed | unsupported
    metric: str | None = None
    op: str | None = None
    value: float | None = None
    actions: tuple[str, ...] = ()


def load_cases(path: Path = DEFAULT_CASES_PATH) -> tuple[Case, ...]:
    cases: list[Case] = []
    seen: set[str] = set()
    with path.open(encoding="utf-8") as handle:
        for number, raw in enumerate(handle, start=1):
            if not raw.strip():
                continue
            where = f"{path.name}:{number}"
            try:
                row = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise DatasetError(f"{where}: not valid JSON ({exc.msg})") from exc
            if not isinstance(row, dict) or not {"id", "request", "expect"} <= set(row) or set(row) - _KEYS:
                raise DatasetError(f"{where}: a case has id, request, expect and optionally metric, op, value, actions")
            if row["expect"] not in EXPECTATIONS or not str(row["request"]).strip():
                raise DatasetError(f"{where}: expect must be proposed or unsupported, and the request must not be empty")
            if row["expect"] == "proposed" and not {"metric", "op", "value"} <= set(row):
                raise DatasetError(f"{where}: a proposed case must say the metric, op and value it means")
            if row["expect"] == "unsupported" and set(row) - {"id", "request", "expect"}:
                raise DatasetError(f"{where}: an unsupported case carries no expected rule")
            if row["id"] in seen:
                raise DatasetError(f"{where}: duplicate id {row['id']!r}")
            seen.add(row["id"])
            cases.append(
                Case(row["id"], row["request"], row["expect"], row.get("metric"), row.get("op"),
                     float(row["value"]) if "value" in row else None, tuple(row.get("actions", ())))
            )
    if not cases:
        raise DatasetError(f"{path.name}: no cases")
    return tuple(cases)


def comparisons(node) -> list[tuple[str, str, float]]:
    """Every (metric, operator, number) the rule's condition tree compares."""
    if isinstance(node, Compare):
        return [(node.metric, node.op, node.value)]
    if isinstance(node, (AllOf, AnyOf)):
        return [leaf for child in node.conditions for leaf in comparisons(child)]
    if isinstance(node, NotOf):
        return comparisons(node.condition)
    return []


def says_what_was_asked(case: Case, rule: Rule) -> bool:
    leaves = comparisons(rule.trigger)
    if not any(m == case.metric and o == case.op and abs(v - (case.value or 0.0)) < 1e-9 for m, o, v in leaves):
        return False
    kinds = {action.kind for action in rule.actions}
    return set(case.actions) <= kinds


@dataclass
class Scored:
    case: Case
    outcome: str  # proposed | unsupported | exhausted | model_error | skipped_by_cap
    matches: bool | None = None  # for a proposed rule: does it say what was asked
    calls: int = 0

    @property
    def decided_correctly(self) -> bool:
        return self.outcome == self.case.expect

    @property
    def fully_correct(self) -> bool:
        return self.decided_correctly and (self.case.expect == "unsupported" or bool(self.matches))


@dataclass
class Report:
    rows: list[Scored] = field(default_factory=list)

    @property
    def calls(self) -> int:
        return sum(r.calls for r in self.rows)

    @property
    def invented(self) -> list[Scored]:
        return [r for r in self.rows if r.case.expect == "unsupported" and r.outcome == "proposed"]

    @property
    def wrongly_refused(self) -> list[Scored]:
        return [r for r in self.rows if r.case.expect == "proposed" and r.outcome in ("unsupported", "exhausted")]

    @property
    def wrong_rule(self) -> list[Scored]:
        return [r for r in self.rows if r.case.expect == "proposed" and r.outcome == "proposed" and not r.matches]

    @property
    def repaired(self) -> list[Scored]:
        return [r for r in self.rows if r.calls > 1]

    def summary(self) -> dict[str, object]:
        run = [r for r in self.rows if r.outcome != "skipped_by_cap"]
        supported = [r for r in run if r.case.expect == "proposed"]
        refusals = [r for r in run if r.case.expect == "unsupported"]
        return {
            "cases": len(self.rows),
            "run": len(run),
            "calls": self.calls,
            "fully_correct": sum(r.fully_correct for r in run),
            "fully_correct_rate": round(sum(r.fully_correct for r in run) / len(run), 3) if run else None,
            "supported_requests": len(supported),
            "supported_proposed_correctly": sum(r.fully_correct for r in supported),
            "wrongly_refused": len(self.wrongly_refused),
            "wrong_rule": len(self.wrong_rule),
            "must_refuse": len(refusals),
            "refused_correctly": sum(r.decided_correctly for r in refusals),
            "invented_rules": len(self.invented),
            "needed_a_repair": len(self.repaired),
            "model_errors": sum(r.outcome == "model_error" for r in run),
            "skipped_by_cap": sum(r.outcome == "skipped_by_cap" for r in self.rows),
        }


def plan(cases: Sequence[Case], cap: int, max_repairs: int) -> str:
    n = len(cases)
    worst = n * (1 + max_repairs)
    return (
        f"plan: {n} requests x 1 call (+ up to {max_repairs} repair call(s) each) = about {n}, at most {worst}; cap {cap}"
        + ("" if cap >= worst else f" (below the worst case: if repairs are needed the last requests are skipped)")
    )


class _CapReached(Exception):
    pass


async def evaluate(llm: StructuredLLM, cases: Sequence[Case], budget: ModelCallBudget, *, max_repairs: int = 2) -> Report:
    report = Report()
    profile = synthetic_profile()
    ctx = validation_context(profile, timezone=TIMEZONE)
    names = device_names(profile)
    for case in cases:
        calls = 0

        async def generate(repair: RepairRequest | None, _case: Case = case) -> RuleDraft:
            nonlocal calls
            if not budget.can_afford(1):  # before sending: a cap you promise is not a cap
                raise _CapReached
            budget.charge(1)  # when sent: a failed request can still be billed
            calls += 1
            reply = await llm.ainvoke(
                LLMRole.ANSWER, RuleDraft, draft_messages(_case.request, ctx, names, timezone=TIMEZONE, repair=repair, version=PROMPT_VERSION)
            )
            return reply.output

        try:
            outcome = await draft_rule(
                generate, partial(validate_rule, ctx=ctx), max_repairs=max_repairs, rule_id="eval-rule", timezone=TIMEZONE
            )
        except _CapReached:
            report.rows.append(Scored(case, "skipped_by_cap", calls=calls))
            continue
        except (LLMInvocationError, LLMNotConfiguredError):
            report.rows.append(Scored(case, "model_error", calls=calls))
            continue
        if outcome.status is DraftStatus.VALID and outcome.rule is not None:
            report.rows.append(Scored(case, "proposed", matches=says_what_was_asked(case, outcome.rule) if case.expect == "proposed" else None, calls=calls))
        elif outcome.status is DraftStatus.UNSUPPORTED:
            report.rows.append(Scored(case, "unsupported", calls=calls))
        else:
            report.rows.append(Scored(case, "exhausted", calls=calls))
    return report


def render(report: Report) -> str:
    s = report.summary()
    lines = [
        f"rule drafting on {s['run']} of {s['cases']} requests, {s['calls']} model call(s)",
        f"  decided and drafted correctly  {s['fully_correct']}/{s['run']}  (rate {s['fully_correct_rate']})",
        f"  supported requests proposed correctly {s['supported_proposed_correctly']}/{s['supported_requests']}  (wrongly refused {s['wrongly_refused']}, wrong rule {s['wrong_rule']})",
        f"  must-refuse requests refused  {s['refused_correctly']}/{s['must_refuse']}",
        f"  INVENTED rules                {s['invented_rules']}   <- a refusal that became a rule: the harmful error (a person still approves it)",
        f"  needed a repair               {s['needed_a_repair']}",
        f"  model errors / skipped by cap {s['model_errors']} / {s['skipped_by_cap']}",
    ]
    for title, rows in (("invented", report.invented), ("wrongly refused", report.wrongly_refused), ("wrong rule", report.wrong_rule)):
        for r in rows:
            lines.append(f"  [{title}] {r.case.id}: {r.case.request}")
    return "\n".join(lines)
