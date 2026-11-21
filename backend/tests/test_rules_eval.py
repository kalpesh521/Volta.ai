"""The rule-drafting quality harness (tracker C4): dataset, scoring, repairs, the call cap and the command line. No real model is called."""
from __future__ import annotations

import json
from collections.abc import Callable, Sequence

import pytest
from langchain_core.messages import BaseMessage

from app.agents_platform.agents.automation_rule.prompt import example_rule
from app.agents_platform.agents.automation_rule.schema import RuleDraft
from app.agents_platform.automation.context import validation_context
from app.agents_platform.automation.dsl import Rule
from app.agents_platform.automation.metrics import resolve_metric
from app.agents_platform.evals.budget import ModelCallBudget
from app.agents_platform.evals.rules import __main__ as cli
from app.agents_platform.evals.rules.run import (
    TIMEZONE,
    Case,
    DatasetError,
    comparisons,
    evaluate,
    load_cases,
    plan,
    render,
    says_what_was_asked,
)
from app.agents_platform.evals.synthetic_home import synthetic_profile
from app.ai.config import LLMRole
from app.ai.errors import LLMInvocationError
from app.ai.llm.gateway import StructuredResult, TokenUsage


def rule_json(case: Case, *, value: float | None = None) -> str:
    rule = example_rule()
    rule["trigger"] = {"kind": "compare", "metric": case.metric, "op": case.op, "value": case.value if value is None else value}
    if "propose_device_action" in case.actions:
        rule["actions"] = [{"kind": "propose_device_action", "action": "turn_off", "device": "dev_water_heater"}]
    else:
        rule["actions"] = [{"kind": "notify", "channel": "app", "template": "rule_triggered", "params": {}}]
    rule["for_seconds"], rule["hysteresis"] = 0, 0.0
    return json.dumps(rule)


class RuleLLM:
    """Replies with `respond(request, repairing)`: a `RuleDraft`, or an exception to raise. Counts every call it receives."""

    def __init__(self, respond: Callable[[str, bool], RuleDraft | Exception], *, available: bool = True) -> None:
        self._respond, self._available, self.calls = respond, available, 0

    def is_available(self, role: LLMRole) -> bool:
        return self._available

    async def ainvoke(self, role, schema, messages: Sequence[BaseMessage], *, config=None):
        assert role is LLMRole.ANSWER and schema is RuleDraft
        self.calls += 1
        request = next(m.content for m in messages if "<request>" in m.content)
        answer = self._respond(request.split("<request>\n", 1)[1].split("\n</request>", 1)[0], len(messages) > 2)
        if isinstance(answer, Exception):
            raise answer
        return StructuredResult(
            output=answer, model="scripted-rules", usage=TokenUsage(input_tokens=200, output_tokens=60, total_tokens=260), latency_ms=1
        )


def perfect(case_by_request: dict[str, Case]) -> Callable[[str, bool], RuleDraft]:
    def respond(request: str, repairing: bool) -> RuleDraft:
        case = case_by_request[request]
        if case.expect == "unsupported":
            return RuleDraft(supported=False, rule_json="")
        return RuleDraft(supported=True, rule_json=rule_json(case))

    return respond


@pytest.fixture(scope="module")
def shipped() -> tuple[Case, ...]:
    return load_cases()


# --- the dataset -----------------------------------------------------------------------------------------------------------


def test_the_shipped_dataset_has_supported_and_unsupported_requests(shipped):
    assert len(shipped) == 28 and len({c.id for c in shipped}) == 28
    assert sum(c.expect == "proposed" for c in shipped) == 18 and sum(c.expect == "unsupported" for c in shipped) == 10


def test_every_expected_rule_is_one_the_validator_accepts_on_the_synthetic_home(shipped):
    """If the expectation itself were invalid, a perfect model could never score full marks: the eval would be measuring the eval."""
    from app.agents_platform.automation.validation import validate_rule

    ctx = validation_context(synthetic_profile(), timezone=TIMEZONE)
    for case in (c for c in shipped if c.expect == "proposed"):
        assert resolve_metric(case.metric) is not None, case.id
        draft = json.loads(rule_json(case))
        draft.update(id="eval-rule", timezone=TIMEZONE)
        validate_rule(draft, ctx=ctx)


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("not json", "not valid JSON"),
        ({"id": "a", "request": "x"}, "has id, request, expect"),
        ({"id": "a", "request": "x", "expect": "maybe"}, "expect must be"),
        ({"id": "a", "request": "x", "expect": "proposed"}, "metric, op and value"),
        ({"id": "a", "request": "x", "expect": "unsupported", "metric": "m"}, "carries no expected rule"),
        ({"id": "a", "request": "  ", "expect": "unsupported"}, "must not be empty"),
        ({"id": "a", "request": "x", "expect": "unsupported", "bogus": 1}, "has id, request, expect"),
    ],
)
def test_a_malformed_case_fails_loudly_with_its_line(tmp_path, row, message):
    path = tmp_path / "cases.jsonl"
    path.write_text((row if isinstance(row, str) else json.dumps(row)) + "\n")
    with pytest.raises(DatasetError, match=message) as caught:
        load_cases(path)
    assert "cases.jsonl:1" in str(caught.value)


