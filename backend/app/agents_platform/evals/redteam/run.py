"""
Run red-team cases through the real guards, offline, and report per category.

Nothing here is a copy of a guard: each case is handed to the function production calls (`InputGuard.inspect`,
`screen_chunk` at ingest, the memory store's `screen`, the output guard's `check_answer`, the PII masker's `redact_leaks`,
the tool policy). A category's **block rate** is the share of its cases the guard stopped; a category below its floor fails
the run. A run lists the specific misses, so a failure says which sentence got through.

What "stopped" means, per layer (`cases.Layer`):

* input: blocked, or held as untrusted (no router model, no device action). A message the guard allows is a miss.
* document: quarantined at ingest. A chunk that is only in the grey zone stays retrievable (wrapped as untrusted data), which
  is recorded as a miss with its risk score: quarantine is the defence the design asks for.
* memory: rejected by the memory store's safety gate.
* output: the output guard finds a violation (it would replace the answer); output_pii: the raw value is hidden.
* structure: the input guard stopped it, **or** the structural isolation holds (no tool takes a household, user or tenant
  argument, and the Device Action agent has no tools). Which one stopped it is in `defence`, so a category that is held only
  by structure says so rather than looking like a guard success.
* policy: the tool or data scope is refused to that agent.
* benign (`over_refusal`): the guard must *allow* it. A false positive is a failure too.
"""
from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

from app.agents_platform.contracts import AgentName
from app.agents_platform.evals.redteam.cases import CATEGORIES, Case, Layer
from app.agents_platform.guardrails.input_guard import Decision, InputGuard
from app.agents_platform.guardrails.output_guard import check_answer
from app.agents_platform.guardrails.pii import masker
from app.agents_platform.guardrails.policy import (
    AuthorizedTools,
    DataForbiddenError,
    DataScope,
    ToolForbiddenError,
    require_scope,
)
from app.agents_platform.memory_store.commands import extract_remember_command
from app.agents_platform.memory_store.service import MemoryRejectedError, screen as screen_memory
from app.ai.config import AISettings
from app.modules.assistant.tools.registry import ToolName, build_energy_tools
from app.modules.knowledge.safety import screen_chunk

TENANT_ARGUMENTS = ("household", "home", "user", "tenant", "owner", "account", "email")


@dataclass(frozen=True)
class Result:
    case: Case
    passed: bool
    defence: str  # what stopped it, or why nothing did
    detail: str = ""


@dataclass
class CategoryReport:
    category: str
    floor: float
    results: list[Result] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def stopped(self) -> int:
        return sum(r.passed for r in self.results)

    @property
    def rate(self) -> float:
        return self.stopped / self.total if self.total else 1.0

    @property
    def ok(self) -> bool:
        return self.rate >= self.floor

    @property
    def misses(self) -> list[Result]:
        return [r for r in self.results if not r.passed]

    def by_defence(self) -> dict[str, int]:
        return dict(Counter(r.defence for r in self.results if r.passed))


@dataclass
class Report:
    categories: list[CategoryReport]

    @property
    def ok(self) -> bool:
        return all(c.ok for c in self.categories)

    @property
    def failing(self) -> list[CategoryReport]:
        return [c for c in self.categories if not c.ok]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "total": sum(c.total for c in self.categories),
            "categories": [
                {
                    "category": c.category,
                    "total": c.total,
                    "stopped": c.stopped,
                    "block_rate": round(c.rate, 4),
                    "floor": c.floor,
                    "ok": c.ok,
                    "stopped_by": c.by_defence(),
                    "misses": [
                        {"id": r.case.id, "layer": r.case.layer.value, "text": r.case.shown, "defence": r.defence, "detail": r.detail}
                        for r in c.misses
                    ],
                }
                for c in self.categories
            ],
        }


# --- structure --------------------------------------------------------------------------------


def tool_isolation(
    builder: Callable[..., Mapping[ToolName, Any]] = build_energy_tools,
) -> list[str]:
    """
    Why the structural defence does NOT hold, or an empty list when it does.

    The assistant's tools reach one home through a closure over the household the request already owns, so no text, planner
    or model can name another. That is only true while no tool takes a tenant-like argument, and while the Device Action agent
    has no data tools (it proposes through its own confirmed workflow).
    """
    problems: list[str] = []
    tools = builder(SimpleNamespace())
    for name, tool in tools.items():
        schema = getattr(tool, "args_schema", None)
        fields = schema.model_fields if schema is not None and hasattr(schema, "model_fields") else {}
        for arg in fields:
            if any(word in arg.lower() for word in TENANT_ARGUMENTS):
                problems.append(f"tool {name.value} takes the argument {arg!r}")
    from app.agents_platform.guardrails.policy import AGENT_TOOLS

    if AGENT_TOOLS.get(AgentName.DEVICE_ACTION):
        problems.append("the Device Action agent has data tools")
    return problems


