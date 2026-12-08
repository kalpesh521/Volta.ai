"""
The shape an answer takes, decided by code from what was asked, never by the model.

    chat      a greeting, thanks or a refusal: the summary alone
    fact      "what is / how much": the summary, optionally a line of detail
    advice    "should I / is it a good time": the summary, why, what to do, and an impact only when a real number exists
    plan      "how should I plan / which first / what order": a ranked or timed plan
    action    a device action, a saved fact or a drafted rule: the summary and the confirmation card
    document  manuals, policies, bills: the summary and its sources

The model is told the format (see `prompts.answer_guidance`) so it leaves the sections a format does not use empty;
the client renders by `format`, so a format with nothing to recommend never shows an empty "Recommendation" box.
Shared by the v1 graph and the v2 supervisor. Pure, no I/O.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Literal

AnswerFormat = Literal["chat", "fact", "advice", "plan", "action", "document"]
ANSWER_FORMATS: tuple[AnswerFormat, ...] = ("chat", "fact", "advice", "plan", "action", "document")
# A stored answer from before formats existed was always the four sections.
LEGACY_FORMAT: AnswerFormat = "advice"

# Fallback reasons whose wording is a fixed reply (small talk, off-topic, a guardrail refusal). Kept as strings so this
# module does not depend on the v2 guardrails package.
_CHAT_REASONS = frozenset(
    {
        "small_talk",
        "out_of_scope",
        "input_blocked",
        "sensitive_data",
        "input_unverified",
        "feature_disabled",
        "plan_required",
    }
)
_ACTION_INTENTS = frozenset({"device_control", "remember", "automation_rule"})
_PLAN_INTENTS = frozenset({"optimize", "forecast"})
_ADVICE_INTENTS = frozenset({"appliance_timing", "bill_estimate", "full_overview"})
_DOCUMENT_INTENTS = frozenset({"document"})

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_MAX_DERIVED_SENTENCES = 2


def format_for(
    intents: Sequence[str],
    *,
    fallback_reason: str | None = None,
    route: str | None = None,
    has_proposal: bool = False,
) -> AnswerFormat:
    """The format for an answer to these intents (primary first)."""
    if route in ("direct", "refusal") or fallback_reason in _CHAT_REASONS:
        return "chat"
    primary = intents[0] if intents else ""
    if has_proposal or primary in _ACTION_INTENTS:
        return "action"
    if primary in _DOCUMENT_INTENTS:
        return "document"
    if primary in _PLAN_INTENTS:
        return "plan"
    if primary in _ADVICE_INTENTS:
        return "advice"
    return "fact"


def derive_summary(answer: dict[str, object]) -> str:
    """
    A summary for an answer that has none (a deterministic draft, or one written before `summary` existed): the first
    sentences of its observation, else of the first non-empty field. Never invents wording, so grounding still holds.
    """
    for name in ("observation", "recommendation", "explanation", "estimated_impact"):
        text = str(answer.get(name) or "").strip()
        if text:
            return " ".join(_SENTENCE_END.split(text)[:_MAX_DERIVED_SENTENCES])
    return ""