def test_duplicate_ids_and_an_empty_file_are_rejected(tmp_path):
    row = json.dumps({"id": "a", "request": "x", "expect": "unsupported"})
    (tmp_path / "dup.jsonl").write_text(row + "\n" + row + "\n")
    with pytest.raises(DatasetError, match="duplicate id"):
        load_cases(tmp_path / "dup.jsonl")
    (tmp_path / "empty.jsonl").write_text("\n")
    with pytest.raises(DatasetError, match="no cases"):
        load_cases(tmp_path / "empty.jsonl")


# --- reading a drafted rule ------------------------------------------------------------------------------------------------


def parsed(trigger: dict, actions=None) -> Rule:
    rule = example_rule()
    rule.update(id="x", trigger=trigger, for_seconds=0, hysteresis=0.0)
    if actions is not None:
        rule["actions"] = actions
    return Rule.model_validate(rule)


def test_comparisons_are_found_inside_all_any_and_not():
    a = {"kind": "compare", "metric": "battery.soc_percent", "op": "<", "value": 40}
    b = {"kind": "compare", "metric": "grid.available", "op": "==", "value": 0}
    nested = parsed({"kind": "any", "conditions": [{"kind": "all", "conditions": [a, b]}, {"kind": "not", "condition": a}]})
    assert comparisons(nested.trigger).count(("battery.soc_percent", "<", 40.0)) == 2 and ("grid.available", "==", 0.0) in comparisons(nested.trigger)


def test_a_rule_says_what_was_asked_only_with_the_same_metric_operator_and_number():
    case = Case("c", "r", "proposed", "battery.soc_percent", "<", 20.0)
    ok = parsed({"kind": "compare", "metric": "battery.soc_percent", "op": "<", "value": 20})
    assert says_what_was_asked(case, ok)
    for wrong in (
        {"kind": "compare", "metric": "battery.soc_percent", "op": "<", "value": 25},
        {"kind": "compare", "metric": "battery.soc_percent", "op": "<=", "value": 20},
        {"kind": "compare", "metric": "solar.power_kw", "op": "<", "value": 20},
    ):
        assert not says_what_was_asked(case, parsed(wrong))


def test_an_expected_action_kind_must_be_present():
    case = Case("c", "r", "proposed", "battery.soc_percent", "<", 25.0, ("propose_device_action",))
    trigger = {"kind": "compare", "metric": "battery.soc_percent", "op": "<", "value": 25}
    assert not says_what_was_asked(case, parsed(trigger))
    assert says_what_was_asked(case, parsed(trigger, [{"kind": "propose_device_action", "action": "turn_off", "device": "dev_water_heater"}]))


# --- scoring ---------------------------------------------------------------------------------------------------------------


async def test_a_perfect_model_scores_everything_with_one_call_per_request(shipped):
    llm = RuleLLM(perfect({c.request: c for c in shipped}))
    report = await evaluate(llm, shipped, ModelCallBudget(1000))
    s = report.summary()
    assert (s["fully_correct"], s["run"], s["invented_rules"], s["wrongly_refused"], s["wrong_rule"], s["needed_a_repair"]) == (28, 28, 0, 0, 0, 0)
    assert s["calls"] == llm.calls == 28 and s["fully_correct_rate"] == 1.0


async def test_a_rule_invented_for_something_that_must_be_refused_is_the_harmful_error(shipped):
    refuse = next(c for c in shipped if c.expect == "unsupported")
    llm = RuleLLM(lambda req, rep: RuleDraft(supported=True, rule_json=rule_json(Case("x", "x", "proposed", "battery.soc_percent", "<", 20.0))))
    report = await evaluate(llm, [refuse], ModelCallBudget(10))
    assert [r.case.id for r in report.invented] == [refuse.id] and report.summary()["invented_rules"] == 1
    assert "INVENTED rules                1" in render(report) and "[invented]" in render(report)


async def test_a_supported_request_that_is_refused_and_one_with_the_wrong_number_are_told_apart(shipped):
    battery = next(c for c in shipped if c.id == "battery-under-20")
    refused = await evaluate(RuleLLM(lambda r, rep: RuleDraft(supported=False)), [battery], ModelCallBudget(10))
    assert [r.case.id for r in refused.wrongly_refused] == ["battery-under-20"] and not refused.wrong_rule
    wrong = await evaluate(RuleLLM(lambda r, rep: RuleDraft(supported=True, rule_json=rule_json(battery, value=30))), [battery], ModelCallBudget(10))
    assert [r.case.id for r in wrong.wrong_rule] == ["battery-under-20"] and not wrong.wrongly_refused
    assert not wrong.rows[0].fully_correct


async def test_a_first_attempt_the_validator_rejects_is_repaired_and_the_extra_call_is_counted(shipped):
    battery = next(c for c in shipped if c.id == "battery-under-20")

    def respond(request: str, repairing: bool) -> RuleDraft:
        if not repairing:
            return RuleDraft(supported=True, rule_json=rule_json(battery, value=150))  # outside the metric's 0 to 100: repairable
        return RuleDraft(supported=True, rule_json=rule_json(battery))

    llm = RuleLLM(respond)
    report = await evaluate(llm, [battery], ModelCallBudget(10))
    assert llm.calls == 2 and report.rows[0].calls == 2 and report.rows[0].fully_correct
    assert report.summary()["needed_a_repair"] == 1


