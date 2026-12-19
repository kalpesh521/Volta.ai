"""
Provenance ledger and per-client rate limiter for the MCP server.

What the ledger is for
----------------------
When an MCP client reads untrusted text (a knowledge passage, a bill extraction), the tool that served it calls
`record(principal, context_id, excerpts)`. When the same client later asks for a device action, the gate calls
`recall(principal, context_id)` and checks whether the request could have come from that text.

Each excerpt is stored twice:

* under (principal, context_id), kept `context_ttl_seconds`: what this conversation was given;
* in a per-principal window (any context), kept `window_seconds`: the safety net for a client that changes or omits
  its context id between reading a document and asking for an action.

Both are capped at `max_excerpts`, keeping the newest. `recall` returns both lists newest first (within one `record`
call, the last excerpt in the sequence counts as the newest).

Expiry is measured from the moment the ledger recorded an excerpt (its own `clock`), not from the excerpt's
`served_at`, so a caller that passes a stale or wrong timestamp cannot make an excerpt vanish early. The stored entry
carries that record time; Redis key TTLs only reclaim memory, and every read also filters by record time.

Isolation and privacy
---------------------
State is keyed by `principal.key` (user + home + client name), so another user, another home or another client of the
same user never sees the excerpts. Redis keys carry only truncated sha256 hashes of the principal key and the context
id, never raw user ids or client-chosen context ids.

Failure policy: recall fails CLOSED, the rate limiter fails OPEN
----------------------------------------------------------------
The rest of the platform's Redis stores fail open: a cache outage must not stop users getting answers. The ledger's
`recall` deliberately does not. It is an input to a security gate, and for a security gate "I could not read the
record" must not mean "nothing was read": an attacker who can degrade Redis would otherwise switch the gate off. So a
missing client or a failed command returns `LedgerView(complete=False)`, which the gate turns into a WARN
(`provenance_unknown`), and the failure is logged and counted in `MCP_LEDGER_ERRORS{operation="recall"}`.

`record` cannot fail closed by itself (it has nothing to deny); it logs, counts `operation="record"` and returns. A
lost record does weaken the gate, which is why the counter exists and should be alerted on. Recording and recalling
use the same provider, so an outage long enough to lose a record usually also makes the next recall incomplete.

The rate limiter fails OPEN (`allow()` is True when Redis fails, counted as `operation="rate_limit"`). The limit is
abuse control, not a safety control: the gate and the confirmation step in the Volta app are what stop a harmful
action, and refusing every tool call during a cache blip would take MCP down for every user.

Known limits
------------
* The memory implementations are per process: with more than one replica, use `MCP_STORE=redis`.
* The memory ledger tracks at most `MAX_TRACKED_KEYS` contexts and principal windows each; beyond that the least
  recently recorded is evicted. In Redis, keys expire by TTL only.
* The rate limit is a fixed one-minute window, so a client can make up to twice the limit across a minute boundary.
* A Redis `record` is one MULTI/EXEC transaction; a `recall` reads both keys in one non-transactional round trip, so it
  can see a record that lands between the two reads in one list but not the other. The gate treats the union anyway.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from app.agents_platform.infra.redis import KEY_PREFIX, RedisProvider, get_redis_provider
from app.core.config import Settings
from app.core.metrics import MCP_LEDGER_ERRORS
from app.mcp_server.contracts import (
    LedgerView,
    Principal,
    ProvenanceLedger,
    RateLimiter,
    Source,
    SourceKind,
    UntrustedExcerpt,
)

logger = logging.getLogger("volta.mcp")

MCP_KEY_PREFIX = KEY_PREFIX + "mcp:"
MAX_TRACKED_KEYS = 10_000
_HASH_CHARS = 32
_RATE_WINDOW_SECONDS = 60
# A rate bucket key outlives its minute so a slow clock on another replica still finds it.
_RATE_KEY_TTL_SECONDS = 2 * _RATE_WINDOW_SECONDS

INCOMPLETE = LedgerView(complete=False)


# --- Serialisation ------------------------------------------------------------------------------------------------


def _excerpt_dict(excerpt: UntrustedExcerpt) -> dict[str, object]:
    src = excerpt.source
    return {
        "kind": src.kind.value,
        "ref": src.ref,
        "title": src.title,
        "page": src.page,
        "text": excerpt.text,
        "context_id": excerpt.context_id,
        "served_at": excerpt.served_at,
    }


def _excerpt_from_dict(data: object) -> UntrustedExcerpt | None:
    if not isinstance(data, dict):
        return None
    try:
        page = data.get("page")
        if page is not None and (isinstance(page, bool) or not isinstance(page, int)):
            return None
        ref, title, text, context_id = data["ref"], data.get("title", ""), data["text"], data["context_id"]
        if not all(isinstance(v, str) for v in (ref, title, text, context_id)):
            return None
        served_at = data["served_at"]
        if isinstance(served_at, bool) or not isinstance(served_at, (int, float)):
            return None
        source = Source(kind=SourceKind(data["kind"]), ref=ref, title=title, page=page)
    except (KeyError, ValueError, TypeError):
        return None
    return UntrustedExcerpt(source=source, text=text, context_id=context_id, served_at=float(served_at))


def excerpt_to_json(excerpt: UntrustedExcerpt) -> str:
    """A compact, stable JSON form of an excerpt."""
    return json.dumps(_excerpt_dict(excerpt), separators=(",", ":"), sort_keys=True)


def excerpt_from_json(raw: str) -> UntrustedExcerpt | None:
    """The excerpt in `raw`, or None when it is malformed or names an unknown source kind. Never raises."""
    try:
        return _excerpt_from_dict(json.loads(raw))
    except (ValueError, TypeError):
        return None


def _entry_to_json(excerpt: UntrustedExcerpt, recorded_at: float) -> str:
    """A stored ledger entry: the excerpt plus the ledger's own record time, which drives expiry."""
    data = _excerpt_dict(excerpt)
    data["recorded_at"] = recorded_at
    return json.dumps(data, separators=(",", ":"), sort_keys=True)


