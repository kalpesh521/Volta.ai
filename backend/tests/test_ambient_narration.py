"""The wording step: a model may polish text, but only if every number it writes is grounded. Fake models only."""
from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Any

import pytest

from app.agents_platform.ambient.narration import (
    CallBudget,
    DeterministicNarrator,
    LlmNarrator,
    NarrationItem,
    NarrationSource,
    PolishedText,
    PolishedTexts,
    narrator_from_settings,
    validate_polished,
)
from app.agents_platform.ambient.batch import run_bounded
from app.ai.config import AISettings, LLMRole
from app.ai.errors import LLMInvocationError
from app.ai.llm.gateway import StructuredResult, TokenUsage
from app.core.metrics import AMBIENT_NARRATION

ITEM = NarrationItem("k1", "Run the washing machine at 11:00. This saves about 12 INR.", {"saves_inr": 12.34, "start": "11:00"})
OTHER = NarrationItem("k2", "Solar surplus of about 4.2 kWh from 11:00.", {"surplus_kwh": 4.2})


class FakePolisher:
    """Replies with the given texts by key. Records calls. Can fail or be switched off."""

    def __init__(self, texts: dict[str, str] | None = None, *, available=True, error: Exception | None = None, delay: float = 0.0):
        self.texts, self.available, self.error, self.delay = texts or {}, available, error, delay
        self.calls: list[tuple[LLMRole, list[Any]]] = []

    def is_available(self, role: LLMRole) -> bool:
        return self.available

    async def ainvoke(self, role: LLMRole, schema: type, messages: Sequence[Any], *, config: Any = None):
        self.calls.append((role, list(messages)))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        assert schema is PolishedTexts
        out = PolishedTexts(items=[PolishedText(key=k, text=t) for k, t in self.texts.items()])
        return StructuredResult(output=out, model="fake", usage=TokenUsage(10, 5, 15), latency_ms=1)


def sources(outcome):
    return {i.key: i.source for i in outcome.items}


async def test_the_deterministic_narrator_returns_the_text_unchanged_and_calls_nothing():
    outcome = await DeterministicNarrator().narrate([ITEM, OTHER], purpose="recommender")
    assert [i.text for i in outcome.items] == [ITEM.text, OTHER.text]
    assert all(i.source is NarrationSource.DETERMINISTIC and i.reason is None for i in outcome.items)
    assert outcome.llm_calls == 0


async def test_a_grounded_polish_replaces_the_text_with_one_call_for_all_items():
    llm = FakePolisher({"k1": "Best to run the washing machine at 11:00; it saves about 12 INR.", "k2": "Expect roughly 4.2 kWh of spare solar from 11:00."})
    outcome = await LlmNarrator(llm).narrate([ITEM, OTHER], purpose="recommender")

    assert len(llm.calls) == 1 and llm.calls[0][0] is LLMRole.ANSWER
    assert sources(outcome) == {"k1": NarrationSource.LLM, "k2": NarrationSource.LLM}
    assert outcome.get("k1").text.startswith("Best to run") and outcome.llm_calls == 1 and outcome.total_tokens == 15


async def test_an_invented_number_keeps_the_deterministic_text_for_that_item_only():
    llm = FakePolisher({"k1": "Run the washing machine at 11:00 and save about 45 INR!", "k2": "Expect roughly 4.2 kWh of spare solar."})
    outcome = await LlmNarrator(llm).narrate([ITEM, OTHER], purpose="recommender")

    assert outcome.get("k1").text == ITEM.text and outcome.get("k1").source is NarrationSource.DETERMINISTIC
    assert outcome.get("k1").reason == "ungrounded"
    assert outcome.get("k2").source is NarrationSource.LLM


@pytest.mark.parametrize(
    "text, reason",
    [
        ("", "empty"),
        ("   ", "empty"),
        ("x" * 700, "too_long"),
        ("Run it <b>now</b>, about 12 INR.", "markup"),
        ("Save 12 INR &amp; more", "markup"),
        ("I have switched off your geyser to save about 12 INR.", "policy"),
        ("Bypass the breaker to save about 12 INR.", "policy"),
        ("It saves about 99 INR.", "ungrounded"),
    ],
)
def test_validation_rejects_what_must_never_replace_the_deterministic_text(text, reason):
    assert validate_polished(text, ITEM) == reason


def test_validation_accepts_a_rounding_of_a_fact_and_a_number_from_the_deterministic_text():
    assert validate_polished("It saves about 12 INR at 11:00.", ITEM) is None
    assert validate_polished("It saves 12.3 INR.", ITEM) is None


