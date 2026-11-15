"""
Where the token counters and reservations live.

**Counters.** One counter per budget scope (a user's UTC day, a tenant's calendar month). The key carries the window,
so an old window's counter is simply never read again and expires by itself.

**Reservations (holds).** A request that is admitted *holds* an estimated number of tokens until it settles. A hold is
a member of a per-counter set with an expiry, and what a scope has "used" is its settled counter plus its live holds.
Admission checks and takes the hold in one atomic step (a Lua script in Redis, a lock in memory), so N concurrent
requests cannot all see the same free headroom. A hold that is never settled or released (a killed process) expires on
its own, which is why a crash cannot leak budget for longer than the hold's lifetime.

Both stores raise nothing the caller has to handle: a Redis failure reads as "nothing known", no hold is taken and a
settlement is dropped. That is the fail-open choice (doc 04 §6): a cache outage must not stop users from getting
answers. The cost is bounded by the per-request output limits and the request rate limit, and `store_error` is counted
so the outage is visible.
"""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from app.agents_platform.infra.redis import KEY_PREFIX, RedisProvider

logger = logging.getLogger("volta.agents.budget")

COUNTER_TTL_SECONDS = 48 * 3600
# A monthly counter must outlive its month (and a request that straddles the boundary): 40 days is more than any month.
MONTHLY_COUNTER_TTL_SECONDS = 40 * 24 * 3600


@dataclass(frozen=True)
class Scope:
    """One counter a request is charged against, and the most it may hold."""

    key: str
    limit: int
    ttl_seconds: int = COUNTER_TTL_SECONDS


@dataclass(frozen=True)
class ReserveOutcome:
    """
    The result of one atomic check-and-hold.

    `used` is each scope's settled plus held tokens *before* this request's own hold, in scope order. `exhausted` is
    the index of the first scope already at its limit (then nothing was held), or None. `known` is False when the
    store could not answer: the request is admitted, nothing was held, and `used` is empty.
    """

    known: bool
    exhausted: int | None = None
    used: tuple[int, ...] = ()
    held: bool = False


UNKNOWN = ReserveOutcome(known=False)


def hold_member(hold_id: str, tokens: int) -> str:
    """The set member for a hold. It carries the amount, so a sum needs no second lookup."""
    return f"{hold_id}:{tokens}"


class BudgetStore(Protocol):
    async def used(self, key: str) -> int | None:
        """Settled tokens plus live holds, or None when the store cannot say (treated as fail-open)."""

    async def add(self, key: str, tokens: int, ttl_seconds: int = COUNTER_TTL_SECONDS) -> bool:
        """Add settled tokens to a counter that lives `ttl_seconds`. False when it could not be recorded."""

    async def reserve(
        self, scopes: Sequence[Scope], hold_id: str, tokens: int, hold_ttl_seconds: float
    ) -> ReserveOutcome:
        """
        Atomically: if no scope is at its limit, hold `tokens` on every scope; always report what each scope had used.
        `tokens` of 0 only checks.
        """

    async def settle(self, scopes: Sequence[Scope], hold_id: str, held: int, actual: int) -> bool:
        """Drop the hold and add what the request really used to every counter. `actual` of 0 is a release."""


class InMemoryBudgetStore:
    """Per process. A lock makes check-and-hold atomic across threads; the critical sections never await."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._counters: dict[str, tuple[float, int]] = {}  # key -> (expires_at, tokens)
        self._holds: dict[str, dict[str, tuple[float, int]]] = {}  # key -> hold id -> (expires_at, tokens)

    def _settled(self, key: str, now: float) -> int:
        expires, tokens = self._counters.get(key, (0.0, 0))
        if expires <= now:
            self._counters.pop(key, None)
            return 0
        return tokens

    def _held(self, key: str, now: float) -> int:
        holds = self._holds.get(key)
        if not holds:
            return 0
        for hold_id in [h for h, (expires, _) in holds.items() if expires <= now]:
            del holds[hold_id]
        if not holds:
            del self._holds[key]
            return 0
        return sum(tokens for _, tokens in holds.values())

    def _add(self, key: str, tokens: int, ttl: float, now: float) -> None:
        expires, current = self._counters.get(key, (0.0, 0))
        if expires <= now:
            current = 0
        self._counters[key] = (now + ttl, current + tokens)

    async def used(self, key: str) -> int | None:
        with self._lock:
            now = self._clock()
            return self._settled(key, now) + self._held(key, now)

    async def add(self, key: str, tokens: int, ttl_seconds: int = COUNTER_TTL_SECONDS) -> bool:
        with self._lock:
            self._add(key, tokens, ttl_seconds, self._clock())
        return True

    async def reserve(
        self, scopes: Sequence[Scope], hold_id: str, tokens: int, hold_ttl_seconds: float
    ) -> ReserveOutcome:
        with self._lock:
            now = self._clock()
            used = tuple(self._settled(s.key, now) + self._held(s.key, now) for s in scopes)
            exhausted = next((i for i, (s, u) in enumerate(zip(scopes, used)) if u >= s.limit), None)
            if exhausted is not None or tokens <= 0:
                return ReserveOutcome(known=True, exhausted=exhausted, used=used)
            for s in scopes:
                self._holds.setdefault(s.key, {})[hold_id] = (now + hold_ttl_seconds, tokens)
            return ReserveOutcome(known=True, used=used, held=True)

    async def settle(self, scopes: Sequence[Scope], hold_id: str, held: int, actual: int) -> bool:
        with self._lock:
            now = self._clock()
            for s in scopes:
                holds = self._holds.get(s.key)
                if holds is not None:
                    holds.pop(hold_id, None)
                    if not holds:
                        del self._holds[s.key]
                if actual > 0:
                    self._add(s.key, actual, s.ttl_seconds, now)
        return True


# KEYS: counters 1..n then holds n+1..2n. ARGV: now_ms, member, tokens, hold_ttl_ms, limit_1..limit_n.
# Returns {exhausted_index (0 = none), used_1..used_n}; takes the hold on every scope only when none is exhausted.
_RESERVE = """
local n = #KEYS / 2
local now = tonumber(ARGV[1])
local tokens = tonumber(ARGV[3])
local ttl = tonumber(ARGV[4])
local used = {}
local exhausted = 0
for i = 1, n do
  redis.call('ZREMRANGEBYSCORE', KEYS[n + i], '-inf', now)
  local settled = tonumber(redis.call('GET', KEYS[i]) or '0')
  local held = 0
  for _, member in ipairs(redis.call('ZRANGE', KEYS[n + i], 0, -1)) do
    held = held + tonumber(string.match(member, ':(%d+)$'))
  end
  used[i] = settled + held
  if exhausted == 0 and used[i] >= tonumber(ARGV[4 + i]) then exhausted = i end