def _entry_from_json(raw: str) -> tuple[float, UntrustedExcerpt] | None:
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return None
    excerpt = _excerpt_from_dict(data)
    recorded_at = data.get("recorded_at") if isinstance(data, dict) else None
    if excerpt is None or isinstance(recorded_at, bool) or not isinstance(recorded_at, (int, float)):
        return None
    return float(recorded_at), excerpt


def _live(raw_entries: Iterable[str], *, now: float, ttl: float) -> tuple[UntrustedExcerpt, ...]:
    """Parse stored entries, skipping malformed ones and those recorded `ttl` or more seconds ago."""
    out: list[UntrustedExcerpt] = []
    for raw in raw_entries:
        entry = _entry_from_json(raw)
        if entry is None:
            logger.debug("mcp ledger: skipped a malformed entry")
            continue
        recorded_at, excerpt = entry
        if now - recorded_at < ttl:
            out.append(excerpt)
    return tuple(out)


# --- Keys ---------------------------------------------------------------------------------------------------------


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:_HASH_CHARS]


def _context_key(principal: Principal, context_id: str) -> str:
    return f"{MCP_KEY_PREFIX}ctx:{_digest(principal.key)}:{_digest(context_id)}"


def _window_key(principal: Principal) -> str:
    return f"{MCP_KEY_PREFIX}win:{_digest(principal.key)}"


def _rate_key(principal: Principal, bucket: int) -> str:
    return f"{MCP_KEY_PREFIX}rl:{_digest(principal.key)}:{bucket}"


def _validate(*, context_ttl_seconds: int, window_seconds: int, max_excerpts: int) -> None:
    if context_ttl_seconds <= 0 or window_seconds <= 0 or max_excerpts <= 0:
        raise ValueError("ledger context TTL, window and max excerpts must all be positive")


def _count_error(operation: str) -> None:
    MCP_LEDGER_ERRORS.labels(operation=operation).inc()


# --- Memory ledger ------------------------------------------------------------------------------------------------


@dataclass(slots=True)
class _Bucket:
    """One capped list of (recorded_at, excerpt), oldest on the left, and when the newest entry expires."""

    entries: deque[tuple[float, UntrustedExcerpt]]
    expires_at: float


