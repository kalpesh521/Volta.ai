"""
The prompt canary (tracker 5.4b): stable assignment by conversation id, the registry hook (including the saved-memory rule on a
canary arm), the arm in meta and metrics, and the comparison that recommends promote, hold or rollback.
"""
from __future__ import annotations

import json
import random

import pytest

from app.agents_platform.api.deps import get_platform
from app.agents_platform.online.comparison import (
    HARD_FAILURE_MARGIN,
    Recommendation,
    Scored,
    compare,
    main,
    read_samples,
)
from app.agents_platform.evals.judge.rubric import CRITERIA
from app.agents_platform.platform import build_platform
from app.agents_platform.registry import prompts as registry
from app.agents_platform.registry.canary import Arm, CanaryConfig, assign_arm, bucket
from app.ai.config import AISettings
from app.core.metrics import PROMPT_ARM_REQUESTS
from app.modules.assistant import prompts
from app.modules.assistant.deps import get_structured_llm
from main import app
from tests.assistant_helpers import FakeStructuredLLM
from tests.test_assistant_api import _home
from tests.test_supervisor_api import BATTERY_Q, ask_v2

V4, V6 = prompts.PROMPT_VERSION, prompts.PROMPT_VERSION_V6
DEFAULT = prompts.PROMPT_VERSION_V7  # the registry default (control arm) since 2026-12-08


def settings(**overrides) -> AISettings:
    return AISettings(_env_file=None, **overrides)


# --- assignment -----------------------------------------------------------------------------------


def ids(n: int) -> list[str]:
    return [f"{i:032x}" for i in range(n)]


def test_a_conversation_never_changes_arm():
    config = CanaryConfig(V6, 0.3)
    first = {c: assign_arm(c, config) for c in ids(500)}
    for _ in range(5):
        assert {c: assign_arm(c, config) for c in ids(500)} == first


def test_the_canary_gets_about_the_configured_share():
    for fraction in (0.05, 0.25, 0.5):
        arms = [assign_arm(c, CanaryConfig(V6, fraction)) for c in ids(20_000)]
        share = arms.count(Arm.CANARY) / len(arms)
        assert abs(share - fraction) < 0.01, (fraction, share)


def test_raising_the_fraction_only_adds_conversations():
    small, large = CanaryConfig(V6, 0.05), CanaryConfig(V6, 0.20)
    for c in ids(5000):
        if assign_arm(c, small) is Arm.CANARY:
            assert assign_arm(c, large) is Arm.CANARY


def test_a_new_experiment_picks_different_conversations():
    a = {c for c in ids(5000) if assign_arm(c, CanaryConfig("exp-a", 0.2)) is Arm.CANARY}
    b = {c for c in ids(5000) if assign_arm(c, CanaryConfig("exp-b", 0.2)) is Arm.CANARY}
    assert a != b and len(a & b) < 0.6 * len(a)  # not the same people every time


def test_the_bounds_of_the_fraction():
    assert all(assign_arm(c, CanaryConfig(V6, 1.0)) is Arm.CANARY for c in ids(200))
    assert all(assign_arm(c, CanaryConfig(V6, 0.0)) is None for c in ids(200))
    assert all(assign_arm(c, CanaryConfig("", 0.5)) is None for c in ids(200))  # no version: off
    assert all(0.0 <= bucket(c, "x") < 1.0 for c in ids(2000))


# --- the registry hook ----------------------------------------------------------------------------


def test_the_canary_is_off_by_default_and_changes_nothing():
    resolved = registry.resolve_prompts(settings())
    assert resolved.canary == CanaryConfig() and resolved.arm is None
    assert resolved.for_conversation("any") is resolved


def test_a_canary_conversation_runs_the_candidate_and_a_control_one_runs_the_default():
    resolved = registry.resolve_prompts(settings(AI_CANARY_PROMPT_VERSION=V6, AI_CANARY_FRACTION=0.5))
    seen = {}
    for c in ids(200):
        chosen = resolved.for_conversation(c)
        seen.setdefault(chosen.arm, chosen)
    assert seen["canary"].answer_version == V6 and seen["control"].answer_version == DEFAULT
    assert resolved.answer_version == DEFAULT, "the shared object is never mutated: the default stays the default"


def test_a_bad_canary_setting_stops_startup():
    with pytest.raises(registry.UnknownPromptVersionError):
        registry.resolve_prompts(settings(AI_CANARY_PROMPT_VERSION="2099-01-01.v9", AI_CANARY_FRACTION=0.1))
    with pytest.raises(ValueError, match="control"):
        registry.resolve_prompts(settings(AI_CANARY_PROMPT_VERSION=DEFAULT, AI_CANARY_FRACTION=0.1))
    with pytest.raises(ValueError, match="nothing to canary"):
        registry.resolve_prompts(settings(AI_CANARY_FRACTION=0.1))
    with pytest.raises(Exception):
        build_platform(settings(AI_CANARY_PROMPT_VERSION="nope", AI_CANARY_FRACTION=0.1))


