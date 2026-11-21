"""
Compound questions the system answers only half of today (tracker 3.10a, 3.10b), written as the behaviour we want.

Each test is `xfail(strict=True)`: it documents the gap and runs in CI, and the moment the gap is fixed it XPASSes, which strict mode
turns into a failure, so whoever fixes it must move the case into `trajectories.jsonl` (and delete the test here). Found while
growing the compound dataset (B5): the unwanted result is a *silent* partial answer, the user is never told a clause was ignored.
"""
from __future__ import annotations

import json

import pytest

from app.agents_platform.evals.cases import parse_trajectories
from app.agents_platform.evals.runner import evaluate_case


async def answers_every_clause(question: str, agents: list[str]) -> bool:
    turn = {"question": question, "agents": sorted(agents), "route": "multi" if len(agents) > 1 else "single"}
    case = parse_trajectories([json.dumps({"id": "gap", "tags": ["gap"], "turns": [turn]})])[0]
    return (await evaluate_case(case)).turns[0].passed


# 3.10a: "should I run the washing machine now" is an absorbing intent (domain/intents.py `_ABSORBING_INTENTS`): once it matches, every
# other clause of the question is dropped, and the planning agents are not consulted for it at all (planning_intents `_PROTECTED`).
@pytest.mark.xfail(strict=True, reason="3.10a: an appliance-timing clause swallows the rest of the question")
@pytest.mark.parametrize(
    ("second_clause", "agent"),
    [
        ("what does fault code E04 mean", "knowledge"),
        ("what does my warranty say about the inverter", "knowledge"),
        ("explain net metering", "knowledge"),
        ("forecast my solar for tomorrow", "forecast"),
        ("optimize my battery usage", "optimizer"),
        ("estimate my bill next month", "bill_tariff"),
    ],
)
async def test_an_appliance_timing_clause_does_not_swallow_the_other_clause(second_clause, agent):
    question = f"Should I run the washing machine now and {second_clause}?"
    assert await answers_every_clause(question, ["energy_insight", agent])


# 3.10b: two-part detection is English only (`_TWO_PART` in planning_intents.py), so the Hinglish "aur" joins nothing.
@pytest.mark.xfail(strict=True, reason="3.10b: 'aur' (and) is not recognised as a second clause")
async def test_a_hinglish_two_part_question_keeps_the_live_half():
    assert await answers_every_clause("Battery kyun discharge ho rahi hai aur kal ka solar forecast batao", ["energy_insight", "forecast"])