class MemoryProvenanceLedger:
    """
    Per process. A lock guards every critical section, none of which awaits, so it is safe under concurrent asyncio
    use (and threads). Each map is ordered by last record, so expired keys are evicted from the front on access, and
    the map is capped at `MAX_TRACKED_KEYS` by dropping the least recently recorded key.
    """

    def __init__(
        self,
        *,
        context_ttl_seconds: int,
        window_seconds: int,
        max_excerpts: int,
        clock: Callable[[], float] = time.time,
    ) -> None:
        _validate(context_ttl_seconds=context_ttl_seconds, window_seconds=window_seconds, max_excerpts=max_excerpts)
        self._ttl = float(context_ttl_seconds)
        self._window = float(window_seconds)
        self._max = max_excerpts
        self._clock = clock
        self._lock = threading.Lock()
        self._contexts: OrderedDict[tuple[str, str], _Bucket] = OrderedDict()
        self._windows: OrderedDict[str, _Bucket] = OrderedDict()

    async def record(self, principal: Principal, context_id: str, excerpts: Sequence[UntrustedExcerpt]) -> None:
        if not excerpts:
            return
        with self._lock:
            now = self._clock()
            self._append(self._contexts, (principal.key, context_id), excerpts, now=now, ttl=self._ttl)
            self._append(self._windows, principal.key, excerpts, now=now, ttl=self._window)

    async def recall(self, principal: Principal, context_id: str) -> LedgerView:
        with self._lock:
            now = self._clock()
            context = self._read(self._contexts, (principal.key, context_id), now=now, ttl=self._ttl)
            recent = self._read(self._windows, principal.key, now=now, ttl=self._window)
        return LedgerView(context=context, recent=recent, complete=True)

    def tracked_keys(self) -> tuple[int, int]:
        """How many contexts and principal windows are held (for tests and debugging)."""
        with self._lock:
            return len(self._contexts), len(self._windows)

    def _append(
        self,
        store: OrderedDict[Any, _Bucket],
        key: Any,
        excerpts: Sequence[UntrustedExcerpt],
        *,
        now: float,
        ttl: float,
    ) -> None:
        _evict_expired(store, now)
        bucket = store.get(key)
        if bucket is None:
            bucket = store[key] = _Bucket(entries=deque(maxlen=self._max), expires_at=now + ttl)
        bucket.entries.extend((now, excerpt) for excerpt in excerpts)
        bucket.expires_at = now + ttl
        store.move_to_end(key)
        while len(store) > MAX_TRACKED_KEYS:
            store.popitem(last=False)

    @staticmethod
    def _read(store: OrderedDict[Any, _Bucket], key: Any, *, now: float, ttl: float) -> tuple[UntrustedExcerpt, ...]:
        _evict_expired(store, now)
        bucket = store.get(key)
        if bucket is None:
            return ()
        while bucket.entries and now - bucket.entries[0][0] >= ttl:
            bucket.entries.popleft()
        return tuple(excerpt for _, excerpt in reversed(bucket.entries))


def _evict_expired(store: OrderedDict[Any, _Bucket], now: float) -> None:
    """Drop keys whose newest entry has expired. The map is ordered by last record, so stop at the first live one."""
    while store:
        key, bucket = next(iter(store.items()))
        if bucket.expires_at > now:
            return
        del store[key]


# --- Redis ledger -------------------------------------------------------------------------------------------------


class RedisProvenanceLedger:
    """
    Context: a list per (principal, context id), newest at the head (LPUSH, LTRIM to the cap, EXPIRE the TTL).
    Window: a sorted set per principal scored by record time (ZADD, drop scores older than the window, drop the lowest
    ranks beyond the cap, EXPIRE the window). One MULTI/EXEC per record; one pipelined round trip per recall.
    """

    def __init__(
        self,
        provider: RedisProvider,
        *,
        context_ttl_seconds: int,
        window_seconds: int,
        max_excerpts: int,
        clock: Callable[[], float] = time.time,
    ) -> None:
        _validate(context_ttl_seconds=context_ttl_seconds, window_seconds=window_seconds, max_excerpts=max_excerpts)
        self._provider = provider
        self._ttl = context_ttl_seconds
        self._window = window_seconds
        self._max = max_excerpts
        self._clock = clock

    async def record(self, principal: Principal, context_id: str, excerpts: Sequence[UntrustedExcerpt]) -> None:
        if not excerpts:
            return
        client = await self._provider.client()
        if client is None:
            self._record_failed("redis unavailable")
            return
        now = self._clock()
        entries = [_entry_to_json(excerpt, now) for excerpt in excerpts]
        context_key, window_key = _context_key(principal, context_id), _window_key(principal)
        try:
            pipe = client.pipeline(transaction=True)
            pipe.lpush(context_key, *entries)
            pipe.ltrim(context_key, 0, self._max - 1)
            pipe.expire(context_key, self._ttl)
            # Scores rise by 0.1 ms per entry so ties within one call keep their order for ranking and trimming.
            pipe.zadd(window_key, {entry: now + i * 1e-4 for i, entry in enumerate(entries)})
            pipe.zremrangebyscore(window_key, "-inf", now - self._window)
            pipe.zremrangebyrank(window_key, 0, -(self._max + 1))
            pipe.expire(window_key, self._window)
            await pipe.execute()
        except Exception:
            self._provider.mark_down()
            self._record_failed("redis command failed", exc_info=True)

    async def recall(self, principal: Principal, context_id: str) -> LedgerView:
        client = await self._provider.client()
        if client is None:
            return self._recall_failed("redis unavailable")
        now = self._clock()
        try:
            pipe = client.pipeline(transaction=False)
            pipe.lrange(_context_key(principal, context_id), 0, self._max - 1)
            pipe.zrevrangebyscore(_window_key(principal), "+inf", f"({now - self._window}", start=0, num=self._max)
            raw_context, raw_recent = await pipe.execute()
        except Exception:
            self._provider.mark_down()
            return self._recall_failed("redis command failed", exc_info=True)
        return LedgerView(
            context=_live(raw_context, now=now, ttl=self._ttl),
            recent=_live(raw_recent, now=now, ttl=self._window),
            complete=True,
        )

    @staticmethod
    def _record_failed(reason: str, *, exc_info: bool = False) -> None:
        _count_error("record")
        logger.warning("mcp ledger: could not record untrusted excerpts (%s)", reason, exc_info=exc_info)

    @staticmethod
    def _recall_failed(reason: str, *, exc_info: bool = False) -> LedgerView:
        _count_error("recall")
        logger.warning("mcp ledger: recall incomplete, provenance unknown (%s)", reason, exc_info=exc_info)
        return INCOMPLETE


