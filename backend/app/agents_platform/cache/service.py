"""
The process-wide semantic cache: an embedder, a store and a threshold, with every failure turned into a miss.

A cache outage, a slow embedder or a corrupt entry must never fail or slow down a request beyond one skipped
optimisation, so `find` and `save` catch everything and count it (`outcome="error"`). Erasure is the exception: it
raises, because an account deletion that silently kept data must be visible to the caller.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from app.agents_platform.cache.policy import contrast_conflict
from app.agents_platform.cache.similarity import cosine, norm
from app.agents_platform.cache.store import CacheEntry, SemanticCacheStore
from app.core.metrics import SEMANTIC_CACHE_LOOKUPS, SEMANTIC_CACHE_WRITES
from app.modules.knowledge.embeddings import Embedder

logger = logging.getLogger("volta.agents.cache")

# A lookup that takes longer than this is abandoned as a miss: the cache exists to save time and money, not to add latency.
LOOKUP_TIMEOUT_SECONDS = 1.5


@dataclass(frozen=True)
class CacheHit:
    entry: CacheEntry
    similarity: float


class SemanticCache:
    def __init__(
        self,
        store: SemanticCacheStore,
        embedder: Embedder,
        *,
        threshold: float,
        clock: Callable[[], float] = time.time,
        lookup_timeout_seconds: float = LOOKUP_TIMEOUT_SECONDS,
    ) -> None:
        self._store = store
        self._embedder = embedder
        self._threshold = threshold
        self._clock = clock
        self._timeout = lookup_timeout_seconds

    @property
    def embedding_model(self) -> str:
        return self._embedder.model_name

    @property
    def threshold(self) -> float:
        return self._threshold

    async def embed(self, text: str) -> list[float] | None:
        """The question's vector, or None when there is none worth comparing (empty, all zeros, or the embedder failed)."""
        try:
            vector = await asyncio.wait_for(self._embedder.embed_query(text), self._timeout)
        except Exception:  # noqa: BLE001 - fail open: no vector is a miss
            logger.warning("semantic cache: embedding failed; treating as a miss", exc_info=True)
            SEMANTIC_CACHE_LOOKUPS.labels(outcome="error", reason="embedding").inc()
            return None
        return vector if norm(vector) > 0.0 else None

    async def find(self, user_id: uuid.UUID, scope: str, vector: list[float], question: str) -> CacheHit | None:
        """
        The most similar live entry of the scope at or above the threshold, or None. Counts the outcome.

        An entry whose question differs from `question` by a meaning-flipping word ("on" / "off") is never a match,
        however similar the vectors (`policy.contrast_conflict`).
        """
        try:
            entries = await asyncio.wait_for(self._store.entries(user_id, scope), self._timeout)
        except Exception:  # noqa: BLE001 - fail open
            logger.warning("semantic cache: store read failed; treating as a miss", exc_info=True)
            SEMANTIC_CACHE_LOOKUPS.labels(outcome="error", reason="store").inc()
            return None
        if entries is None:
            SEMANTIC_CACHE_LOOKUPS.labels(outcome="error", reason="store_unavailable").inc()
            return None
        best: CacheHit | None = None
        contrasted = False
        for entry in entries:
            score = cosine(vector, entry.vector)
            if score < self._threshold:
                continue
            if contrast_conflict(question, entry.question):
                contrasted = True
                continue
            if best is None or score > best.similarity:
                best = CacheHit(entry, score)
        if best is None:
            reason = "contrast" if contrasted else "no_similar" if entries else "empty_scope"
            SEMANTIC_CACHE_LOOKUPS.labels(outcome="miss", reason=reason).inc()
            return None
        try:
            await self._store.touch(user_id, scope, best.entry.entry_id)
        except Exception:  # noqa: BLE001 - recency is best effort; the hit itself is good
            logger.warning("semantic cache: could not record the hit", exc_info=True)
        SEMANTIC_CACHE_LOOKUPS.labels(outcome="hit", reason="similar").inc()
        return best

    async def save(
        self,
        user_id: uuid.UUID,
        scope: str,
        *,
        question: str,
        vector: list[float],
        answer: dict[str, str],
        model: str,
        tokens: int,
    ) -> bool:
        now = self._clock()
        entry = CacheEntry(
            entry_id=uuid.uuid4().hex,
            question=question,
            answer=dict(answer),
            vector=tuple(vector),
            model=model,
            tokens=tokens,
            created_at=now,
            last_used_at=now,
        )
        try:
            stored = await asyncio.wait_for(self._store.put(user_id, scope, entry), self._timeout)
        except Exception:  # noqa: BLE001 - fail open: not stored is a future miss
            logger.warning("semantic cache: store write failed", exc_info=True)
            SEMANTIC_CACHE_WRITES.labels(outcome="error", reason="store").inc()
            return False
        SEMANTIC_CACHE_WRITES.labels(outcome="stored" if stored else "error", reason="ok" if stored else "store_unavailable").inc()
        return stored

    async def erase_user(self, user_id: uuid.UUID) -> int:
        """Remove every cached answer of the user. Raises when the store cannot be reached (see the module docstring)."""
        return await self._store.erase_user(user_id)
