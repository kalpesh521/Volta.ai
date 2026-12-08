"""
The cache as one request sees it: built by the service, carried in the graph's runtime context, read back at the end.

    synthesize ── lookup() ──┬── hit  → the cached answer goes through the output gate and finalize like a fresh one
                             └── miss → the model writes; record() keeps that answer as the candidate
    service._finish ── commit(final state) → stores the candidate only if it survived every gate unchanged

It is request-scoped context, never graph state, so nothing about the cache is written to a checkpoint, and it lives
only as long as the request. One instance must never serve two requests.
"""
from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.agents_platform.cache.keys import CacheScope, evidence_fingerprint, script_of
from app.agents_platform.cache.policy import SkipReason, lookup_skip_reason, store_skip_reason
from app.agents_platform.cache.service import CacheHit, SemanticCache
from app.agents_platform.contracts import AgentResult, Plan
from app.agents_platform.guardrails.pii.detectors import detect
from app.core.metrics import SEMANTIC_CACHE_LOOKUPS, SEMANTIC_CACHE_TOKENS_SAVED, SEMANTIC_CACHE_WRITES
from app.modules.assistant.domain.answers import ANSWER_TEXT_FIELDS

logger = logging.getLogger("volta.agents.cache")

_ANSWER_FIELDS = ANSWER_TEXT_FIELDS  # summary included; an entry stored before summaries existed gets one at finalize
# A guard token (<EMAIL_1>) or a restored placeholder ([hidden email]) in an answer belongs to the request that wrote it.
_PLACEHOLDER = re.compile(r"<[A-Z]+(?:_[A-Z]+)*_\d{1,3}>|\[hidden |\[removed\]")


@dataclass(frozen=True)
class _Pending:
    """What a lookup computed, kept so a miss can be stored under exactly the same key."""

    scope: CacheScope
    question: str
    vector: list[float]


class RequestCache:
    def __init__(
        self,
        cache: SemanticCache,
        *,
        user_id: uuid.UUID,
        prompt_version: str,
        answer_model: str,
        fallback_model: str | None = None,
    ) -> None:
        self._cache = cache
        self._user_id = user_id
        self._prompt_version = prompt_version
        self._answer_model = answer_model
        self._fallback_model = fallback_model if fallback_model and fallback_model != answer_model else None
        self._pending: _Pending | None = None
        self._candidate: tuple[dict[str, str], Mapping[str, Any]] | None = None
        self.hit: CacheHit | None = None
        self.skipped: SkipReason | None = None

    async def lookup(
        self,
        *,
        state: Mapping[str, Any],
        results: Sequence[AgentResult],
        facts: Mapping[str, Any],
        analytics: Mapping[str, Any],
        freshness: Mapping[str, Any],
        memory_in_prompt: bool,
    ) -> dict[str, str] | None:
        """The cached answer for this request, or None (ineligible or a miss). Never raises."""
        try:
            return await self._lookup(state, results, facts, analytics, freshness, memory_in_prompt)
        except Exception:  # noqa: BLE001 - fail open: the request continues to the model
            logger.exception("semantic cache lookup failed; continuing without it")
            SEMANTIC_CACHE_LOOKUPS.labels(outcome="error", reason="unexpected").inc()
            return None

    async def _lookup(self, state, results, facts, analytics, freshness, memory_in_prompt) -> dict[str, str] | None:
        question = state.get("effective_question") or state.get("question") or ""
        intents = list(state.get("intents") or [])
        why = lookup_skip_reason(
            question=question,
            guard=state.get("guard"),
            plan=Plan.model_validate(state.get("plan") or {}),
            intents=intents,
            results=results,
            facts=facts,
            memory_in_prompt=memory_in_prompt,
            offered_command=state.get("offered_command"),
            attempts=int(state.get("attempts") or 0),
        )
        if why is not None:
            self.skipped = why
            if why is not SkipReason.REGENERATION:  # a regeneration was already counted on its first attempt
                SEMANTIC_CACHE_LOOKUPS.labels(outcome="skip", reason=why.value).inc()
            return None
        vector = await self._cache.embed(question)
        if vector is None:
            self.skipped = SkipReason.NO_EMBEDDING
            SEMANTIC_CACHE_LOOKUPS.labels(outcome="skip", reason=SkipReason.NO_EMBEDDING.value).inc()
            return None
        scope = CacheScope(
            user_id=self._user_id,
            evidence=evidence_fingerprint(intents=intents, facts=facts, analytics=analytics, freshness=freshness),
            prompt_version=self._prompt_version,
            answer_model=self._answer_model,
            embedding_model=self._cache.embedding_model,
            script=script_of(question),
        )
        self._pending = _Pending(scope=scope, question=question, vector=vector)
        hit = await self._cache.find(self._user_id, scope.digest(), vector, question)
        if hit is None:
            return None
        self.hit = hit
        SEMANTIC_CACHE_TOKENS_SAVED.inc(hit.entry.tokens)
        return dict(hit.entry.answer)

    def record(self, answer: Mapping[str, Any], call: Mapping[str, Any]) -> None:
        """The model just wrote `answer` (with the call record `call`). Kept only when the lookup found the request eligible."""
        if self._pending is not None:
            self._candidate = ({k: str(answer.get(k, "")) for k in _ANSWER_FIELDS}, dict(call))

    async def commit(self, state: Mapping[str, Any], *, memory_in_prompt: bool) -> SkipReason | None:
        """Store the candidate if the finished request allows it. Returns why not, or None when stored. Never raises."""
        try:
            return await self._commit(state, memory_in_prompt)
        except Exception:  # noqa: BLE001 - fail open
            logger.exception("semantic cache write failed")
            SEMANTIC_CACHE_WRITES.labels(outcome="error", reason="unexpected").inc()
            return None

    async def _commit(self, state: Mapping[str, Any], memory_in_prompt: bool) -> SkipReason | None:
        if self.hit is not None and self._candidate is None:
            return None  # served from the cache: nothing new to store, and not counted as a skipped write
        candidate, pending = self._candidate, self._pending
        why = store_skip_reason(
            state,
            has_candidate=candidate is not None and pending is not None,
            memory_in_prompt=memory_in_prompt,
            fallback_model=self._fallback_model,
            answer_call_model=str(candidate[1].get("model", "")) if candidate else None,
        )
        if why is None and candidate is not None and self._unsafe_text(candidate[0]):
            why = SkipReason.PERSONAL_DATA
        if why is not None:
            if why is not SkipReason.NO_CANDIDATE:  # an ineligible request was already counted at lookup
                SEMANTIC_CACHE_WRITES.labels(outcome="skipped", reason=why.value).inc()
            return why
        assert candidate is not None and pending is not None
        answer, call = candidate
        await self._cache.save(
            self._user_id,
            pending.scope.digest(),
            question=pending.question,
            vector=pending.vector,
            answer=answer,
            model=str(call.get("model", self._answer_model)),
            tokens=int(call.get("total_tokens", 0)),
        )
        return None

    @staticmethod
    def _unsafe_text(answer: Mapping[str, str]) -> bool:
        """Personal data of any class, or a placeholder tied to another request: never stored, even for the same user."""
        return any(_PLACEHOLDER.search(text) or detect(text) for text in answer.values())

    def meta(self) -> dict[str, Any] | None:
        """For the response's `meta.cache`: present only on a hit."""
        if self.hit is None:
            return None
        entry = self.hit.entry
        return {
            "hit": True,
            "similarity": round(self.hit.similarity, 4),
            "model": entry.model,
            "tokens_saved": entry.tokens,
        }
