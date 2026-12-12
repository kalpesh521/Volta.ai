"""
Answer formats and small talk: "Hi" is a friendly reply (not a refusal), an answer's shape fits the question, the summary
comes first and is grounded, "which device first?" is a ranked plan, and the evidence list is built from facts in code.
"""
from __future__ import annotations

import pytest

from app.agents_platform.agents.optimizer.priority import priority_draft, priority_order
from app.agents_platform.contracts import AgentName, AnswerParts, Plan
from app.agents_platform.guardrails.messages import Refusal, refusal_parts
from app.agents_platform.orchestration.nodes import refuse
from app.agents_platform.orchestration.planner import build_agent_plan
from app.agents_platform.orchestration.planning_intents import PlanningIntent, detect_planning_intents
from app.agents_platform.orchestration.synthesis import merge_drafts, unavailable_answer
from app.agents_platform.contracts import AgentResult, AgentStatus
from app.modules.assistant import prompts
from app.modules.assistant.domain.answer_format import derive_summary, format_for
from app.modules.assistant.domain.answers import (
    AnswerDraft,
    FallbackReason,
    compose_fallback_answer,
    small_talk_answer,
)
from app.modules.assistant.domain.analytics import AnalyticsBundle
from app.modules.assistant.domain.context import AIContext
from app.modules.assistant.domain.evidence import MAX_EVIDENCE, build_evidence
from app.modules.assistant.domain.finalize import finalize_answer
from app.modules.assistant.domain.freshness import DataFreshness, FreshnessStatus
from app.modules.assistant.domain.intents import (
    INTENT_DESCRIPTIONS,
    Intent,
    classify_by_rules,
    is_priority_question,
    is_small_talk,
)
from app.modules.assistant.graph.planner import build_plan
from app.modules.assistant.schemas import AssistantAnswer

DEADLINES = {agent: 5.0 for agent in AgentName}
FRESH = DataFreshness(status=FreshnessStatus.FRESH, threshold_seconds=300)

# --- small talk -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        "Hi", "hello", "Hello Suryaa", "Hey Suryaa!", "hi there", "good morning", "Namaste",
        "Thanks!", "thank you so much 🙏", "Great, thanks Suryaa", "ok", "okay", "cool", "bye", "see you later",
        "Who are you?", "What can you do?", "how can you help me", "what's your name", "How are you?",
    ],
)
def test_greetings_thanks_and_questions_about_suryaa_are_small_talk(question):
    match = classify_by_rules(question)
    assert match.intents == (Intent.SMALL_TALK,) and match.confident


@pytest.mark.parametrize(
    ("question", "intent"),
    [
        ("Hey, which device are you going to prioritize when we have enough energy in the morning", Intent.APPLIANCE_TIMING),
        ("Hi, how is my battery?", Intent.BATTERY),
        ("Hello, what's my solar output", Intent.SOLAR_PRODUCTION),
        ("Thanks, and how much did I save today?", Intent.SAVINGS),
        ("ok so should I run the geyser now?", Intent.APPLIANCE_TIMING),
        ("Hey suryaa, turn off the geyser", Intent.DEVICE_CONTROL),
    ],
)
def test_an_energy_question_that_starts_with_a_greeting_is_not_small_talk(question, intent):
    assert not is_small_talk(question)
    assert classify_by_rules(question).primary is intent


def test_small_talk_is_in_the_router_catalog_and_the_router_rules():
    catalog = prompts.router_messages("hello")[0].content
    assert f"- small_talk: {INTENT_DESCRIPTIONS[Intent.SMALL_TALK]}" in catalog
    assert "Use small_talk only when the whole message" in catalog


def test_v2_plans_small_talk_as_a_direct_reply_with_no_agent():
    built = build_agent_plan(question="Hi", intents=(Intent.SMALL_TALK,), appliance=None, deadlines=DEADLINES)
    assert built.calls == () and built.refusal is None and built.route == "direct"


def test_v2_small_talk_reply_is_the_fixed_friendly_one_not_the_refusal():
    update = refuse({"plan": Plan(direct=FallbackReason.SMALL_TALK.value).model_dump(mode="json")})  # type: ignore[arg-type]
    assert update["fallback_reason"] == "small_talk" and update["llm_used"] is False
    assert update["answer"]["summary"].startswith("Hi, I'm Suryaa")
    assert "outside" not in update["answer"]["summary"]
    assert not any(update["answer"][k] for k in ("observation", "explanation", "recommendation", "estimated_impact"))


def test_v1_small_talk_reads_no_data_and_gets_the_same_reply():
    plan = build_plan([Intent.SMALL_TALK])
    assert plan.tools == () and plan.requires_telemetry is False
    draft = compose_fallback_answer(
        reason=FallbackReason.SMALL_TALK, intents=[Intent.SMALL_TALK], context=AIContext(), analytics=AnalyticsBundle()
    )
    assert draft == small_talk_answer()