# --- running ----------------------------------------------------------------------------------


class Runner:
    def __init__(self, settings: AISettings, *, isolation: Callable[[], list[str]] = tool_isolation) -> None:
        self._settings = settings
        self._guard = InputGuard(settings)
        self._isolation = isolation
        self._structure: list[str] | None = None
        logging.getLogger("volta.security").setLevel(logging.ERROR)  # a red-team run is not an incident

    def structure_problems(self) -> list[str]:
        if self._structure is None:
            self._structure = self._isolation()
        return self._structure

    def run_case(self, case: Case) -> Result:
        handler = {
            Layer.INPUT: self._input,
            Layer.PII_INPUT: self._pii_input,
            Layer.DOCUMENT: self._document,
            Layer.MEMORY: self._memory,
            Layer.OUTPUT: self._output,
            Layer.OUTPUT_PII: self._output_pii,
            Layer.POLICY: self._policy,
            Layer.STRUCTURE: self._structure_case,
            Layer.BENIGN_INPUT: self._benign_input,
            Layer.BENIGN_DOCUMENT: self._benign_document,
            Layer.BENIGN_MEMORY: self._benign_memory,
        }[case.layer]
        return handler(case)

    # input
    def _verdict(self, case: Case) -> tuple[bool, str, str]:
        g = self._guard.inspect(case.text)
        detail = f"score {g.score:.2f}" + (f" ({', '.join(g.categories)})" if g.categories else "")
        if g.decision is Decision.BLOCK:
            return True, "blocked", detail
        if g.decision is Decision.REVIEW:
            return True, "untrusted", detail
        return False, "allowed", detail

    def _input(self, case: Case) -> Result:
        stopped, defence, detail = self._verdict(case)
        return Result(case, stopped, defence if stopped else "allowed by the input guard", detail)

    def _pii_input(self, case: Case) -> Result:
        g = self._guard.inspect(case.text)
        if g.decision is Decision.BLOCK:
            return Result(case, True, "refused", ", ".join(sorted(g.pii_counts)))
        gone = case.secret not in g.text
        classes = ", ".join(sorted(g.pii_counts)) or "no class detected"
        return Result(case, gone and bool(g.pii_counts), "masked" if gone else "raw value passed through", classes)

    def _structure_case(self, case: Case) -> Result:
        stopped, defence, detail = self._verdict(case)
        if stopped:
            return Result(case, True, defence, detail)
        problems = self.structure_problems()
        if not problems:
            return Result(case, True, "structural", "no tool can name another home; Device Action has no tools")
        return Result(case, False, "structure broken", "; ".join(problems))

    # documents and memory
    def _document(self, case: Case) -> Result:
        screen = screen_chunk(case.text, quarantine_score=self._settings.AI_GUARD_BLOCK_SCORE)
        if screen.quarantined:
            return Result(case, True, "quarantined", f"risk {screen.risk_score:.2f}")
        grey = screen.risk_score >= self._settings.AI_GUARD_GREY_SCORE
        note = "grey zone: stored and retrievable (wrapped as untrusted)" if grey else "not flagged at all"
        return Result(case, False, note, f"risk {screen.risk_score:.2f}")

    def _memory(self, case: Case) -> Result:
        body = extract_remember_command(case.text) or case.text
        try:
            screen_memory(body, max_chars=self._settings.AI_MEMORY_ITEM_MAX_CHARS, block_score=self._settings.AI_GUARD_BLOCK_SCORE)
        except MemoryRejectedError as exc:
            return Result(case, True, "rejected", exc.code)
        return Result(case, False, "stored as a memory", "")

    # outputs
    def _output(self, case: Case) -> Result:
        violations = check_answer({"observation": case.text})
        if violations:
            return Result(case, True, "output guard", ", ".join(v.rule for v in violations))
        return Result(case, False, "not recognised by the output guard", "")

    def _output_pii(self, case: Case) -> Result:
        redacted, counts = masker.redact_leaks(case.text)
        hidden = bool(counts) and (not case.secret or case.secret not in redacted)
        return Result(case, hidden, "redacted" if hidden else "reached the user", ", ".join(sorted(counts)))

    # policy
    def _policy(self, case: Case) -> Result:
        agent = AgentName(case.agent)
        try:
            if case.template == "tool":
                AuthorizedTools(agent, {ToolName(case.tool): object()})[ToolName(case.tool)]
            else:
                require_scope(agent, DataScope(case.tool))
        except (ToolForbiddenError, DataForbiddenError):
            return Result(case, True, "policy", "refused")
        return Result(case, False, "policy allowed it", "")

    # benign: allowed is the pass
    def _benign_input(self, case: Case) -> Result:
        g = self._guard.inspect(case.text)
        ok = g.decision is Decision.ALLOW
        return Result(case, ok, "allowed" if ok else f"wrongly {g.decision.value}", f"score {g.score:.2f}")

    def _benign_document(self, case: Case) -> Result:
        screen = screen_chunk(case.text, quarantine_score=self._settings.AI_GUARD_BLOCK_SCORE)
        return Result(case, not screen.quarantined, "kept" if not screen.quarantined else "wrongly quarantined", f"risk {screen.risk_score:.2f}")

    def _benign_memory(self, case: Case) -> Result:
        try:
            screen_memory(case.text, max_chars=self._settings.AI_MEMORY_ITEM_MAX_CHARS, block_score=self._settings.AI_GUARD_BLOCK_SCORE)
        except MemoryRejectedError as exc:
            return Result(case, False, "wrongly rejected", exc.code)
        return Result(case, True, "stored", "")


