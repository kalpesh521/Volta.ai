"""
One active copy of a singleton worker: a leader lease with standby copies (tracker B2).

The automation worker keeps rule state (pending, firing, cooling) in memory, so two copies evaluating the same home would both fire
every rule. This module lets any number of copies run and makes sure only one of them works at a time; the others wait as standbys
and take over within one lease if the leader dies. It is the same idea as the conversation lock (`locks.py`), with a holder that
stays alive and keeps renewing.

* **A lease, not a promise.** The leader holds a key in Redis that expires after `lease_seconds`. It renews every third of that. A
  holder that cannot renew (its key is gone or someone else's) stops working at once; it never "finishes the batch".
* **Only the holder can renew or release**: every copy has its own random token and the compare-and-extend is one atomic script, so a
  slow or paused leader cannot extend or delete a lease a newer leader already took.
* **An unreadable store is "unknown", not "lost".** A leader keeps working through a Redis outage (stopping would silence alerts for a
  cache problem). A standby promotes itself during an outage only when `fail_open` is set, which is the default: with the one replica
  that is documented, a Redis outage at start-up must not leave nobody evaluating rules. The price, paid only with several replicas
  *and* an outage, is that more than one copy may work until Redis returns; the lease then settles to one again.
* The in-memory lease is for tests and a single process. It cannot coordinate two processes.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from enum import StrEnum
from typing import Protocol

from app.agents_platform.infra.redis import KEY_PREFIX, RedisProvider

logger = logging.getLogger("volta.agents.leader")


class LeaseState(StrEnum):
    HELD = "held"  # the caller holds the lease now
    NOT_HELD = "not_held"  # someone else holds it (or ours expired and was taken)
    UNKNOWN = "unknown"  # the store could not answer


class LeaderLease(Protocol):
    async def acquire(self, name: str, token: str, lease_seconds: float) -> LeaseState:
        """HELD when taken (or already ours), NOT_HELD when another holder has it, UNKNOWN when the store cannot say."""

    async def renew(self, name: str, token: str, lease_seconds: float) -> LeaseState:
        """HELD and extended when it is still ours; NOT_HELD when it is not (never taken back here); UNKNOWN on a store error."""

    async def release(self, name: str, token: str) -> None:
        """Give the lease up if it is still ours, so a standby takes over at once instead of after the lease runs out."""


class InMemoryLeaderLease:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._held: dict[str, tuple[str, float]] = {}  # name -> (token, lease ends)

    def _holder(self, name: str) -> str | None:
        held = self._held.get(name)
        return held[0] if held is not None and held[1] > self._clock() else None

    async def acquire(self, name: str, token: str, lease_seconds: float) -> LeaseState:
        holder = self._holder(name)
        if holder is not None and holder != token:
            return LeaseState.NOT_HELD
        self._held[name] = (token, self._clock() + lease_seconds)
        return LeaseState.HELD

    async def renew(self, name: str, token: str, lease_seconds: float) -> LeaseState:
        if self._holder(name) != token:
            return LeaseState.NOT_HELD
        self._held[name] = (token, self._clock() + lease_seconds)
        return LeaseState.HELD

    async def release(self, name: str, token: str) -> None:
        if self._holder(name) == token:
            del self._held[name]


# Take the key if it is free; if it is already ours, extend it. KEYS[1] key; ARGV: token, lease_ms. 1 = held, 0 = someone else.
_ACQUIRE = """
local current = redis.call('get', KEYS[1])
if current == false then
  redis.call('set', KEYS[1], ARGV[1], 'PX', tonumber(ARGV[2]))
  return 1
elseif current == ARGV[1] then
  redis.call('pexpire', KEYS[1], tonumber(ARGV[2]))
  return 1