# --- formats --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("intents", "kwargs", "expected"),
    [
        (["small_talk"], {"route": "direct", "fallback_reason": "small_talk"}, "chat"),
        (["out_of_scope"], {"route": "refusal"}, "chat"),
        (["battery"], {"fallback_reason": "input_blocked"}, "chat"),
        (["battery"], {}, "fact"),
        (["solar_production", "weather"], {}, "fact"),
        (["appliance_timing"], {}, "advice"),
        (["bill_estimate"], {}, "advice"),
        (["optimize"], {}, "plan"),
        (["forecast"], {}, "plan"),
        (["device_control"], {}, "action"),
        (["battery"], {"has_proposal": True}, "action"),
        (["remember"], {}, "action"),
        (["document"], {}, "document"),
        ([], {}, "fact"),
    ],
)
def test_the_format_follows_the_question(intents, kwargs, expected):
    assert format_for(intents, **kwargs) == expected


def test_finalize_stamps_the_format_and_fills_a_missing_summary_from_the_observation():
    answer = finalize_answer(
        {"observation": "Battery is at 62%. It is charging. Solar is strong.", "explanation": "x"},
        freshness=FRESH, live_advice=True, answer_format="fact",
    )
    assert answer["format"] == "fact"
    assert answer["summary"] == "Battery is at 62%. It is charging."  # first two sentences, never new wording


def test_finalize_keeps_a_summary_the_model_wrote():
    answer = finalize_answer({"summary": "Yes, run it now.", "observation": "o"}, freshness=FRESH, live_advice=True)
    assert answer["summary"] == "Yes, run it now." and "format" not in answer


def test_derive_summary_uses_the_first_non_empty_field():
    assert derive_summary({"observation": "", "recommendation": "Wait for solar."}) == "Wait for solar."
    assert derive_summary({}) == ""


def test_every_fixed_refusal_and_the_unavailable_answer_carry_a_summary():
    for reason in Refusal:
        assert refusal_parts(reason).summary
    assert unavailable_answer().summary
    out_of_scope = compose_fallback_answer(
        reason=FallbackReason.OUT_OF_SCOPE, intents=[Intent.OUT_OF_SCOPE], context=AIContext(), analytics=AnalyticsBundle()
    )
    assert "outside" in out_of_scope.summary


def test_merged_drafts_keep_each_summary_once():
    def result(summary: str) -> AgentResult:
        return AgentResult(agent=AgentName.ENERGY_INSIGHT, status=AgentStatus.OK, draft=AnswerParts(summary=summary, observation="o"))

    assert merge_drafts([result("A."), result("A."), result("B.")]).summary == "A. B."


def test_a_stored_four_field_answer_still_validates_as_the_legacy_format():
    old = {"observation": "o", "explanation": "e", "recommendation": "r", "estimated_impact": "i", "data_time": "t"}
    parsed = AssistantAnswer.model_validate(old)
    assert parsed.format == "advice" and parsed.summary == ""


def test_the_llm_schema_asks_for_the_summary_first():
    assert list(AnswerDraft.model_json_schema()["properties"])[0] == "summary"


# --- prompts ---------------------------------------------------------------------------------------


def _system(version: str, answer_format: str | None = None, intents=("battery",), facts=None) -> str:
    return prompts.answer_messages(
        question="q", intents=list(intents), facts=facts or {}, analytics={}, freshness={},
        version=version, answer_format=answer_format,
    )[0].content


def test_v7_is_the_default_and_v4_stays_registered_for_rollback():
    from app.agents_platform.registry.prompts import ANSWER, default_version, versions

    assert default_version(ANSWER) == prompts.PROMPT_VERSION_V7  # product decision 2026-12-08
    assert prompts.PROMPT_VERSION in versions(ANSWER), "AI_PROMPT_ANSWER_VERSION=2026-10-04.v4 must still roll back"


def test_v7_writes_the_summary_first_with_the_corrected_rule_8():
    text = _system(prompts.PROMPT_VERSION_V7, "plan")
    assert "13. summary answers the question first" in text
    assert "Never infer it from spare solar alone" in text
    assert 'zero expected grid\n   import means "No grid import expected"' not in text
    assert "Answer format: plan:" in text
    assert "14. Quote clock times only as they are written in the facts." in text


def test_every_version_gets_the_spare_solar_note_when_a_device_rating_is_in_the_facts():
    for version in (prompts.PROMPT_VERSION, prompts.PROMPT_VERSION_V7):
        text = _system(version, facts={"devices": {"devices": [{"name": "Washer", "rated_power_kw": 2.0}]}})
        assert "spare solar is at least its rated kW" in text
    assert "spare solar is at least its rated kW" not in _system(prompts.PROMPT_VERSION, facts={"battery": {}})


def test_older_versions_are_byte_identical_whatever_the_format():
    for version in (prompts.PROMPT_VERSION, prompts.PROMPT_VERSION_V5, prompts.PROMPT_VERSION_V6):
        assert _system(version, "plan") == _system(version, None)
        assert "Answer format" not in _system(version, "chat")


