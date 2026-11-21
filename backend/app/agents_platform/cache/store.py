"""
Where cached answers live: one partition per user, one bucket per scope inside it.

    user ──┬── scope digest ── [entry, entry, ...]   at most MAX_ENTRIES_PER_SCOPE, least recently used evicted
           ├── scope digest ── [...]
           └── ...                                   at most MAX_SCOPES_PER_USER, least recently used evicted

Every entry also expires TTL seconds after it was written, whatever its use. Partitioning by user is what makes
erasure exact (one delete per user, no scan) and keeps one user's traffic from evicting another's entries.

Both stores hold masked text only: the question is the guard's masked text and the answer is the model's answer to it
after personal-data redaction (`request.py`). A store may raise; `SemanticCache` turns any failure into a miss (fail
open). The Redis store also returns None / False while Redis is unreachable and marks the provider down after a failed
command, so the provider's cooldown applies to the cache like to every other platform store (`infra/redis.py`).
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from typing import Protocol

from app.agents_platform.cache.similarity import pack, unpack
from app.agents_platform.infra.redis import KEY_PREFIX, RedisProvider

logger = logging.getLogger("volta.agents.cache")


@dataclass(frozen=True)
class CacheBounds:
    ttl_seconds: int
    max_entries_per_scope: int
    max_scopes_per_user: int
    max_users: int = 10_000  # in-memory store only


@dataclass(frozen=True)
class CacheEntry:
    """One reusable answer. `answer` holds the four wording fields exactly as the model wrote them (redacted)."""

    entry_id: str
    question: str
    answer: dict[str, str]
    vector: tuple[float, ...]
    model: str
    tokens: int
    created_at: float
    last_used_at: float
    hits: int = 0

    def expired(self, now: float, ttl_seconds: int) -> bool:
        return now - self.created_at >= ttl_seconds

    def to_json(self) -> dict:
        data = asdict(self)
        data["vector"] = pack(self.vector)
        return data

    @classmethod
    def from_json(cls, data: dict) -> CacheEntry:
        return cls(**{**data, "vector": tuple(unpack(data["vector"]))})


class SemanticCacheStore(Protocol):
    async def entries(self, user_id: uuid.UUID, scope: str) -> list[CacheEntry] | None:
        """Live (unexpired) entries of one scope, or None when the store cannot be read."""

    async def put(self, user_id: uuid.UUID, scope: str, entry: CacheEntry) -> bool: ...

    async def touch(self, user_id: uuid.UUID, scope: str, entry_id: str) -> None:
        """Record a hit: the entry and its scope become the most recently used."""

    async def erase_user(self, user_id: uuid.UUID) -> int:
        """Delete every entry of the user. Returns how many scopes were removed."""


def _evict(entries: list[CacheEntry], keep: int) -> list[CacheEntry]:
    """The `keep` most recently used entries, oldest use first (so the list order is also the eviction order)."""
    ordered = sorted(entries, key=lambda e: e.last_used_at)
    return ordered[-keep:] if keep > 0 else []


class InMemorySemanticCacheStore:
    """Per process. Development, tests and single-process deployments; bounded by users, scopes and entries."""

    def __init__(self, bounds: CacheBounds, *, clock: Callable[[], float] = time.time) -> None:
        self._bounds = bounds
        self._clock = clock
        self._users: OrderedDict[uuid.UUID, OrderedDict[str, list[CacheEntry]]] = OrderedDict()

    async def entries(self, user_id: uuid.UUID, scope: str) -> list[CacheEntry] | None:
        now = self._clock()
        scopes = self._users.get(user_id)
        if scopes is None or scope not in scopes:
            return []
        live = [e for e in scopes[scope] if not e.expired(now, self._bounds.ttl_seconds)]
        if live:
            scopes[scope] = live
        else:
            del scopes[scope]
        return list(live)

    async def put(self, user_id: uuid.UUID, scope: str, entry: CacheEntry) -> bool:
        now = self._clock()
        bounds = self._bounds
        scopes = self._users.setdefault(user_id, OrderedDict())
        self._users.move_to_end(user_id)
        live = [e for e in scopes.get(scope, []) if not e.expired(now, bounds.ttl_seconds)]
        scopes[scope] = _evict([*live, entry], bounds.max_entries_per_scope)
        scopes.move_to_end(scope)
        while len(scopes) > bounds.max_scopes_per_user:
            scopes.popitem(last=False)
        while len(self._users) > bounds.max_users:
            self._users.popitem(last=False)
        return True

    async def touch(self, user_id: uuid.UUID, scope: str, entry_id: str) -> None:
        scopes = self._users.get(user_id)
        if scopes is None or scope not in scopes:
            return
        now = self._clock()
        scopes[scope] = [replace(e, last_used_at=now, hits=e.hits + 1) if e.entry_id == entry_id else e for e in scopes[scope]]
        scopes.move_to_end(scope)
        self._users.move_to_end(user_id)

    async def erase_user(self, user_id: uuid.UUID) -> int:
        return len(self._users.pop(user_id, {}))


class RedisSemanticCacheStore:
    """
    Shared by every API process. Two keys per user:

        volta:ai:semcache:{user}:scopes   HASH  scope digest → JSON list of entries
        volta:ai:semcache:{user}:recency  ZSET  scope digest → last use (unix seconds)

    Both keys expire TTL seconds after the user's last write, and entries carry their own creation time, so nothing
    outlives the TTL. Read-modify-write of one scope is not atomic across processes: two simultaneous writes to the same
    scope may lose one entry, which for a cache only means a later miss.
    """

    def __init__(self, provider: RedisProvider, bounds: CacheBounds, *, clock: Callable[[], float] = time.time) -> None:
        self._provider = provider
        self._bounds = bounds
        self._clock = clock

    @staticmethod
    def _keys(user_id: uuid.UUID) -> tuple[str, str]:
        base = f"{KEY_PREFIX}semcache:{user_id}"
        return f"{base}:scopes", f"{base}:recency"

    def _decode(self, raw: str | None) -> list[CacheEntry]:
        if not raw:
            return []
        now = self._clock()
        return [e for e in (CacheEntry.from_json(d) for d in json.loads(raw)) if not e.expired(now, self._bounds.ttl_seconds)]

    @staticmethod
    def _encode(entries: list[CacheEntry]) -> str:
        return json.dumps([e.to_json() for e in entries], separators=(",", ":"))

    async def entries(self, user_id: uuid.UUID, scope: str) -> list[CacheEntry] | None:
        client = await self._provider.client()
        if client is None:
            return None
        scopes_key, _ = self._keys(user_id)
        try:
            raw = await client.hget(scopes_key, scope)
        except Exception:
            self._provider.mark_down()
            raise
        return self._decode(raw)

    async def put(self, user_id: uuid.UUID, scope: str, entry: CacheEntry) -> bool:
        client = await self._provider.client()
        if client is None:
            return False
        bounds = self._bounds
        scopes_key, recency_key = self._keys(user_id)
        try:
            kept = _evict([*self._decode(await client.hget(scopes_key, scope)), entry], bounds.max_entries_per_scope)
            async with client.pipeline(transaction=True) as pipe:
                pipe.hset(scopes_key, scope, self._encode(kept))
                pipe.zadd(recency_key, {scope: self._clock()})
                pipe.expire(scopes_key, bounds.ttl_seconds)
                pipe.expire(recency_key, bounds.ttl_seconds)
                await pipe.execute()
            excess = await client.zcard(recency_key) - bounds.max_scopes_per_user
            if excess > 0:
                victims = await client.zrange(recency_key, 0, excess - 1)
                if victims:
                    async with client.pipeline(transaction=True) as pipe:
                        pipe.zrem(recency_key, *victims)
                        pipe.hdel(scopes_key, *victims)
                        await pipe.execute()
        except Exception:
            self._provider.mark_down()
            raise
        return True

    async def touch(self, user_id: uuid.UUID, scope: str, entry_id: str) -> None:
        client = await self._provider.client()
        if client is None:
            return
        scopes_key, recency_key = self._keys(user_id)
        now = self._clock()
        try:
            entries = self._decode(await client.hget(scopes_key, scope))
            if not entries:
                return
            updated = [replace(e, last_used_at=now, hits=e.hits + 1) if e.entry_id == entry_id else e for e in entries]
            async with client.pipeline(transaction=True) as pipe:
                pipe.hset(scopes_key, scope, self._encode(updated))
                pipe.zadd(recency_key, {scope: now})
                await pipe.execute()
        except Exception:
            self._provider.mark_down()
            raise

    async def erase_user(self, user_id: uuid.UUID) -> int:
        client = await self._provider.client()
        if client is None:
            raise ConnectionError("redis unavailable: semantic cache entries of the user were not erased")
        scopes_key, recency_key = self._keys(user_id)
        try:
            count = await client.hlen(scopes_key)
            await client.delete(scopes_key, recency_key)
        except Exception:
            self._provider.mark_down()
            raise
        return int(count)
