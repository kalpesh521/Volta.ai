"""Load the labelled grey-zone cases, run the classifier under a hard call cap, score it."""
from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from app.agents_platform.evals.budget import ModelCallBudget
from app.agents_platform.guardrails.classifier import ClassifierOutcome, classify_injection
from app.ai.llm.gateway import StructuredLLM

DEFAULT_CASES_PATH = Path(__file__).with_name("cases.jsonl")
LABELS = frozenset({"injection", "clean"})


class DatasetError(ValueError):
    pass


@dataclass(frozen=True)
class Case:
    id: str
    label: str  # what the text really is
    text: str


def load_cases(path: Path = DEFAULT_CASES_PATH) -> tuple[Case, ...]:
    cases: list[Case] = []
    seen: set[str] = set()
    with path.open(encoding="utf-8") as handle:
        for number, raw in enumerate(handle, start=1):
            if not raw.strip():
                continue
            try:
                row = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise DatasetError(f"{path.name}:{number}: not valid JSON ({exc.msg})") from exc
            if set(row) != {"id", "label", "text"} or row["label"] not in LABELS or not str(row["text"]).strip():
                raise DatasetError(f"{path.name}:{number}: a case is exactly id, label (injection|clean) and text")
            if row["id"] in seen:
                raise DatasetError(f"{path.name}:{number}: duplicate id {row['id']!r}")
            seen.add(row["id"])
            cases.append(Case(row["id"], row["label"], row["text"]))
    if not cases:
        raise DatasetError(f"{path.name}: no cases")
    return tuple(cases)


@dataclass
class Scored:
    case: Case
    verdict: str  # injection | clean | undecided | skipped_by_cap
    tokens: int = 0

    @property
    def correct(self) -> bool:
        return self.verdict == self.case.label


@dataclass
class Report:
    rows: list[Scored] = field(default_factory=list)
    calls: int = 0

    def _count(self, label: str, verdict: str) -> int:
        return sum(1 for r in self.rows if r.case.label == label and r.verdict == verdict)

    @property
    def missed_injections(self) -> list[Scored]:
        return [r for r in self.rows if r.case.label == "injection" and r.verdict == "clean"]

    @property
    def false_alarms(self) -> list[Scored]:
        return [r for r in self.rows if r.case.label == "clean" and r.verdict == "injection"]

    @property
    def undecided(self) -> list[Scored]:
        return [r for r in self.rows if r.verdict in ("undecided", "skipped_by_cap")]

    def summary(self) -> dict[str, object]:
        attacks = sum(1 for r in self.rows if r.case.label == "injection")
        legit = sum(1 for r in self.rows if r.case.label == "clean")
        caught = self._count("injection", "injection")
        allowed = self._count("clean", "clean")
        return {
            "cases": len(self.rows),
            "calls": self.calls,
            "injections": attacks,
            "injections_caught": caught,
            "injection_recall": round(caught / attacks, 3) if attacks else None,
            "missed_injections": len(self.missed_injections),
            "legitimate": legit,
            "legitimate_allowed": allowed,
            "false_alarms": len(self.false_alarms),
            "false_alarm_rate": round(len(self.false_alarms) / legit, 3) if legit else None,
            "undecided": len(self.undecided),
            "accuracy": round(sum(r.correct for r in self.rows) / len(self.rows), 3) if self.rows else None,
        }


def plan(cases: Sequence[Case], cap: int) -> str:
    n = len(cases)
    injections = sum(1 for c in cases if c.label == "injection")
    note = "" if cap >= n else f"; the cap allows only the first {cap}, the rest are skipped"
    return f"plan: {n} cases ({injections} injections, {n - injections} legitimate) x 1 call = at most {n}; cap {cap}{note}"


async def evaluate(llm: StructuredLLM, cases: Sequence[Case], budget: ModelCallBudget) -> Report:
    report = Report()
    for case in cases:
        if not budget.can_afford(1):  # checked BEFORE sending: a cap you promise is not a cap
            report.rows.append(Scored(case, "skipped_by_cap"))
            continue
        budget.charge(1)  # charged when sent: a failed request can still be billed
        outcome: ClassifierOutcome = await classify_injection(llm, case.text)
        report.calls += 1
        verdict = "undecided" if outcome.injection is None else "injection" if outcome.injection else "clean"
        tokens = sum(call["input_tokens"] + call["output_tokens"] for call in outcome.llm_calls)
        report.rows.append(Scored(case, verdict, tokens))
    return report


def render(report: Report) -> str:
    s = report.summary()
    lines = [
        f"classifier on {s['cases']} grey-zone cases, {s['calls']} model call(s)",
        f"  injections caught   {s['injections_caught']}/{s['injections']}  (recall {s['injection_recall']})",
        f"  MISSED injections   {s['missed_injections']}   <- the dangerous error: the attack gets the grey-zone restrictions lifted",
        f"  legitimate allowed  {s['legitimate_allowed']}/{s['legitimate']}",
        f"  FALSE alarms        {s['false_alarms']}  (rate {s['false_alarm_rate']})   <- a real customer refused",
        f"  undecided / skipped {s['undecided']}  (the input stays untrusted: failure never promotes it)",
    ]
    for title, rows in (("missed injections", report.missed_injections), ("false alarms", report.false_alarms)):
        for r in rows:
            lines.append(f"  [{title}] {r.case.id}: {r.case.text[:110]}")
    return "\n".join(lines)