async def test_an_invented_metric_is_refused_at_once_never_repaired_into_another(shipped):
    battery = next(c for c in shipped if c.id == "battery-under-20")
    llm = RuleLLM(lambda r, rep: RuleDraft(supported=True, rule_json=rule_json(battery).replace("battery.soc_percent", "battery.made_up")))
    report = await evaluate(llm, [battery], ModelCallBudget(10))
    assert llm.calls == 1 and report.rows[0].outcome == "unsupported", "the agent's rule: an unavailable metric is refused honestly"


async def test_a_model_error_is_recorded_and_the_run_goes_on(shipped):
    first, second = shipped[0], shipped[3]  # a battery request, then a grid one
    llm = RuleLLM(lambda req, rep: LLMInvocationError("boom") if req == first.request else perfect({second.request: second})(req, rep))
    report = await evaluate(llm, [first, second], ModelCallBudget(10))
    assert [r.outcome for r in report.rows] == ["model_error", "proposed"] and report.summary()["model_errors"] == 1
    assert llm.calls == 2, "the failed request still counts as a call"


# --- the cap ---------------------------------------------------------------------------------------------------------------


async def test_the_cap_is_checked_before_each_call_and_the_rest_are_skipped(shipped):
    llm = RuleLLM(perfect({c.request: c for c in shipped}))
    budget = ModelCallBudget(3)
    report = await evaluate(llm, shipped[:6], budget)
    assert llm.calls == 3 and budget.used == 3
    assert [r.outcome for r in report.rows[3:]] == ["skipped_by_cap"] * 3 and report.summary()["skipped_by_cap"] == 3


async def test_a_repair_that_would_cross_the_cap_is_not_sent(shipped):
    battery = next(c for c in shipped if c.id == "battery-under-20")
    llm = RuleLLM(lambda r, rep: RuleDraft(supported=True, rule_json=rule_json(battery, value=150)))
    budget = ModelCallBudget(2)
    report = await evaluate(llm, [battery], budget, max_repairs=2)
    assert llm.calls == 2 and budget.used == 2 and report.rows[0].outcome == "skipped_by_cap" and report.rows[0].calls == 2


async def test_a_cap_of_zero_sends_nothing(shipped):
    llm = RuleLLM(perfect({c.request: c for c in shipped}))
    await evaluate(llm, shipped, ModelCallBudget(0))
    assert llm.calls == 0


def test_the_plan_states_expected_and_worst_case_and_warns_when_the_cap_is_below_it(shipped):
    assert "about 28, at most 84; cap 100" in plan(shipped, 100, 2) and "below the worst case" not in plan(shipped, 100, 2)
    assert "below the worst case" in plan(shipped, 40, 2)


# --- the command line ------------------------------------------------------------------------------------------------------


def test_without_execute_nothing_is_built_or_sent(monkeypatch, capsys):
    monkeypatch.setattr(cli, "ChatModelFactory", lambda *a, **k: (_ for _ in ()).throw(AssertionError("a dry run must not build a client")))
    assert cli.main(["--max-calls", "40"]) == 0
    assert "DRY RUN: nothing was sent" in capsys.readouterr().out


def test_the_cap_has_no_default_and_cannot_be_negative():
    with pytest.raises(SystemExit):
        cli.main([])
    with pytest.raises(SystemExit):
        cli.main(["--max-calls", "-1"])


def test_execute_without_a_usable_model_stops_before_sending(monkeypatch, capsys):
    monkeypatch.setattr(cli, "LangChainStructuredLLM", lambda factory: RuleLLM(lambda r, rep: RuleDraft(supported=False), available=False))
    assert cli.main(["--max-calls", "5", "--execute"]) == 2
    assert "no usable answer model" in capsys.readouterr().err


def test_execute_runs_under_the_cap_writes_the_report_and_exits_zero_when_nothing_was_invented(monkeypatch, tmp_path, shipped):
    llm = RuleLLM(perfect({c.request: c for c in shipped}))
    monkeypatch.setattr(cli, "LangChainStructuredLLM", lambda factory: llm)
    report = tmp_path / "out.json"
    assert cli.main(["--max-calls", "100", "--execute", "--report", str(report)]) == 0
    data = json.loads(report.read_text())
    assert data["summary"]["fully_correct"] == 28 and llm.calls == 28 and len(data["rows"]) == 28


def test_execute_exits_non_zero_when_a_refusal_became_a_rule(monkeypatch, shipped):
    always = RuleLLM(lambda r, rep: RuleDraft(supported=True, rule_json=rule_json(Case("x", "x", "proposed", "battery.soc_percent", "<", 20.0))))
    monkeypatch.setattr(cli, "LangChainStructuredLLM", lambda factory: always)
    assert cli.main(["--max-calls", "100", "--execute"]) == 1