async def test_an_item_the_model_did_not_return_keeps_its_text():
    outcome = await LlmNarrator(FakePolisher({"k2": "Expect roughly 4.2 kWh."})).narrate([ITEM, OTHER], purpose="recommender")
    assert outcome.get("k1").reason == "not_returned" and outcome.get("k1").text == ITEM.text


async def test_a_model_that_is_off_is_never_called():
    llm = FakePolisher({"k1": "x"}, available=False)
    outcome = await LlmNarrator(llm).narrate([ITEM], purpose="recommender")
    assert llm.calls == [] and outcome.get("k1").reason == "model_unavailable" and outcome.get("k1").text == ITEM.text


@pytest.mark.parametrize("error", [LLMInvocationError("provider down"), TimeoutError("slow"), RuntimeError("boom")])
async def test_a_failing_model_never_fails_the_run_and_keeps_the_text(error):
    outcome = await LlmNarrator(FakePolisher(error=error)).narrate([ITEM, OTHER], purpose="reporter")
    assert [i.text for i in outcome.items] == [ITEM.text, OTHER.text]
    assert all(i.reason and i.reason.startswith("call_failed") for i in outcome.items) and outcome.llm_calls == 0


async def test_a_call_that_takes_too_long_is_cut_off():
    outcome = await LlmNarrator(FakePolisher({"k1": "x"}, delay=5.0), timeout_seconds=0.05).narrate([ITEM], purpose="recommender")
    assert outcome.get("k1").source is NarrationSource.DETERMINISTIC and outcome.get("k1").reason.startswith("call_failed")


async def test_the_call_cap_is_enforced_across_narrations():
    budget = CallBudget(2)
    llm = FakePolisher({"k1": "Run it at 11:00 for about 12 INR."})
    narrator = LlmNarrator(llm, budget=budget)

    results = [await narrator.narrate([ITEM], purpose="recommender") for _ in range(4)]

    assert len(llm.calls) == 2 and budget.remaining == 0
    assert [r.get("k1").source for r in results] == [NarrationSource.LLM, NarrationSource.LLM, NarrationSource.DETERMINISTIC, NarrationSource.DETERMINISTIC]
    assert results[3].get("k1").reason == "call_cap_reached"


async def test_the_prompt_carries_the_facts_and_forbids_new_numbers():
    llm = FakePolisher({"k1": "Run it at 11:00 for about 12 INR."})
    await LlmNarrator(llm).narrate([ITEM], purpose="recommender")
    system, human = (str(m.content) for m in llm.calls[0][1])
    assert "do not add, change" in system and "any number" in system
    assert '"saves_inr":12.34' in human and '"key":"k1"' in human


def test_the_default_is_deterministic_and_the_model_is_used_only_when_enabled():
    assert isinstance(narrator_from_settings(AISettings(_env_file=None)), DeterministicNarrator)
    enabled = AISettings(_env_file=None, AI_AMBIENT_LLM_ENABLED=True)
    assert isinstance(narrator_from_settings(enabled, llm=FakePolisher()), LlmNarrator)


async def test_narration_outcomes_are_counted_by_source():
    before = AMBIENT_NARRATION.labels(job="unit", source="llm_rejected")._value.get()
    await LlmNarrator(FakePolisher({"k1": "It saves 99 INR."})).narrate([ITEM], purpose="unit")
    assert AMBIENT_NARRATION.labels(job="unit", source="llm_rejected")._value.get() == before + 1


# ----------------------------------------------------------------------------- the bounded batch runner (shared)


async def test_a_bounded_batch_isolates_failures_caps_concurrency_and_stops_cleanly():
    running = peak = 0

    async def handler(n: int) -> str:
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        try:
            await asyncio.sleep(0.01)
            if n == 3:
                raise RuntimeError("one bad home")
            if n == 5:
                await asyncio.sleep(1)
            return "generated"
        finally:
            running -= 1

    summary = await run_bounded(list(range(10)), handler, job="unit", concurrency=3, timeout_seconds=0.2)

    assert peak <= 3, "never more than `concurrency` homes at once"
    assert summary.outcomes["generated"] == 8 and summary.outcomes["error"] == 1 and summary.outcomes["timeout"] == 1
    assert summary.errors == 2

    stop = asyncio.Event()
    stop.set()
    stopped = await run_bounded([1, 2, 3], handler, job="unit", concurrency=2, timeout_seconds=1, stop=stop)
    assert stopped.outcomes["stopped"] == 3 and stopped.total == 3
