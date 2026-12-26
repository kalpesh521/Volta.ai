"""
The wording step of the ambient agents (Recommender and Reporter).

Every number in a recommendation or a report comes from an engine (forecast, optimizer, tariff, history
aggregates). The deterministic text built from those numbers is always correct and always available. A model may
only *polish the wording*, and its text is used only if all of these hold, otherwise the deterministic text is kept:

* every number it writes passes the grounding checker (`modules/assistant/domain/grounding.py`) against the item's
  facts, which is the same check the chat answer gets;
* it does not claim to have changed a device or give unsafe electrical advice (`guardrails/output_guard.py`);
* it is not empty, not longer than the limit, and contains no markup.

`Narrator` is the seam. `DeterministicNarrator` is the default; `LlmNarrator` is the synchronous implementation: one
call per household per day (one structured call polishes all of that home's items) or one per report, through the
existing gated structured LLM port. A provider batch API (about half the price, results in hours) plugs in behind the
same protocol; it is not built (tracker 4.4a).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.core.text import plain_dashes
from app.agents_platform.guardrails.output_guard import check_answer
from app.ai.config import AISettings, LLMRole
from app.ai.llm.gateway import StructuredLLM
from app.core.metrics import AMBIENT_NARRATION
from app.modules.assistant.domain.grounding import check_grounding

logger = logging.getLogger("volta.ambient.narration")

MAX_POLISHED_CHARS = 600
_MARKUP = re.compile(r"[<>]|&\w+;|\x00|[\x01-\x08\x0b\x0c\x0e-\x1f]")
_PER_CALL_TIMEOUT_SECONDS = 30.0

_SYSTEM = (
    "You rewrite short energy notes for a household in plain, friendly English. "
    "Rules: do not add, change, round differently or calculate any number; use only numbers that appear in the item's "
    "facts or text; do not say you switched, scheduled or changed any device; do not add advice that is not in the "
    "item; keep each item under {limit} characters; no markup, no emoji. "
    "Return every item once, with the same key."
)


class NarrationSource(StrEnum):
    DETERMINISTIC = "deterministic"
    LLM = "llm"


@dataclass(frozen=True)
class NarrationItem:
    """One text to say. `facts` holds every number the polished version may quote."""

    key: str
    text: str
    facts: Mapping[str, Any]


@dataclass(frozen=True)
class NarratedText:
    key: str
    text: str
    source: NarrationSource
    reason: str | None = None  # why the deterministic text was kept, when it was


@dataclass(frozen=True)
class NarrationOutcome:
    items: tuple[NarratedText, ...]
    llm_calls: int = 0
    total_tokens: int = 0

    def get(self, key: str) -> NarratedText:
        for item in self.items:
            if item.key == key:
                return item
        raise KeyError(key)


class Narrator(Protocol):
    async def narrate(self, items: Sequence[NarrationItem], *, purpose: str) -> NarrationOutcome:
        """Return one `NarratedText` per item, in order. Must never raise for a model problem."""
        ...


class DeterministicNarrator:
    async def narrate(self, items: Sequence[NarrationItem], *, purpose: str) -> NarrationOutcome:
        _count(purpose, NarrationSource.DETERMINISTIC.value, len(items))
        return NarrationOutcome(tuple(NarratedText(i.key, i.text, NarrationSource.DETERMINISTIC) for i in items))


class CallBudget:
    """A hard cap on model calls over a worker pass or a reporter run. Shared by every narration in that run."""

    def __init__(self, max_calls: int) -> None:
        self._remaining = max(0, max_calls)

    def take(self) -> bool:
        if self._remaining <= 0:
            return False
        self._remaining -= 1
        return True

    @property
    def remaining(self) -> int:
        return self._remaining


class PolishedText(BaseModel):
    key: str = Field(max_length=64)
    text: str = Field(max_length=MAX_POLISHED_CHARS * 2)


class PolishedTexts(BaseModel):
    items: list[PolishedText] = Field(default_factory=list, max_length=20)


def validate_polished(text: str, item: NarrationItem, *, limit: int = MAX_POLISHED_CHARS) -> str | None:
    """None when `text` may replace the deterministic wording, otherwise the reason it may not."""
    cleaned = text.strip()
    if not cleaned:
        return "empty"
    if len(cleaned) > limit:
        return "too_long"
    if _MARKUP.search(cleaned):
        return "markup"
    if check_answer({"observation": cleaned}):
        return "policy"
    if not check_grounding({"observation": cleaned}, facts=[item.facts, item.text]).ok:
        return "ungrounded"
    return None


class LlmNarrator:
    """
    Polishes all of one household's (or one report's) items with a single structured call.

    The model can only make things better, never worse: any failure (model off, a call cap, a provider error, an
    item that fails validation) leaves that item's deterministic text in place.
    """

    def __init__(
        self,
        llm: StructuredLLM,
        *,
        budget: CallBudget | None = None,
        timeout_seconds: float = _PER_CALL_TIMEOUT_SECONDS,
        max_chars: int = MAX_POLISHED_CHARS,
    ) -> None:
        self._llm = llm
        self._budget = budget
        self._timeout = timeout_seconds
        self._max_chars = max_chars

    async def narrate(self, items: Sequence[NarrationItem], *, purpose: str) -> NarrationOutcome:
        if not items:
            return NarrationOutcome(())
        if not self._llm.is_available(LLMRole.ANSWER):
            return self._fallback(items, purpose, "model_unavailable", "llm_failed")
        if self._budget is not None and not self._budget.take():
            return self._fallback(items, purpose, "call_cap_reached", "llm_capped")
        payload = [{"key": i.key, "text": i.text, "facts": dict(i.facts)} for i in items]
        messages = [
            SystemMessage(content=_SYSTEM.format(limit=self._max_chars)),
            HumanMessage(content=json.dumps({"items": payload}, default=str, separators=(",", ":"))),
        ]
        try:
            result = await asyncio.wait_for(
                self._llm.ainvoke(LLMRole.ANSWER, PolishedTexts, messages), timeout=self._timeout
            )
        except Exception as exc:  # noqa: BLE001 - any model problem leaves the deterministic text; never fail a run for wording
            logger.warning("ambient narration call failed purpose=%s error=%s", purpose, type(exc).__name__)
            return self._fallback(items, purpose, f"call_failed:{type(exc).__name__}", "llm_failed")

        polished = {p.key: p.text for p in result.output.items}
        narrated: list[NarratedText] = []
        for item in items:
            candidate = polished.get(item.key)
            reason = "not_returned" if candidate is None else validate_polished(candidate, item, limit=self._max_chars)
            if reason is None:
                narrated.append(NarratedText(item.key, plain_dashes(str(candidate).strip()), NarrationSource.LLM))
                _count(purpose, "llm", 1)
            else:
                narrated.append(NarratedText(item.key, item.text, NarrationSource.DETERMINISTIC, reason))
                _count(purpose, "llm_rejected", 1)
        return NarrationOutcome(tuple(narrated), llm_calls=1, total_tokens=result.usage.total_tokens)

    @staticmethod
    def _fallback(items: Sequence[NarrationItem], purpose: str, reason: str, metric: str) -> NarrationOutcome:
        _count(purpose, metric, len(items))
        return NarrationOutcome(
            tuple(NarratedText(i.key, i.text, NarrationSource.DETERMINISTIC, reason) for i in items)
        )


def _count(purpose: str, source: str, n: int) -> None:
    if n:
        AMBIENT_NARRATION.labels(job=purpose, source=source).inc(n)


def narrator_from_settings(
    settings: AISettings, *, llm: StructuredLLM | None = None, budget: CallBudget | None = None
) -> Narrator:
    """Deterministic unless `AI_AMBIENT_LLM_ENABLED`. When enabled the model is still optional: see `LlmNarrator`."""
    if not settings.AI_AMBIENT_LLM_ENABLED:
        return DeterministicNarrator()
    if llm is None:
        from app.modules.assistant.deps import get_structured_llm

        llm = get_structured_llm()
    return LlmNarrator(llm, budget=budget or CallBudget(settings.AI_AMBIENT_LLM_MAX_CALLS_PER_RUN))
