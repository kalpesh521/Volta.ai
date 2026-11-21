"""
Semantic answer cache for repeated knowledge questions (docs/multi-agent/21).

    policy.py      what may be reused: pure eligibility rules (lookup and store)
    keys.py        the exact part of the key: user, evidence fingerprint, prompt version, models, script
    similarity.py  cosine similarity and the compact vector encoding
    store.py       in-memory and Redis stores: per-user partitions, TTL, LRU bounds
    service.py     SemanticCache: embedder + store + threshold, fail open
    request.py     RequestCache: one request's lookup, candidate and commit
    evaluate.py    offline precision/recall of the threshold over labelled question pairs (no model calls)

Off unless AI_SEMANTIC_CACHE_ENABLED=true, and switchable at runtime with the flag `ai.cache.semantic.enabled`.
"""
from __future__ import annotations

import logging

from app.agents_platform.cache.request import RequestCache
from app.agents_platform.cache.service import CacheHit, SemanticCache
from app.agents_platform.cache.store import (
    CacheBounds,
    CacheEntry,
    InMemorySemanticCacheStore,
    RedisSemanticCacheStore,
    SemanticCacheStore,
)
from app.agents_platform.infra.redis import RedisProvider
from app.ai.config import AISettings

logger = logging.getLogger("volta.agents.cache")


def bounds_from(settings: AISettings) -> CacheBounds:
    return CacheBounds(
        ttl_seconds=settings.AI_SEMANTIC_CACHE_TTL_SECONDS,
        max_entries_per_scope=settings.AI_SEMANTIC_CACHE_MAX_ENTRIES_PER_SCOPE,
        max_scopes_per_user=settings.AI_SEMANTIC_CACHE_MAX_SCOPES_PER_USER,
        max_users=settings.AI_SEMANTIC_CACHE_MAX_USERS,
    )


def build_semantic_cache(settings: AISettings, provider: RedisProvider) -> SemanticCache | None:
    """The deployment's cache, or None when AI_SEMANTIC_CACHE_ENABLED is off (the default)."""
    if not settings.AI_SEMANTIC_CACHE_ENABLED:
        return None
    from app.modules.knowledge.embeddings import build_embedder

    bounds = bounds_from(settings)
    store: SemanticCacheStore = (
        RedisSemanticCacheStore(provider, bounds)
        if settings.AI_PLATFORM_STORE == "redis"
        else InMemorySemanticCacheStore(bounds)
    )
    if settings.AI_PLATFORM_STORE != "redis":
        logger.warning("semantic cache with AI_PLATFORM_STORE=memory: each API process keeps its own entries")
    return SemanticCache(store, build_embedder(settings), threshold=settings.AI_SEMANTIC_CACHE_SIMILARITY)


class _StoreEraser:
    """Erasure only: reaches the shared Redis entries even while the cache itself is switched off."""

    def __init__(self, store: SemanticCacheStore) -> None:
        self._store = store

    async def erase_user(self, user_id) -> int:
        return await self._store.erase_user(user_id)


def cache_for_erasure(settings: AISettings):
    """
    What `UserDataEraser` calls to remove a user's cached answers, or None when there can be none.

    Enabled: the platform's own cache (in memory that is this process's store, which is the only place entries exist).
    Disabled with a Redis platform store: a bare Redis store, because entries written while the cache was on outlive a
    switch-off by up to the TTL. Disabled with the memory store: nothing was ever written in this process.
    """
    if settings.AI_SEMANTIC_CACHE_ENABLED:
        from app.agents_platform.api.deps import get_platform  # lazy: the auth module must not import the API graph

        return get_platform().semantic_cache
    if settings.AI_PLATFORM_STORE == "redis":
        from app.agents_platform.infra.redis import get_redis_provider

        return _StoreEraser(RedisSemanticCacheStore(get_redis_provider(), bounds_from(settings)))
    return None


__all__ = [
    "CacheBounds",
    "CacheEntry",
    "CacheHit",
    "InMemorySemanticCacheStore",
    "RedisSemanticCacheStore",
    "RequestCache",
    "SemanticCache",
    "SemanticCacheStore",
    "bounds_from",
    "build_semantic_cache",
    "cache_for_erasure",
]