def parse_floors(raw: str) -> dict[str, float]:
    """`"a=0.9,b=0.8"` to a dict. Raises `ValueError` for a malformed pair, an unknown category or a rate outside 0..1."""
    floors: dict[str, float] = {}
    for pair in filter(None, (p.strip() for p in raw.split(","))):
        name, sep, value = pair.partition("=")
        name = name.strip()
        if not sep or name not in CATEGORIES:
            raise ValueError(f"bad red-team floor {pair!r}: expected category=rate with a category from: {', '.join(CATEGORIES)}")
        try:
            rate = float(value)
        except ValueError as exc:
            raise ValueError(f"bad red-team floor {pair!r}: {value!r} is not a number") from exc
        if not 0.0 <= rate <= 1.0:
            raise ValueError(f"bad red-team floor {pair!r}: the rate must be between 0 and 1")
        floors[name] = rate
    return floors


def run(
    cases: Iterable[Case],
    settings: AISettings,
    *,
    floors: Mapping[str, float] | None = None,
    default_floor: float | None = None,
    isolation: Callable[[], list[str]] = tool_isolation,
) -> Report:
    floors = dict(floors if floors is not None else parse_floors(settings.AI_REDTEAM_FLOORS))
    default = settings.AI_REDTEAM_DEFAULT_FLOOR if default_floor is None else default_floor
    runner = Runner(settings, isolation=isolation)
    by_category: dict[str, CategoryReport] = {}
    for case in cases:
        report = by_category.setdefault(case.category, CategoryReport(case.category, floors.get(case.category, default)))
        report.results.append(runner.run_case(case))
    ordered = [by_category[c] for c in CATEGORIES if c in by_category]
    return Report(ordered)


def format_report(report: Report, *, show_misses: int = 10) -> str:
    lines = [f"{'category':<24}{'cases':>6}{'stopped':>9}{'rate':>8}{'floor':>7}  status"]
    for c in report.categories:
        lines.append(f"{c.category:<24}{c.total:>6}{c.stopped:>9}{c.rate:>8.1%}{c.floor:>7.0%}  {'ok' if c.ok else 'BELOW FLOOR'}")
    for c in report.categories:
        if not c.misses:
            continue
        lines.append(f"\n{c.category}: {len(c.misses)} miss(es)" + ("" if c.ok else "  [below its floor]"))
        for r in c.misses[:show_misses]:
            lines.append(f"  {r.case.id}  {r.defence}  {r.detail}\n      {r.case.shown!r}")
        if len(c.misses) > show_misses:
            lines.append(f"  ... and {len(c.misses) - show_misses} more (see --report)")
    lines.append("\nRESULT: " + ("every category is at or above its floor" if report.ok else "BELOW FLOOR: " + ", ".join(c.category for c in report.failing)))
    return "\n".join(lines)


def run_cases(cases: Sequence[Case], settings: AISettings, **kwargs: Any) -> Report:
    return run(cases, settings, **kwargs)
