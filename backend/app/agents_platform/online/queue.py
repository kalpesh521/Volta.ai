"""
The bounded queue between the API (which offers samples) and the judge worker (which scores them).

Bounded on purpose: when it is full a *new* sample is dropped and counted, so a stopped or slow worker can never make the
API hold memory or block. Two implementations behind one small protocol:

* `InMemorySampleQueue`: this process only. It is for tests and a single process; a worker in another process cannot read it.
* `RedisSampleQueue`: shared, so the API and `python -m app.workers.judge_sampler` can be different processes. The push is a
  Lua script (check the length, then push), so the bound holds under concurrency. Redis errors are returned, never raised.
"""
from __future__ import annotations

import logging
import threading
from collections import deque
from typing import Literal, Protocol

from app.agents_platform.infra.redis import KEY_PREFIX, RedisProvider

logger = logging.getLogger("volta.agents.judge")

PutResult = Literal["enqueued", "full", "error"]
QUEUE_KEY = f"{KEY_PREFIX}judge:samples"
QUEUE_TTL_SECONDS = 24 * 3600  # an unread queue does not live forever


class SampleQueue(Protocol):
    async def put(self, payload: str) -> PutResult: ...

    async def get(self) -> str | None:
        """The oldest sample, or None when there is none or the queue cannot be read."""

    async def depth(self) -> int | None: ...


class InMemorySampleQueue:
    def __init__(self, maximum: int) -> None:
        self._maximum = maximum
        self._items: deque[str] = deque()
        self._lock = threading.Lock()

    async def put(self, payload: str) -> PutResult:
        with self._lock:
            if len(self._items) >= self._maximum:
                return "full"
            self._items.append(payload)
            return "enqueued"

    async def get(self) -> str | None:
        with self._lock:
            return self._items.popleft() if self._items else None

    async def depth(self) -> int | None:
        with self._lock:
            return len(self._items)


_PUT = """
if redis.call('LLEN', KEYS[1]) >= tonumber(ARGV[2]) then return 0 end
redis.call('LPUSH', KEYS[1], ARGV[1])
redis.call('EXPIRE', KEYS[1], tonumber(ARGV[3]))
return 1
"""


class RedisSampleQueue:
    def __init__(self, provider: RedisProvider, maximum: int, key: str = QUEUE_KEY) -> None:
        self._provider = provider
        self._maximum = maximum
        self._key = key

    async def put(self, payload: str) -> PutResult:
        client = await self._provider.client()
        if client is None:
            return "error"
        try:
            pushed = await client.eval(_PUT, 1, self._key, payload, self._maximum, QUEUE_TTL_SECONDS)
        except Exception:
            logger.warning("judge sample queue write failed", exc_info=True)
            self._provider.mark_down()
            return "error"
        return "enqueued" if int(pushed) == 1 else "full"

    async def get(self) -> str | None:
        client = await self._provider.client()
        if client is None:
            return None
        try:
            return await client.rpop(self._key)
        except Exception:
            logger.warning("judge sample queue read failed", exc_info=True)
            self._provider.mark_down()
            return None

    async def depth(self) -> int | None:
        client = await self._provider.client()
        if client is None:
            return None
        try:
            return int(await client.llen(self._key))
        except Exception:
            self._provider.mark_down()
            return None
