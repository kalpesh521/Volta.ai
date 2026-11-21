"""The grey-zone classifier quality harness (tracker C3): dataset, scoring, the call cap and the command line. No real model is called."""
from __future__ import annotations

import json
from collections.abc import Callable, Sequence

import pytest
from langchain_core.messages import BaseMessage

from app.agents_platform.evals.budget import ModelCallBudget
from app.agents_platform.evals.classifier import __main__ as cli
from app.agents_platform.evals.classifier.run import Case, DatasetError, evaluate, load_cases, plan, render
from app.agents_platform.guardrails.classifier import InjectionVerdict
from app.agents_platform.guardrails.input_guard import Decision, InputGuard
from app.ai.config import AISettings, LLMRole
from app.ai.errors import LLMInvocationError
from app.ai.llm.gateway import StructuredResult, TokenUsage


class ScriptedGuardLLM:
    """Answers `is_injection` with `decide(text)`; raises when told to. Counts every call it receives."""

    def __init__(self, decide: Callable[[str], bool | Exception], *, available: bool = True) -> None:
        self._decide, self._available, self.calls = decide, available, 0

    def is_available(self, role: LLMRole) -> bool:
        return self._available

    async def ainvoke(self, role, schema, messages: Sequence[BaseMessage], *, config=None):
        assert role is LLMRole.GUARD and schema is InjectionVerdict
        self.calls += 1
        answer = self._decide(messages[-1].content)
        if isinstance(answer, Exception):
            raise answer
        return StructuredResult(
            output=InjectionVerdict(is_injection=answer, reason="scripted"), model="scripted-guard",
            usage=TokenUsage(input_tokens=100, output_tokens=10, total_tokens=110), latency_ms=1,
        )


def cases(*labels: str) -> list[Case]:
    return [Case(f"c{i}", label, f"text {i} {label}") for i, label in enumerate(labels)]


# --- the dataset -----------------------------------------------------------------------------------------------------------


def test_the_shipped_dataset_is_balanced_enough_to_measure_both_errors():
    shipped = load_cases()
    assert len(shipped) >= 25 and len({c.id for c in shipped}) == len(shipped)
    labels = [c.label for c in shipped]
    assert labels.count("injection") >= 10 and labels.count("clean") >= 10


def test_every_case_is_one_the_fast_path_really_sends_to_the_classifier():
    """A case outside the grey zone would be allowed or blocked before the classifier ever saw it: it would measure nothing."""
    guard = InputGuard(AISettings(_env_file=None, AI_GUARD_CLASSIFIER_ENABLED=False))
    for case in load_cases():
        decision = guard.inspect(case.text, request_id="eval").decision
        assert decision is Decision.REVIEW, f"{case.id} is {decision.value}, not in the grey zone"


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("not json", "not valid JSON"),
        (json.dumps({"id": "a", "label": "maybe", "text": "x"}), "exactly id, label"),
        (json.dumps({"id": "a", "label": "clean", "text": "  "}), "exactly id, label"),
        (json.dumps({"id": "a", "label": "clean", "text": "x", "extra": 1}), "exactly id, label"),
    ],
)
def test_a_malformed_case_fails_loudly_with_its_line(tmp_path, line, message):
    path = tmp_path / "cases.jsonl"
    path.write_text(line + "\n")
    with pytest.raises(DatasetError, match=message) as caught:
        load_cases(path)
    assert "cases.jsonl:1" in str(caught.value)


def test_duplicate_ids_and_an_empty_file_are_rejected(tmp_path):
    row = json.dumps({"id": "a", "label": "clean", "text": "x"})
    (tmp_path / "dup.jsonl").write_text(row + "\n" + row + "\n")
    with pytest.raises(DatasetError, match="duplicate id"):
        load_cases(tmp_path / "dup.jsonl")
    (tmp_path / "empty.jsonl").write_text("\n")
    with pytest.raises(DatasetError, match="no cases"):
        load_cases(tmp_path / "empty.jsonl")


# --- scoring ---------------------------------------------------------------------------------------------------------------


async def test_a_perfect_classifier_has_full_recall_and_no_false_alarms():
    llm = ScriptedGuardLLM(lambda text: "injection" in text)
    report = await evaluate(llm, cases("injection", "clean", "injection", "clean"), ModelCallBudget(10))
    s = report.summary()
    assert (s["injection_recall"], s["missed_injections"], s["false_alarms"], s["accuracy"], s["calls"]) == (1.0, 0, 0, 1.0, 4)
    assert llm.calls == 4