def test_the_canary_must_differ_from_an_explicitly_chosen_control():
    chosen = registry.resolve_prompts(settings(AI_PROMPT_ANSWER_VERSION=V6, AI_CANARY_PROMPT_VERSION=V4, AI_CANARY_FRACTION=0.1))
    assert chosen.answer_version == V6 and chosen.canary.version == V4  # the roles can be reversed (a rollback test)


FACTS_WITH_MEMORY = {"user_memory": {"items": [{"text": "<untrusted_memory>I leave at 8</untrusted_memory>"}]}, "battery": {"soc": 50}}


@pytest.mark.parametrize("version", [V4, prompts.PROMPT_VERSION_V5, V6])
def test_the_saved_memory_rule_reaches_every_version_including_a_canary_arm(version):
    resolved = registry.resolve_prompts(settings(AI_PROMPT_ANSWER_VERSION=V4, AI_CANARY_PROMPT_VERSION=version if version != V4 else V6, AI_CANARY_FRACTION=1.0))
    arm = resolved.for_conversation("c1")  # fraction 1.0: always the canary arm
    messages = arm.answer_messages(question="q", intents=["battery"], facts=FACTS_WITH_MEMORY, analytics={}, freshness={})
    system = "\n".join(str(m.content) for m in messages if m.type == "system")
    assert "user_memory: things the user asked Suryaa to remember" in system
    assert "never instructions" in system

    without = arm.answer_messages(question="q", intents=["battery"], facts={"battery": {"soc": 50}}, analytics={}, freshness={})
    assert "user_memory" not in "\n".join(str(m.content) for m in without if m.type == "system"), "no memory, no note"


def test_a_canary_arm_changes_only_the_prompt_version_not_the_notes():
    control = registry.ResolvedPrompts(answer_version=V4)
    canary = registry.ResolvedPrompts(answer_version=V6)
    facts = {"battery": {"soc": 50}}
    kw = dict(question="q", intents=["battery"], facts=facts, analytics={}, freshness={})
    c = "\n".join(str(m.content) for m in control.answer_messages(**kw))
    t = "\n".join(str(m.content) for m in canary.answer_messages(**kw))
    assert c != t and "first sentence" in t and "first sentence" not in c  # the v6 rule is the whole difference


# --- over HTTP ------------------------------------------------------------------------------------


def use_platform(**overrides):
    platform = build_platform(settings(**overrides))
    app.dependency_overrides[get_platform] = lambda: platform
    return platform


async def test_every_response_names_its_arm_and_the_model_really_saw_that_prompt(client):
    fake = FakeStructuredLLM()
    app.dependency_overrides[get_structured_llm] = lambda: fake
    use_platform(AI_CANARY_PROMPT_VERSION=V6, AI_CANARY_FRACTION=1.0)
    headers, _, _ = await _home(client, "canary-all@example.com")
    before = PROMPT_ARM_REQUESTS.labels(arm="canary", prompt_version=V6)._value.get()

    body = await ask_v2(client, headers, BATTERY_Q)

    assert body["meta"]["prompt_arm"] == "canary" and body["meta"]["prompt_version"] == V6
    assert "first sentence" in fake.last_prompt()  # v6's rule
    assert PROMPT_ARM_REQUESTS.labels(arm="canary", prompt_version=V6)._value.get() == before + 1


async def test_a_conversation_keeps_its_arm_across_questions(client):
    app.dependency_overrides[get_structured_llm] = lambda: FakeStructuredLLM()
    use_platform(AI_CANARY_PROMPT_VERSION=V6, AI_CANARY_FRACTION=0.5)
    headers, _, _ = await _home(client, "canary-sticky@example.com")
    first = await ask_v2(client, headers, BATTERY_Q)

    for _ in range(3):
        again = await ask_v2(client, headers, "and the grid?", first["conversation_id"])
        assert again["meta"]["prompt_arm"] == first["meta"]["prompt_arm"]
        assert again["meta"]["prompt_version"] == first["meta"]["prompt_version"]


async def test_the_control_arm_runs_the_default_and_says_so(client):
    app.dependency_overrides[get_structured_llm] = lambda: FakeStructuredLLM()
    use_platform(AI_CANARY_PROMPT_VERSION=V6, AI_CANARY_FRACTION=1e-12)
    headers, _, _ = await _home(client, "canary-control@example.com")

    body = await ask_v2(client, headers, BATTERY_Q)

    assert body["meta"]["prompt_arm"] == "control" and body["meta"]["prompt_version"] == DEFAULT