def test_v7_drops_the_informational_only_filler_from_intent_guides():
    filler = 'estimated_impact is "Informational only"'
    assert filler not in _system(prompts.PROMPT_VERSION_V7, "fact", intents=("home_profile",))
    assert filler in _system(prompts.PROMPT_VERSION, None, intents=("home_profile",))


def test_the_priority_note_is_sent_only_when_the_facts_hold_a_priority_order():
    assert "priority_order:" in _system(prompts.PROMPT_VERSION_V7, "plan", facts={"optimizer": {"priority_order": []}})
    assert "priority_order:" not in _system(prompts.PROMPT_VERSION_V7, "plan", facts={"optimizer": {}})


# --- "which device first?" ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        "Hey, which device are you going to prioritize when we have enough energy in the morning",
        "In what order should I run my appliances?",
        "Should I run the washing machine or the geyser first?",
        "Which appliance should run first when there is enough solar?",
    ],
)
def test_priority_questions_go_to_the_optimizer(question):
    assert is_priority_question(question)
    assert detect_planning_intents(question, classify_by_rules(question)) == (PlanningIntent.OPTIMIZE,)


@pytest.mark.parametrize(
    "question",
    [
        "Which appliance is using the most power?",
        "Should I run the geyser now?",
        "Which device is consuming the most energy, and estimate my bill next month?",
    ],
)
def test_ordinary_device_questions_are_not_priority_questions(question):
    assert not is_priority_question(question)


def test_a_priority_command_stays_a_device_command():
    match = classify_by_rules("turn on the geyser first")
    assert match.primary is Intent.DEVICE_CONTROL and detect_planning_intents("turn on the geyser first", match) == ()


OPTIMIZER_FACTS = {
    "appliances": [
        {"name": "geyser", "rated_kw": 2.0, "placed": True, "start": "12:00", "end": "13:00", "critical": False},
        {"name": "washing machine", "rated_kw": 0.5, "placed": True, "start": "10:00", "end": "11:00", "critical": False},
        {"name": "ev charger", "rated_kw": 3.3, "placed": True, "start": "10:00", "end": "14:00", "critical": False},
        {"name": "pump", "rated_kw": 1.0, "placed": True, "start": "09:00 tomorrow", "end": "10:00", "critical": False},
        {"name": "fridge", "rated_kw": 0.2, "placed": True, "start": "08:00", "end": "09:00", "critical": True},
        {"name": "ac", "rated_kw": 1.5, "placed": False, "critical": False},
    ]
}


def test_priority_order_ranks_by_time_then_the_bigger_load_and_skips_critical_and_unplaced():
    order = priority_order(OPTIMIZER_FACTS)
    assert [o["name"] for o in order] == ["ev charger", "washing machine", "geyser", "pump"]
    assert order[0] == {"rank": 1, "name": "ev charger", "rated_kw": 3.3, "window": "10:00-14:00", "needs_spare_solar_kw": 3.3}


def test_the_priority_draft_is_a_ranked_list_with_kw_and_windows_and_claims_no_grid_import():
    draft = priority_draft(priority_order(OPTIMIZER_FACTS))
    assert draft is not None and draft.summary.startswith("I'd start with the ev charger (3.3 kW) at 10:00-14:00")
    assert draft.recommendation.splitlines()[1] == "2. Washing machine: 0.5 kW, 10:00-11:00"
    assert "No grid import expected" not in draft.model_dump_json() and draft.estimated_impact == ""
    assert priority_draft([]) is None


# --- evidence -------------------------------------------------------------------------------------


def test_evidence_lists_the_real_inputs_with_labels_and_units_and_no_tool_names():
    facts = {"live_energy": {"solar_kw": 2.1, "load_kw": 1.57}, "battery": {"soc_percent": 64.0}, "grid": {"import_kw": 0.0, "export_kw": 0.53}}
    analytics = {
        "solar_surplus": {"state": "surplus", "surplus_kw": 0.53},
        "appliance": {"device_name": "Washing machine", "rated_power_kw": 2.0, "expected_grid_import_kw": 1.47},
    }
    evidence = build_evidence(facts, analytics)
    assert evidence[:2] == [
        {"label": "Washing machine draws", "value": 2.0, "unit": "kW"},
        {"label": "Expected grid import", "value": 1.47, "unit": "kW"},
    ]
    labels = [e["label"] for e in evidence]
    assert "Spare solar" in labels and "Battery charge" in labels and "Sending to grid" in labels
    assert "Buying from grid" not in labels  # zero import is noise, not evidence
    assert not any("_" in label for label in labels)


def test_evidence_from_a_plan_names_each_device_window_and_is_capped():
    facts = {"optimizer": {**OPTIMIZER_FACTS, "savings_inr": 12.5, "grid_import_kwh": 3.0}}
    evidence = build_evidence(facts, {})
    assert {"label": "Geyser (12:00-13:00)", "value": 2.0, "unit": "kW"} in evidence
    assert {"label": "Plan saves", "value": 12.5, "unit": "₹"} in evidence
    assert len(evidence) <= MAX_EVIDENCE


def test_no_data_means_no_evidence():
    assert build_evidence({}, {}) == [] and build_evidence(None, None) == []