end
if exhausted == 0 and tokens > 0 then
  for i = 1, n do
    redis.call('ZADD', KEYS[n + i], now + ttl, ARGV[2])
    redis.call('PEXPIRE', KEYS[n + i], ttl + 1000)
  end
end
return {exhausted, unpack(used)}
"""

# KEYS: counters 1..n then holds n+1..2n. ARGV: member, actual, counter_ttl_s_1..counter_ttl_s_n.
_SETTLE = """
local n = #KEYS / 2
local actual = tonumber(ARGV[2])
for i = 1, n do
  redis.call('ZREM', KEYS[n + i], ARGV[1])
  if actual > 0 then
    redis.call('INCRBY', KEYS[i], actual)
    redis.call('EXPIRE', KEYS[i], tonumber(ARGV[2 + i]))
  end
end
return 1
"""

# KEYS: counter, holds. ARGV: now_ms.
_USED = """
redis.call('ZREMRANGEBYSCORE', KEYS[2], '-inf', tonumber(ARGV[1]))
local used = tonumber(redis.call('GET', KEYS[1]) or '0')
for _, member in ipairs(redis.call('ZRANGE', KEYS[2], 0, -1)) do
  used = used + tonumber(string.match(member, ':(%d+)$'))
end
return used
"""


class RedisBudgetStore:
    def __init__(self, provider: RedisProvider, clock: Callable[[], float] = time.time) -> None:
        self._provider = provider
        self._clock = clock

    @staticmethod
    def _counter(key: str) -> str:
        return f"{KEY_PREFIX}budget:{key}"

    @staticmethod
    def _holds(key: str) -> str:
        return f"{KEY_PREFIX}budget_holds:{key}"

    def _now_ms(self) -> int:
        return int(self._clock() * 1000)

    async def used(self, key: str) -> int | None:
        client = await self._provider.client()
        if client is None:
            return None
        try:
            return int(await client.eval(_USED, 2, self._counter(key), self._holds(key), self._now_ms()))
        except Exception:
            logger.warning("budget store read failed", exc_info=True)
            self._provider.mark_down()
            return None

    async def add(self, key: str, tokens: int, ttl_seconds: int = COUNTER_TTL_SECONDS) -> bool:
        client = await self._provider.client()
        if client is None:
            return False
        redis_key = self._counter(key)
        try:
            async with client.pipeline(transaction=True) as pipe:
                pipe.incrby(redis_key, tokens)
                pipe.expire(redis_key, ttl_seconds)
                await pipe.execute()
        except Exception:
            logger.warning("budget store write failed", exc_info=True)
            self._provider.mark_down()
            return False
        return True

    async def reserve(
        self, scopes: Sequence[Scope], hold_id: str, tokens: int, hold_ttl_seconds: float
    ) -> ReserveOutcome:
        client = await self._provider.client()
        if client is None:
            return UNKNOWN
        keys = [self._counter(s.key) for s in scopes] + [self._holds(s.key) for s in scopes]
        args = [self._now_ms(), hold_member(hold_id, tokens), tokens, int(hold_ttl_seconds * 1000), *(s.limit for s in scopes)]
        try:
            reply = await client.eval(_RESERVE, len(keys), *keys, *args)
        except Exception:
            logger.warning("budget store reservation failed", exc_info=True)
            self._provider.mark_down()
            return UNKNOWN
        exhausted, used = int(reply[0]), tuple(int(u) for u in reply[1:])
        return ReserveOutcome(
            known=True, exhausted=exhausted - 1 if exhausted else None, used=used, held=exhausted == 0 and tokens > 0
        )

    async def settle(self, scopes: Sequence[Scope], hold_id: str, held: int, actual: int) -> bool:
        client = await self._provider.client()
        if client is None:
            return False
        keys = [self._counter(s.key) for s in scopes] + [self._holds(s.key) for s in scopes]
        args = [hold_member(hold_id, held), max(0, actual), *(s.ttl_seconds for s in scopes)]
        try:
            await client.eval(_SETTLE, len(keys), *keys, *args)
        except Exception:
            logger.warning("budget store settlement failed", exc_info=True)
            self._provider.mark_down()
            return False
        return True
