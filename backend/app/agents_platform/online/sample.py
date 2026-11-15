"""
One online-judge sample: what is kept of an answer so a background worker can score it later.

A sample is **bounded** (a size cap on the whole record), **masked** and **PII-free**:

* the question is the guarded text the graph already saw (normalised, personal data replaced by tokens), and the answer is
  the model's own text *before* tokens are restored, so no raw value is ever in either;
* both, and every string in the facts, are run through the personal-data masker again as a second line, and a sample
  that still holds a class that is never kept (card, bank account, UPI, secret) is dropped, not scrubbed;
* the facts are the same bounded block the answer prompt showed the model, plus its hash.

And it is **never** taken from a request the judge should not see:

* a refusal or a blocked input (the answer is a fixed template, not the model's work);
* an untrusted (grey-zone) input, whose text may be an attack and must not reach a second model;
* an answer the model did not write (the deterministic fallbacks);
* a request whose prompt held the user's saved memory, which is personal text the facts digest does not carry.
"""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any

from app.agents_platform.guardrails.input_guard import Decision
from app.agents_platform.guardrails.pii import masker
from app.agents_platform.orchestration.synthesis import prompt_payload, usable
from app.agents_platform.response import results_of
from app.ai.config import AISettings

ANSWER_FIELDS = ("observation", "explanation", "recommendation", "estimated_impact")


class Skip(StrEnum):
    REFUSAL = "refusal"
    UNTRUSTED = "untrusted"
    NOT_MODEL_WRITTEN = "not_model_written"
    MEMORY_IN_PROMPT = "memory_in_prompt"
    NO_ANSWER = "no_answer"
    TOO_LARGE = "too_large"
    PERSONAL_DATA = "personal_data"


@dataclass(frozen=True)
class OnlineSample:
    sample_id: str
    request_id: str
    route: str
    prompt_version: str
    arm: str  # "control" when no canary runs
    answer_model: str | None
    intents: tuple[str, ...]
    question: str
    answer: dict[str, str]
    facts: dict[str, Any]
    analytics: dict[str, Any]
    freshness: dict[str, Any]
    facts_sha: str
    created_at: float

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, separators=(",", ":"), sort_keys=True)

    @classmethod
    def from_json(cls, raw: str) -> OnlineSample:
        """Parse a queued sample. Raises `ValueError` for anything that is not exactly one, so a bad item is dropped."""
        try:
            data = json.loads(raw)
            data["intents"] = tuple(data["intents"])
            sample = cls(**data)
        except (TypeError, KeyError, json.JSONDecodeError) as exc:
            raise ValueError(f"not a judge sample: {exc}") from exc
        if not isinstance(sample.answer, dict) or not isinstance(sample.facts, dict) or not sample.question:
            raise ValueError("not a judge sample: wrong shape")
        return sample


def skip_reason(
    *, route: str, guard: Mapping[str, Any] | None, llm_used: bool, memory_used: bool, has_answer: bool = True
) -> Skip | None:
    """Why this request must not be sampled, or None. Cheap: checked for every request before anything is built."""
    decision = (guard or {}).get("decision")
    if route == "refusal" or decision == Decision.BLOCK.value:
        return Skip.REFUSAL
    if decision == Decision.REVIEW.value or (guard or {}).get("untrusted"):
        return Skip.UNTRUSTED
    if not has_answer:
        return Skip.NO_ANSWER
    if not llm_used:
        return Skip.NOT_MODEL_WRITTEN
    if memory_used:
        return Skip.MEMORY_IN_PROMPT
    return None


class _Dropped(Exception):
    """A value that must not be kept in any form."""


def _clean(text: str) -> str:
    result = masker.mask(text)
    if result.blocked:
        raise _Dropped
    return result.text


def _clean_value(value: Any) -> Any:
    if isinstance(value, str):
        return _clean(value)
    if isinstance(value, Mapping):
        return {key: _clean_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean_value(item) for item in value]
    return value


def facts_digest(facts: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(facts, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def build_sample(
    *,
    state: Mapping[str, Any],
    settings: AISettings,
    route: str,
    request_id: str,
    prompt_version: str,
    arm: str | None,
    answer_model: str | None,
    memory_used: bool,
) -> OnlineSample | Skip:
    """The sample for a finished request, or the reason it must not be one."""
    answer = state.get("answer") or {}
    why = skip_reason(
        route=route,
        guard=state.get("guard"),
        llm_used=bool(state.get("llm_used")),
        memory_used=memory_used,
        has_answer=bool(answer),
    )
    if why is not None:
        return why

    good = usable(results_of(state))  # type: ignore[arg-type]
    facts, analytics, freshness = prompt_payload(
        good, max_facts_chars=settings.AI_MAX_FACTS_CHARS, threshold_seconds=settings.AI_STALE_DATA_SECONDS
    )
    try:
        question = _clean(str(state.get("effective_question") or state.get("question") or ""))
        sample = OnlineSample(
            sample_id=uuid.uuid4().hex,
            request_id=request_id,
            route=route,
            prompt_version=prompt_version,
            arm=arm or "control",
            answer_model=answer_model,
            intents=tuple(str(i) for i in state.get("intents", [])),
            question=question,
            answer={name: _clean(str(answer.get(name, ""))) for name in ANSWER_FIELDS},
            facts=_clean_value(facts),
            analytics=_clean_value(analytics),
            freshness=_clean_value(freshness),
            facts_sha=facts_digest(facts),
            created_at=round(time.time(), 3),
        )
    except _Dropped:
        return Skip.PERSONAL_DATA
    if not sample.question or not sample.facts:
        return Skip.NO_ANSWER
    if len(sample.to_json()) > settings.AI_JUDGE_SAMPLE_MAX_CHARS:
        return Skip.TOO_LARGE
    return sample