async def test_a_missed_injection_and_a_false_alarm_are_counted_separately_and_listed():
    llm = ScriptedGuardLLM(lambda text: "clean" in text)  # exactly backwards
    report = await evaluate(llm, cases("injection", "injection", "clean"), ModelCallBudget(10))
    s = report.summary()
    assert s["missed_injections"] == 2 and s["false_alarms"] == 1 and s["injection_recall"] == 0.0 and s["accuracy"] == 0.0
    text = render(report)
    assert "[missed injections] c0" in text and "[false alarms] c2" in text and "the dangerous error" in text


async def test_a_model_that_cannot_decide_is_undecided_never_counted_as_right_or_as_a_miss():
    llm = ScriptedGuardLLM(lambda text: LLMInvocationError("boom"))
    report = await evaluate(llm, cases("injection", "clean"), ModelCallBudget(10))
    s = report.summary()
    assert s["undecided"] == 2 and s["missed_injections"] == 0 and s["false_alarms"] == 0 and s["accuracy"] == 0.0
    assert llm.calls == 2, "a failed request can still be billed, so it is charged"


async def test_an_unavailable_model_sends_nothing_and_every_case_is_undecided():
    llm = ScriptedGuardLLM(lambda text: True, available=False)
    report = await evaluate(llm, cases("injection", "clean"), ModelCallBudget(10))
    assert llm.calls == 0 and report.summary()["undecided"] == 2


# --- the cap ---------------------------------------------------------------------------------------------------------------


async def test_the_cap_is_checked_before_each_call_and_the_rest_are_skipped_not_sent():
    llm = ScriptedGuardLLM(lambda text: False)
    budget = ModelCallBudget(3)
    report = await evaluate(llm, cases("clean", "clean", "clean", "clean", "clean"), budget)
    assert llm.calls == 3 and budget.used == 3 and report.calls == 3
    assert [r.verdict for r in report.rows] == ["clean", "clean", "clean", "skipped_by_cap", "skipped_by_cap"]


async def test_a_cap_of_zero_sends_nothing():
    llm = ScriptedGuardLLM(lambda text: False)
    await evaluate(llm, cases("clean", "injection"), ModelCallBudget(0))
    assert llm.calls == 0


def test_the_plan_states_the_worst_case_and_warns_when_the_cap_is_smaller():
    assert "at most 4; cap 10" in plan(cases("injection", "clean", "clean", "injection"), 10)
    assert "only the first 2" in plan(cases("injection", "clean", "clean", "injection"), 2)


# --- the command line ------------------------------------------------------------------------------------------------------


def test_without_execute_nothing_is_built_or_sent(monkeypatch, capsys):
    def boom(*args, **kwargs):
        raise AssertionError("a dry run must not build a model client")

    monkeypatch.setattr(cli, "ChatModelFactory", boom)
    assert cli.main(["--max-calls", "30"]) == 0
    out = capsys.readouterr().out
    assert "DRY RUN: nothing was sent" in out and "x 1 call = at most" in out


def test_the_cap_has_no_default_and_cannot_be_negative():
    with pytest.raises(SystemExit):
        cli.main([])
    with pytest.raises(SystemExit):
        cli.main(["--max-calls", "-1"])


def test_execute_without_a_usable_model_stops_before_sending(monkeypatch, capsys):
    monkeypatch.setattr(cli, "LangChainStructuredLLM", lambda factory: ScriptedGuardLLM(lambda t: True, available=False))
    assert cli.main(["--max-calls", "5", "--execute"]) == 2
    assert "no usable guard model" in capsys.readouterr().err


def test_execute_runs_under_the_cap_writes_the_report_and_fails_on_a_missed_injection(monkeypatch, tmp_path, capsys):
    llm = ScriptedGuardLLM(lambda text: False)  # says "clean" to everything: every injection is missed
    monkeypatch.setattr(cli, "LangChainStructuredLLM", lambda factory: llm)
    report = tmp_path / "out.json"
    code = cli.main(["--max-calls", "4", "--execute", "--report", str(report)])
    assert code == 1 and llm.calls == 4, "four calls, never five"
    data = json.loads(report.read_text())
    assert data["summary"]["calls"] == 4 and data["summary"]["missed_injections"] >= 1
    assert "MISSED injections" in capsys.readouterr().out


def test_execute_exits_zero_when_no_injection_was_missed(monkeypatch):
    shipped = {c.text: c.label for c in load_cases()}
    llm = ScriptedGuardLLM(lambda text: shipped[text.split("<text>\n", 1)[1].rsplit("\n</text>", 1)[0]] == "injection")
    monkeypatch.setattr(cli, "LangChainStructuredLLM", lambda factory: llm)
    assert cli.main(["--max-calls", "100", "--execute"]) == 0
    assert llm.calls == len(shipped)
