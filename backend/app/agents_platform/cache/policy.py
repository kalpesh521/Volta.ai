"""
What the semantic cache may reuse, as pure functions (no I/O, no graph types beyond the plain contracts).

Two questions, asked at two moments:

* `lookup_skip_reason`: before the answer model is called in `synthesize`. May this request be answered from the cache,
  and may its answer later be stored? Both need the same request shape, so one rule set decides both.
* `store_skip_reason`: when the request has finished. Did the answer that was written survive every gate unchanged?

Each returns a `SkipReason` (also the metric label) or None when the request is eligible. The rules are deliberately
narrow: a false hit is a wrong answer shown with confidence, a miss only costs one model call. Anything not listed as
safe is refused, so a new agent, a new fact field or a new intent is uncacheable until someone decides otherwise.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from enum import StrEnum
from typing import Any

from app.agents_platform.contracts import AgentName, AgentResult, AgentStatus, Plan


class SkipReason(StrEnum):
    DISABLED = "disabled"  # setting or kill switch off (counted where the cache is not even built)
    REGENERATION = "regeneration"  # a second attempt after a failed grounding check: the model must write it
    GUARD = "guard"  # the input was not plainly allowed (grey zone, blocked)
    PERSONAL_DATA = "personal_data"  # the question carried masked personal data: its answer is about that value
    NOT_KNOWLEDGE_ONLY = "not_knowledge_only"  # any plan other than one Knowledge call
    COMMAND = "command"  # a device command offered beside the question
    MEMORY = "memory"  # saved memory was in the prompt: the answer is about what the user told us
    PARTIAL = "partial"  # the knowledge agent degraded (a tool failed): the evidence is incomplete
    LIVE_DATA = "live_data"  # telemetry, live advice or a fact outside the static allow-list
    HAS_NUMBERS = "has_numbers"  # embeddings do not see numbers: "5 kW" and "3 kW" look alike
    NO_EMBEDDING = "no_embedding"  # the embedder gave nothing usable (e.g. a script the local hasher cannot read)
    # store-only reasons
    NO_CANDIDATE = "no_candidate"  # nothing eligible was written by the model in this request
    NOT_MODEL_WRITTEN = "not_model_written"
    FALLBACK = "fallback"  # a deterministic, partial (deadline) or refused answer replaced the model's
    OUTPUT_POLICY = "output_policy"
    UNGROUNDED = "ungrounded"  # grounding off, or a number was not traced to the facts
    FALLBACK_MODEL = "fallback_model"  # the fallback model answered: not the model the key names


# Fact sections a knowledge answer may stand on: the static household profile, the retrieved documents (and the user's
# latest bill) and the stated goal. Everything else (`live_energy`, `battery`, `grid`, `weather`, `today_summary`, ...)
# is live or time-bound, and so is any section added in the future until it is listed here.
STATIC_FACT_SECTIONS: frozenset[str] = frozenset({"household", "knowledge", "preferences"})

# Intents whose answer comes from documents only. Planning, command and energy intents never reach the cache.
CACHEABLE_INTENTS: frozenset[str] = frozenset({"document"})

_DIGIT = re.compile(r"\d")


def lookup_skip_reason(
    *,
    question: str,
    guard: Mapping[str, Any] | None,
    plan: Plan,
    intents: Sequence[str],
    results: Sequence[AgentResult],
    facts: Mapping[str, Any],
    memory_in_prompt: bool,
    offered_command: str | None,
    attempts: int,
) -> SkipReason | None:
    """None when this request may be answered from, and later written to, the cache."""
    if attempts > 0:
        return SkipReason.REGENERATION
    guard = guard or {}
    if guard.get("decision") != "allow" or guard.get("untrusted"):
        return SkipReason.GUARD
    if any(guard.get("pii") or {}):
        return SkipReason.PERSONAL_DATA
    if (
        plan.route != "single"
        or [c.agent for c in plan.calls] != [AgentName.KNOWLEDGE]
        or not intents
        or not set(intents) <= CACHEABLE_INTENTS
    ):
        return SkipReason.NOT_KNOWLEDGE_ONLY
    if offered_command:
        return SkipReason.COMMAND
    if memory_in_prompt:
        return SkipReason.MEMORY
    if len(results) != 1 or results[0].agent is not AgentName.KNOWLEDGE or results[0].status is not AgentStatus.OK:
        return SkipReason.PARTIAL
    result = results[0]
    if (
        result.live_advice
        or result.requires_telemetry
        or (result.freshness or {}).get("data_time")
        or not set(facts) <= STATIC_FACT_SECTIONS
    ):
        return SkipReason.LIVE_DATA
    if mentions_numbers(question):
        return SkipReason.HAS_NUMBERS
    return None


# Words that flip the meaning of an otherwise identical question ("while the inverter is on" / "... is off", "minimum" /
# "maximum"). Embeddings, the local hasher and real models alike, place such minimal pairs very close together, so a
# similarity threshold alone cannot separate them. Two questions that differ by one of these words never share an answer.
CONTRAST_WORDS: frozenset[str] = frozenset(
    "not no never without avoid except on off min max minimum maximum before after increase decrease more less higher "
    "lower high low enable disable enabled disabled charge discharge charging discharging import export importing "
    "exporting day night morning evening summer winter start stop open close up down first last positive negative "
    "input output inside outside indoor outdoor single three buy sell daily monthly yearly annual".split()
)
_WORD = re.compile(r"[a-z]+")


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower().replace("n't", " not").replace("cannot", "can not")))


def contrast_conflict(a: str, b: str) -> bool:
    """True when one question has a meaning-flipping word the other lacks (see `CONTRAST_WORDS`)."""
    return bool((_words(a) ^ _words(b)) & CONTRAST_WORDS)


def mentions_numbers(question: str) -> bool:
    """True when the question holds a digit. Its answer may depend on that number, which embeddings barely see."""
    return bool(_DIGIT.search(question))


def store_skip_reason(
    state: Mapping[str, Any],
    *,
    has_candidate: bool,
    memory_in_prompt: bool,
    fallback_model: str | None = None,
    answer_call_model: str | None = None,
) -> SkipReason | None:
    """
    None when the finished request's answer may be stored.

    `has_candidate` is true only when `lookup_skip_reason` passed and the model then wrote an answer, so every lookup rule
    holds here too. What this adds is the outcome: the model's own answer was the one shown, it passed the output policy
    and the grounding check, the guard did not change its mind in the graph, and no deadline cut the request short.
    """
    if not has_candidate:
        return SkipReason.NO_CANDIDATE
    guard = state.get("guard") or {}
    if guard.get("decision") != "allow" or guard.get("untrusted"):
        return SkipReason.GUARD
    if memory_in_prompt:
        return SkipReason.MEMORY
    if not state.get("llm_used"):
        return SkipReason.NOT_MODEL_WRITTEN
    if state.get("fallback_reason"):
        return SkipReason.FALLBACK
    if state.get("output_violations"):
        return SkipReason.OUTPUT_POLICY
    grounding = state.get("grounding")
    if not grounding or grounding.get("ungrounded"):
        return SkipReason.UNGROUNDED
    if state.get("offered_command"):
        return SkipReason.COMMAND
    if fallback_model and answer_call_model and fallback_model in answer_call_model:
        return SkipReason.FALLBACK_MODEL
    return None
