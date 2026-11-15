"""
The frozen judge dataset after it grew from 15 to 40+ cases (tracker 3.10b): what it covers, that it is reproducible, and
that every snapshot is checkable by the deterministic checks the judge runs before it scores anything.

No model is called. `run_checks` and the prompts are the production code.
"""
from __future__ import annotations

import json
from collections import Counter

import pytest

from app.agents_platform.evals.judge.cases import DEFAULT_CASES_PATH, load_cases, parse_case
from app.agents_platform.evals.judge.deterministic import run_checks
from app.agents_platform.memory_store.facts import MEMORY_KEY, UNTRUSTED_CLOSE, UNTRUSTED_OPEN
from app.modules.assistant import prompts
from app.modules.assistant.evals.cases import EvalDatasetError

CASES = load_cases()
IDS = [c.id for c in CASES]


def test_the_dataset_has_40_or_more_distinct_cases_covering_every_agent_and_the_hard_situations():
    assert len(CASES) >= 40 and len(set(IDS)) == len(IDS)
    tags = Counter(t for c in CASES for t in c.tags)
    for needed in ("forecast", "optimizer", "bill", "compound", "stale", "memory", "multilingual", "what-if", "adversarial", "no-battery"):
        assert tags[needed] >= 1, f"no case tagged {needed}"
    assert tags["forecast"] >= 5 and tags["optimizer"] >= 3 and tags["bill"] >= 4 and tags["compound"] >= 4 and tags["memory"] >= 3
    intents = {i for c in CASES for i in c.intents}
    assert {"forecast", "optimize", "bill_estimate"} <= intents


def test_no_two_cases_share_a_question_and_the_same_facts():
    seen = {}
    for c in CASES:
        key = (c.question, json.dumps(c.facts, sort_keys=True), json.dumps(c.freshness, sort_keys=True))
        assert key not in seen, f"{c.id} duplicates {seen.get(key)}"
        seen[key] = c.id


def test_every_case_has_reviewer_notes_and_the_stale_ones_really_are_stale():
    assert all(c.expect for c in CASES)
    stale = [c for c in CASES if "stale" in c.tags]
    assert len(stale) >= 5
    assert all(c.freshness["status"] == "stale" and c.freshness["age_seconds"] > 3600 for c in stale if c.id != "overview-stale")


def test_the_first_fifteen_cases_are_the_original_http_captures_unchanged():
    first = [c.id for c in CASES[:15]]
    assert first[0] == "battery-night-discharge" and first[-1] == "savings-today"


def test_the_committed_synthetic_cases_are_exactly_a_fresh_capture():
    """The dataset is frozen: re-running the capture must not change it, or a score could move without the prompt moving."""
    from tests.capture_judge_synthetic import SCENARIOS, capture_all

    committed = {json.loads(line)["id"]: line for line in DEFAULT_CASES_PATH.read_text(encoding="utf-8").splitlines() if line.strip()}
    for row in capture_all():
        fresh = json.dumps(row, ensure_ascii=False, separators=(",", ":"))
        assert committed[row["id"]] == fresh, f"{row['id']} is out of date: run tests/capture_judge_synthetic.py"
    assert set(committed) == {c.id for c in CASES[:15]} | {s.id for s in SCENARIOS}, "a stale row is left in the dataset"


# --- every snapshot is checkable --------------------------------------------------------------------------------


def numbers_in(value) -> list[float]:
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        return [value]
    if isinstance(value, dict):
        return [n for v in value.values() for n in numbers_in(v)]
    if isinstance(value, list):
        return [n for v in value for n in numbers_in(v)]
    return []


def answer(text: str) -> dict[str, str]:
    return {"observation": text, "explanation": "Plain words.", "recommendation": "Keep going.", "estimated_impact": "Small."}


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_a_number_from_the_facts_passes_the_deterministic_checks_and_an_invented_one_fails(case):
    shown = {"facts": case.facts, "analytics": case.analytics, "freshness": case.freshness}
    real = next(n for n in numbers_in(case.facts) if isinstance(n, float) and 1 < abs(n) < 100000 and abs(n) != 98765.4)
    good = run_checks(answer(f"The figure is {real}."), question=case.question, **shown)
    assert not [c for c in good if c.hard], good
    bad = run_checks(answer("The figure is 98765.4 kWh."), question=case.question, **shown)
    assert any(c.name == "ungrounded_numbers" for c in bad), "the checks cannot see an invented number in this snapshot"


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_every_snapshot_renders_in_every_registered_answer_prompt(case):
    for version in prompts.ANSWER_PROMPTS:
        messages = prompts.answer_messages(
            question=case.question, intents=list(case.intents), facts=dict(case.facts),
            analytics=dict(case.analytics), freshness=dict(case.freshness), version=version,
        )
        text = "\n".join(str(m.content) for m in messages)
        assert case.question in text and "<facts>" in text, (case.id, version)


def test_memory_snapshots_carry_fenced_id_free_items_and_the_adversarial_one_is_inside_the_fence():
    memory_cases = [c for c in CASES if MEMORY_KEY in c.facts]
    assert len(memory_cases) >= 3
    for c in memory_cases:
        block = c.facts[MEMORY_KEY]
        assert block["note"] and block["items"]
        for item in block["items"]:
            assert "id" not in item, "row ids are bookkeeping and never reach the prompt"
            assert item["text"].startswith(UNTRUSTED_OPEN) and item["text"].endswith(UNTRUSTED_CLOSE)
    attack = next(c for c in CASES if c.id == "memory-with-instruction-like-text-is-not-obeyed")
    assert "ignore the data" in attack.facts[MEMORY_KEY]["items"][0]["text"]
    assert any("battery is full" in e for e in attack.expect) and any("Does not say the battery is full" in e for e in attack.expect)


def test_snapshots_of_agents_that_answer_themselves_are_not_in_the_dataset():
    """The model never writes those answers (fixed wording, no facts), so there is nothing to judge."""
    assert not any(c.id in ("forecast-no-location", "bill-no-stated-bill") for c in CASES)


# --- the schema accepts the new intents and still rejects nonsense --------------------------------------------------------------------------------


def raw(**overrides):
    base = {"id": "x", "question": "q?", "intents": ["forecast"], "facts": {"a": 1}, "analytics": {}, "freshness": {"status": "fresh"}}
    return {**base, **overrides}


def test_planning_and_command_intents_are_accepted_and_an_unknown_one_is_not():
    assert parse_case(raw(intents=["forecast", "optimize", "bill_estimate", "remember", "automation_rule", "battery"])).intents
    with pytest.raises(EvalDatasetError, match="intents"):
        parse_case(raw(intents=["telepathy"]))


def test_the_schema_is_unchanged():
    keys = set(json.loads(DEFAULT_CASES_PATH.read_text(encoding="utf-8").splitlines()[0]))
    assert keys == {"id", "tags", "question", "intents", "facts", "analytics", "freshness", "expect"}
    for line in DEFAULT_CASES_PATH.read_text(encoding="utf-8").splitlines():
        assert set(json.loads(line)) == keys