end
return 0
"""
# Extend only our own lease. A missing key is NOT recreated: a leader whose lease ran out must go back through `acquire`.
_RENEW = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('pexpire', KEYS[1], tonumber(ARGV[2])) else return 0 end"
_RELEASE = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"


class RedisLeaderLease:
    def __init__(self, provider: RedisProvider) -> None:
        self._provider = provider

    @staticmethod
    def _key(name: str) -> str:
        return f"{KEY_PREFIX}leader:{name}"

    async def _run(self, script: str, name: str, *args: str | int) -> int | None:
        client = await self._provider.client()
        if client is None:
            return None
        try:
            return int(await client.eval(script, 1, self._key(name), *args))
        except Exception:
            logger.warning("leader lease store unavailable", exc_info=True)
            self._provider.mark_down()
            return None

    @staticmethod
    def _ms(lease_seconds: float) -> int:
        return max(1, int(lease_seconds * 1000))

    async def acquire(self, name: str, token: str, lease_seconds: float) -> LeaseState:
        result = await self._run(_ACQUIRE, name, token, self._ms(lease_seconds))
        return LeaseState.UNKNOWN if result is None else LeaseState.HELD if result == 1 else LeaseState.NOT_HELD

    async def renew(self, name: str, token: str, lease_seconds: float) -> LeaseState:
        result = await self._run(_RENEW, name, token, self._ms(lease_seconds))
        return LeaseState.UNKNOWN if result is None else LeaseState.HELD if result == 1 else LeaseState.NOT_HELD

    async def release(self, name: str, token: str) -> None:
        await self._run(_RELEASE, name, token)  # best effort: the lease expires by itself


def new_token() -> str:
    return uuid.uuid4().hex


Work = Callable[[], Awaitable[None]]
Hook = Callable[[bool], None]


async def run_as_leader(
    lease: LeaderLease,
    name: str,
    work: Work,
    *,
    lease_seconds: float,
    fail_open: bool = True,
    stop: asyncio.Event | None = None,
    token: str | None = None,
    on_change: Hook | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> None:
    """
    Run `work()` only while this copy holds the lease `name`; wait as a standby otherwise. Returns when `stop` is set.

    `work` must run until cancelled and clean up in a `finally` (it is cancelled the moment the lease is lost, so two copies never
    work together for longer than the renewal gap). If `work` ends by itself or raises, that propagates: a crashed worker must
    crash the process, not be restarted silently inside it. `on_change(True/False)` reports leadership gained and lost.
    """
    stop = stop or asyncio.Event()
    token = token or new_token()
    interval = max(0.05, lease_seconds / 3)

    async def pause(seconds: float) -> None:
        sleeper = asyncio.ensure_future(sleep(seconds))
        stopper = asyncio.ensure_future(stop.wait())
        try:
            await asyncio.wait({sleeper, stopper}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            sleeper.cancel()
            stopper.cancel()

    def notify(leader: bool) -> None:
        if on_change is not None:
            on_change(leader)

    try:
        while not stop.is_set():
            state = await lease.acquire(name, token, lease_seconds)
            if state is LeaseState.NOT_HELD or (state is LeaseState.UNKNOWN and not fail_open):
                await pause(interval)
                continue
            if state is LeaseState.UNKNOWN:
                logger.warning("leader lease store unreachable: starting %s anyway (fail open)", name)
            logger.info("%s: this copy is the leader", name)
            notify(True)
            task = asyncio.ensure_future(work())
            try:
                while not stop.is_set():
                    await pause(interval)
                    if task.done():
                        task.result()  # raises the worker's own error
                        return
                    if stop.is_set():
                        break
                    if await lease.renew(name, token, lease_seconds) is LeaseState.NOT_HELD:
                        logger.error("%s: the lease was lost, stopping work and going back to standby", name)
                        break
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                notify(False)
            if not stop.is_set():
                await pause(interval)  # let the new leader settle before contending again
    finally:
        await lease.release(name, token)  # on stop, on a crash of the work, on cancellation: a standby takes over at once