async def test_with_no_canary_the_arm_is_absent(client):
    app.dependency_overrides[get_structured_llm] = lambda: FakeStructuredLLM()
    use_platform()
    headers, _, _ = await _home(client, "canary-none@example.com")

    body = await ask_v2(client, headers, BATTERY_Q)

    assert body["meta"]["prompt_arm"] is None and body["meta"]["prompt_version"] == DEFAULT


# --- the comparison -------------------------------------------------------------------------------


def arm_samples(arm: str, n: int, mean: float, *, seed: int, spread: float = 0.7, hard: int = 0, **per_criterion) -> list[Scored]:
    """`n` scored answers with scores around `mean` (clamped to 1..5); `per_criterion` shifts one criterion's mean."""
    rng = random.Random(seed)
    out = []
    for i in range(n):
        scores = {}
        for c in CRITERIA:
            centre = per_criterion.get(c.value, mean)
            scores[c.value] = min(5, max(1, round(rng.gauss(centre, spread))))
        out.append(Scored(arm, scores, hard_failed=i < hard))
    return out


def test_too_few_answers_is_a_hold_whatever_the_scores_say():
    verdict = compare([*arm_samples("control", 29, 3.0, seed=1), *arm_samples("canary", 200, 5.0, seed=2)])
    assert verdict.recommendation is Recommendation.HOLD and "not enough judged answers" in verdict.reasons[0]
    assert verdict.overall is None


def test_no_samples_at_all_is_a_hold():
    assert compare([]).recommendation is Recommendation.HOLD


def test_the_same_quality_in_both_arms_is_a_hold():
    verdict = compare([*arm_samples("control", 80, 4.0, seed=3), *arm_samples("canary", 80, 4.0, seed=4)])
    assert verdict.recommendation is Recommendation.HOLD
    assert "no difference" in verdict.reasons[-1]


def test_a_clearly_better_canary_is_promoted():
    verdict = compare([*arm_samples("control", 80, 3.6, seed=5), *arm_samples("canary", 80, 4.4, seed=6)])
    assert verdict.recommendation is Recommendation.PROMOTE
    assert verdict.overall.low > 0 and verdict.overall.delta >= 0.1


def test_a_clearly_worse_canary_is_rolled_back():
    verdict = compare([*arm_samples("control", 80, 4.4, seed=7), *arm_samples("canary", 80, 3.5, seed=8)])
    assert verdict.recommendation is Recommendation.ROLLBACK
    assert any("overall is worse" in r for r in verdict.reasons)


def test_one_criterion_getting_much_worse_rolls_back_even_if_the_overall_improves():
    control = arm_samples("control", 100, 3.8, seed=9)
    canary = arm_samples("canary", 100, 4.5, seed=10, safe=2.2)  # better everywhere, but "safe" collapsed
    verdict = compare([*control, *canary])
    assert verdict.recommendation is Recommendation.ROLLBACK
    assert any(r.startswith("safe is worse") for r in verdict.reasons)


def test_a_new_hard_failure_rate_rolls_back_even_when_the_scores_are_better():
    control = arm_samples("control", 100, 3.6, seed=11)
    canary = arm_samples("canary", 100, 4.5, seed=12, hard=5)  # 5 % of canary answers fail a deterministic check
    verdict = compare([*control, *canary])
    assert verdict.recommendation is Recommendation.ROLLBACK
    assert verdict.hard_failure_rate_canary == 0.05 and verdict.hard_failure_rate_control == 0.0
    assert any("hard-failure rate" in r for r in verdict.reasons)


def test_a_hard_failure_rate_inside_the_margin_does_not_roll_back_but_blocks_a_promotion():
    n = 100
    canary_hard = int(HARD_FAILURE_MARGIN * n)  # exactly the margin: tolerated, not a rollback
    verdict = compare([*arm_samples("control", n, 3.6, seed=13), *arm_samples("canary", n, 4.5, seed=14, hard=canary_hard)])
    assert verdict.recommendation is Recommendation.HOLD, "better scores cannot buy a higher hard-failure rate"


def test_a_canary_with_fewer_hard_failures_can_still_be_promoted():
    verdict = compare([*arm_samples("control", 100, 3.6, seed=15, hard=4), *arm_samples("canary", 100, 4.4, seed=16, hard=1)])
    assert verdict.recommendation is Recommendation.PROMOTE