# --- Rate limiters ------------------------------------------------------------------------------------------------


def _bucket(now: float) -> int:
    return int(now // _RATE_WINDOW_SECONDS)


class MemoryRateLimiter:
    """Fixed one-minute window per principal, per process. Old buckets are swept once the map grows large."""

    def __init__(self, *, limit_per_minute: int, clock: Callable[[], float] = time.time) -> None:
        self._limit = limit_per_minute
        self._clock = clock
        self._lock = threading.Lock()
        self._counts: dict[str, tuple[int, int]] = {}  # principal key -> (minute bucket, calls in it)

    async def allow(self, principal: Principal) -> bool:
        if self._limit <= 0:
            return True
        with self._lock:
            bucket = _bucket(self._clock())
            if len(self._counts) >= MAX_TRACKED_KEYS:
                self._sweep(bucket)
            seen, count = self._counts.get(principal.key, (bucket, 0))
            count = count + 1 if seen == bucket else 1
            self._counts[principal.key] = (bucket, count)
        return count <= self._limit

    def _sweep(self, bucket: int) -> None:
        for key in [k for k, (b, _) in self._counts.items() if b != bucket]:
            del self._counts[key]
        while len(self._counts) >= MAX_TRACKED_KEYS:  # every key is live: drop the oldest inserted
            del self._counts[next(iter(self._counts))]


class RedisRateLimiter:
    """INCR + EXPIRE on a key that carries the minute bucket. Fails open (see the module docstring)."""

    def __init__(self, provider: RedisProvider, *, limit_per_minute: int, clock: Callable[[], float] = time.time) -> None:
        self._provider = provider
        self._limit = limit_per_minute
        self._clock = clock

    async def allow(self, principal: Principal) -> bool:
        if self._limit <= 0:
            return True
        client = await self._provider.client()
        if client is None:
            return self._failed_open("redis unavailable")
        key = _rate_key(principal, _bucket(self._clock()))
        try:
            pipe = client.pipeline(transaction=True)
            pipe.incr(key)
            pipe.expire(key, _RATE_KEY_TTL_SECONDS)
            count, _ = await pipe.execute()
        except Exception:
            self._provider.mark_down()
            return self._failed_open("redis command failed", exc_info=True)
        return int(count) <= self._limit

    @staticmethod
    def _failed_open(reason: str, *, exc_info: bool = False) -> bool:
        _count_error("rate_limit")
        logger.warning("mcp rate limit: not enforced (%s)", reason, exc_info=exc_info)
        return True


# --- Factories ----------------------------------------------------------------------------------------------------


def build_ledger(settings: Settings, provider: RedisProvider | None = None) -> ProvenanceLedger:
    """The ledger `MCP_STORE` selects. For "redis", `provider` defaults to the platform's shared provider."""
    sizing = {
        "context_ttl_seconds": settings.MCP_LEDGER_CONTEXT_TTL_SECONDS,
        "window_seconds": settings.MCP_PRINCIPAL_WINDOW_SECONDS,
        "max_excerpts": settings.MCP_LEDGER_MAX_EXCERPTS,
    }
    if settings.MCP_STORE == "redis":
        return RedisProvenanceLedger(provider or get_redis_provider(), **sizing)
    return MemoryProvenanceLedger(**sizing)


def build_rate_limiter(settings: Settings, provider: RedisProvider | None = None) -> RateLimiter:
    """The rate limiter `MCP_STORE` selects. For "redis", `provider` defaults to the platform's shared provider."""
    if settings.MCP_STORE == "redis":
        return RedisRateLimiter(provider or get_redis_provider(), limit_per_minute=settings.MCP_RATE_LIMIT_PER_MINUTE)
    return MemoryRateLimiter(limit_per_minute=settings.MCP_RATE_LIMIT_PER_MINUTE)