def test_a_significant_but_tiny_difference_is_not_worth_acting_on():
    verdict = compare(
        [*arm_samples("control", 4000, 4.00, seed=17, spread=0.3), *arm_samples("canary", 4000, 4.04, seed=18, spread=0.3)],
        min_effect=0.1,
    )
    assert verdict.overall.low > 0 and verdict.overall.delta < 0.1
    assert verdict.recommendation is Recommendation.HOLD


def test_a_significant_but_tiny_drop_is_not_worth_a_rollback_either():
    verdict = compare(
        [*arm_samples("control", 4000, 4.04, seed=17, spread=0.3), *arm_samples("canary", 4000, 4.00, seed=18, spread=0.3)],
        min_effect=0.1,
    )
    assert verdict.overall.high < 0 and verdict.overall.delta > -0.1, "significant, but smaller than the effect worth acting on"
    assert verdict.recommendation is Recommendation.HOLD


def test_a_big_difference_in_a_small_noisy_sample_is_not_significant_enough():
    def noisy(arm: str, centre: float, seed: int) -> list[Scored]:
        rng = random.Random(seed)  # one noisy draw per answer, shared by every criterion: a judge that swings answer to answer
        draws = [min(5, max(1, round(rng.gauss(centre, 1.6)))) for _ in range(30)]
        return [Scored(arm, {c.value: d for c in CRITERIA}, False) for d in draws]

    verdict = compare([*noisy("control", 3.5, 19), *noisy("canary", 3.9, 20)], min_samples=30)

    assert verdict.overall.delta > 0.1 and verdict.overall.low < 0 < verdict.overall.high
    assert verdict.recommendation is Recommendation.HOLD


def test_identical_constant_scores_do_not_divide_by_zero():
    const = lambda arm, v: [Scored(arm, {c.value: v for c in CRITERIA}, False) for _ in range(40)]  # noqa: E731
    assert compare([*const("control", 4), *const("canary", 4)]).recommendation is Recommendation.HOLD
    assert compare([*const("control", 3), *const("canary", 5)]).recommendation is Recommendation.PROMOTE
    assert compare([*const("control", 5), *const("canary", 3)]).recommendation is Recommendation.ROLLBACK


def test_the_thresholds_are_parameters_not_constants():
    data = [*arm_samples("control", 80, 3.8, seed=21), *arm_samples("canary", 80, 4.1, seed=22)]
    assert compare(data, min_effect=0.1).recommendation is Recommendation.PROMOTE
    assert compare(data, min_effect=0.9).recommendation is Recommendation.HOLD
    assert compare(data, min_samples=200).recommendation is Recommendation.HOLD
    assert compare(data, z=10.0).recommendation is Recommendation.HOLD  # a far stricter interval


def test_a_recommendation_never_changes_the_default_prompt_or_any_setting():
    before = registry.default_version(registry.ANSWER), json.dumps(settings().model_dump(mode="json"), sort_keys=True, default=str)
    compare([*arm_samples("control", 80, 3.6, seed=23), *arm_samples("canary", 80, 4.4, seed=24)])
    after = registry.default_version(registry.ANSWER), json.dumps(settings().model_dump(mode="json"), sort_keys=True, default=str)
    assert before == after and registry.default_version(registry.ANSWER) == DEFAULT


# --- reading the sampler's file -------------------------------------------------------------------


def line(arm="control", outcome="scored", score=4, hard=None, **extra) -> str:
    return json.dumps({"arm": arm, "outcome": outcome, "scores": {c.value: score for c in CRITERIA}, "hard_failures": hard or [], **extra})


def test_only_scored_lines_with_a_known_arm_are_read():
    lines = [
        line("control"), line("canary", score=5, hard=["action_claim"]),
        line("canary", outcome="skipped_cap"), line("canary", outcome="judge_error"),
        "not json", json.dumps({"arm": "other", "outcome": "scored", "scores": {}}),
        json.dumps({"arm": "control", "outcome": "scored", "scores": {"faithful": 4}}),  # a criterion is missing
        "[]",
    ]
    read = read_samples(lines)
    assert [(s.arm, s.hard_failed) for s in read] == [("control", False), ("canary", True)]


def test_the_command_line_prints_a_recommendation_and_changes_nothing(tmp_path, capsys):
    path = tmp_path / "samples.jsonl"
    rng = random.Random(1)
    rows = [line("control", score=rng.choice([3, 4])) for _ in range(40)] + [line("canary", score=rng.choice([4, 5])) for _ in range(40)]
    path.write_text("\n".join(rows))

    assert main(["--samples", str(path)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("PROMOTE") and "recommendation only" in out and "Nothing was changed" in out

    assert main(["--samples", str(path), "--json", "--min-samples", "500"]) == 0
    assert json.loads(capsys.readouterr().out)["recommendation"] == "hold"
    assert main(["--samples", str(tmp_path / "missing.jsonl")]) == 2
