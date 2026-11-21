"""
The leader lease (`agents_platform/leader.py`) and the automation worker's use of it (tracker B2).

Time is a hand-moved clock and sleeps are a few milliseconds, so nothing here waits for a real lease to run out. The Redis tests
use the real scripts on a real Redis (opt-in through TEST_REDIS_URL).
"""
from __future__ import annotations

import asyncio

import pytest

from app.agents_platform.infra.redis import RedisProvider
from app.agents_platform.leader import (
    InMemoryLeaderLease,
    LeaseState,
    RedisLeaderLease,
    new_token,
    run_as_leader,
)
from app.core.metrics import AUTOMATION_LEADER
from tests.redis_helpers import fresh_provider, needs_redis

NAME = "worker"
LEASE = 30.0


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


async def quick(_seconds: float) -> None:
    await asyncio.sleep(0.005)


# --- the in-memory lease ----------------------------------------------------------------------------------------------


async def test_the_first_copy_takes_the_lease_and_the_second_is_refused():
    lease = InMemoryLeaderLease(Clock())
    assert await lease.acquire(NAME, "a", LEASE) is LeaseState.HELD
    assert await lease.acquire(NAME, "b", LEASE) is LeaseState.NOT_HELD
    assert await lease.acquire(NAME, "a", LEASE) is LeaseState.HELD, "asking again as the holder is not a conflict"


async def test_a_lease_that_ran_out_can_be_taken_by_another_copy():
    clock = Clock()
    lease = InMemoryLeaderLease(clock)
    await lease.acquire(NAME, "a", LEASE)
    clock.now += LEASE - 1
    assert await lease.acquire(NAME, "b", LEASE) is LeaseState.NOT_HELD
    clock.now += 2
    assert await lease.acquire(NAME, "b", LEASE) is LeaseState.HELD


async def test_only_the_holder_can_renew_and_an_expired_holder_cannot_take_it_back_by_renewing():
    clock = Clock()
    lease = InMemoryLeaderLease(clock)
    await lease.acquire(NAME, "a", LEASE)
    assert await lease.renew(NAME, "b", LEASE) is LeaseState.NOT_HELD
    clock.now += LEASE - 1
    assert await lease.renew(NAME, "a", LEASE) is LeaseState.HELD
    clock.now += LEASE - 1
    assert await lease.acquire(NAME, "b", LEASE) is LeaseState.NOT_HELD, "the renewal extended it"
    clock.now += 5
    assert await lease.renew(NAME, "a", LEASE) is LeaseState.NOT_HELD, "once it ran out it is gone: go back through acquire"
    assert await lease.acquire(NAME, "b", LEASE) is LeaseState.HELD


async def test_only_the_holder_can_release():
    lease = InMemoryLeaderLease(Clock())
    await lease.acquire(NAME, "a", LEASE)
    await lease.release(NAME, "b")
    assert await lease.acquire(NAME, "b", LEASE) is LeaseState.NOT_HELD
    await lease.release(NAME, "a")
    assert await lease.acquire(NAME, "b", LEASE) is LeaseState.HELD


async def test_leases_with_different_names_do_not_interfere():
    lease = InMemoryLeaderLease(Clock())
    assert await lease.acquire("one", "a", LEASE) is LeaseState.HELD
    assert await lease.acquire("two", "b", LEASE) is LeaseState.HELD


def test_every_copy_gets_its_own_token():
    assert len({new_token() for _ in range(100)}) == 100


# --- the Redis lease --------------------------------------------------------------------------------------------------


@needs_redis
async def test_the_redis_lease_has_the_same_rules_across_two_clients():
    async with fresh_provider() as one, fresh_provider() as two:
        a, b = RedisLeaderLease(one), RedisLeaderLease(two)
        name = f"test-{new_token()}"
        assert await a.acquire(name, "a", LEASE) is LeaseState.HELD
        assert await b.acquire(name, "b", LEASE) is LeaseState.NOT_HELD
        assert await a.acquire(name, "a", LEASE) is LeaseState.HELD
        assert await b.renew(name, "b", LEASE) is LeaseState.NOT_HELD
        assert await a.renew(name, "a", LEASE) is LeaseState.HELD
        await b.release(name, "b")
        assert await b.acquire(name, "b", LEASE) is LeaseState.NOT_HELD, "a non-holder cannot release"
        await a.release(name, "a")
        assert await b.acquire(name, "b", LEASE) is LeaseState.HELD
        await b.release(name, "b")


@needs_redis
async def test_a_redis_lease_expires_by_itself_and_an_expired_holder_cannot_renew_it_back():
    async with fresh_provider() as one, fresh_provider() as two:
        a, b = RedisLeaderLease(one), RedisLeaderLease(two)
        name = f"test-{new_token()}"
        assert await a.acquire(name, "a", 0.2) is LeaseState.HELD
        await asyncio.sleep(0.4)
        assert await a.renew(name, "a", 0.2) is LeaseState.NOT_HELD
        assert await b.acquire(name, "b", LEASE) is LeaseState.HELD
        await b.release(name, "b")


async def test_an_unreachable_redis_is_unknown_never_held_or_lost():
    lease = RedisLeaderLease(RedisProvider("redis://127.0.0.1:1/0", cooldown_seconds=30.0))
    assert await lease.acquire(NAME, "a", LEASE) is LeaseState.UNKNOWN
    assert await lease.renew(NAME, "a", LEASE) is LeaseState.UNKNOWN
    await lease.release(NAME, "a")  # best effort: does not raise


# --- running work as the leader ---------------------------------------------------------------------------------------


class Worker:
    """A unit of work that records how many copies of it run at once."""

    def __init__(self) -> None:
        self.active = 0
        self.peak = 0
        self.started = 0
        self.cancelled = 0

    def make(self):
        async def work() -> None:
            self.active += 1
            self.started += 1
            self.peak = max(self.peak, self.active)
            try:
                await asyncio.Future()
            except asyncio.CancelledError:
                self.cancelled += 1
                raise
            finally:
                self.active -= 1

        return work


async def until(condition, *, seconds: float = 3.0) -> None:
    async with asyncio.timeout(seconds):
        while not condition():
            await asyncio.sleep(0.005)


def start(lease, work, *, stop=None, **kwargs) -> asyncio.Task:
    return asyncio.ensure_future(
        run_as_leader(lease, NAME, work, lease_seconds=LEASE, stop=stop or asyncio.Event(), sleep=quick, **kwargs)
    )


async def finish(*tasks: asyncio.Task) -> None:
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def test_two_copies_sharing_a_lease_never_work_at_the_same_time():
    lease, worker = InMemoryLeaderLease(), Worker()
    first, second = start(lease, worker.make()), start(lease, worker.make())
    await until(lambda: worker.started >= 1)
    await asyncio.sleep(0.15)  # many renewal rounds, during which the standby keeps asking
    assert worker.active == 1 and worker.peak == 1
    await finish(first, second)


async def test_a_standby_takes_over_when_the_leader_stops_cleanly_and_the_old_leader_stops_working():
    lease, worker = InMemoryLeaderLease(), Worker()
    stop_first = asyncio.Event()
    first, second = start(lease, worker.make(), stop=stop_first), start(lease, worker.make())
    await until(lambda: worker.started == 1)
    stop_first.set()
    await asyncio.wait_for(first, 3)  # returns when stopped
    await until(lambda: worker.started == 2)
    assert worker.active == 1 and worker.peak == 1 and worker.cancelled == 1
    await finish(second)
    assert worker.active == 0


async def test_a_standby_takes_over_after_the_lease_runs_out_when_the_leader_died_without_releasing():
    clock = Clock()
    lease = InMemoryLeaderLease(clock)
    worker = Worker()

    first = start(lease, worker.make())
    await until(lambda: worker.started == 1)
    first.cancel()  # hard stop; the lease is still recorded as held
    await asyncio.gather(first, return_exceptions=True)
    # run_as_leader releases in its finally; put the dead holder's lease back, as a crash would have left it
    await lease.acquire(NAME, "dead-process", LEASE)

    standby = start(lease, worker.make())
    await asyncio.sleep(0.1)
    assert worker.started == 1, "while the dead holder's lease is valid the standby must wait"
    clock.now += LEASE + 1
    await until(lambda: worker.started == 2)
    await finish(standby)


async def test_a_leader_that_loses_its_lease_stops_working_and_goes_back_to_standby():
    lease, worker, changes = InMemoryLeaderLease(), Worker(), []
    task = start(lease, worker.make(), token="me", on_change=changes.append)
    await until(lambda: worker.active == 1)
    await lease.release(NAME, "me")
    await lease.acquire(NAME, "usurper", LEASE)  # someone else now holds it
    await until(lambda: worker.cancelled == 1)
    assert worker.active == 0 and changes[:2] == [True, False]
    assert await lease.acquire(NAME, "usurper", LEASE) is LeaseState.HELD
    await finish(task)


async def test_a_copy_that_lost_its_lease_can_lead_again_when_the_lease_is_free():
    lease, worker = InMemoryLeaderLease(), Worker()
    task = start(lease, worker.make(), token="me")
    await until(lambda: worker.started == 1)
    await lease.release(NAME, "me")
    await lease.acquire(NAME, "usurper", LEASE)
    await until(lambda: worker.cancelled == 1)
    await lease.release(NAME, "usurper")
    await until(lambda: worker.started == 2)
    await finish(task)


async def test_work_that_crashes_crashes_the_runner_and_gives_the_lease_up():
    lease = InMemoryLeaderLease()

    async def boom() -> None:
        raise RuntimeError("rabbit is down")

    task = start(lease, boom)
    with pytest.raises(RuntimeError, match="rabbit is down"):
        await asyncio.wait_for(task, 3)
    assert await lease.acquire(NAME, "another", LEASE) is LeaseState.HELD, "a crashed leader must not keep the lease"


async def test_stop_cancels_the_work_releases_the_lease_and_reports_the_change():
    lease, worker, changes = InMemoryLeaderLease(), Worker(), []
    stop = asyncio.Event()
    task = start(lease, worker.make(), stop=stop, token="me", on_change=changes.append)
    await until(lambda: worker.active == 1)
    stop.set()
    await asyncio.wait_for(task, 3)
    assert worker.active == 0 and worker.cancelled == 1 and changes == [True, False]
    assert await lease.acquire(NAME, "next", LEASE) is LeaseState.HELD


async def test_a_standby_that_is_stopped_returns_without_ever_working():
    lease, worker = InMemoryLeaderLease(), Worker()
    await lease.acquire(NAME, "someone-else", LEASE)
    stop = asyncio.Event()
    task = start(lease, worker.make(), stop=stop)
    await asyncio.sleep(0.05)
    stop.set()
    await asyncio.wait_for(task, 3)
    assert worker.started == 0


class FlakyStore(InMemoryLeaderLease):
    """A lease whose store can be switched off: every answer is UNKNOWN while it is."""

    def __init__(self) -> None:
        super().__init__()
        self.down = False

    async def acquire(self, name, token, lease_seconds):
        return LeaseState.UNKNOWN if self.down else await super().acquire(name, token, lease_seconds)

    async def renew(self, name, token, lease_seconds):
        return LeaseState.UNKNOWN if self.down else await super().renew(name, token, lease_seconds)


async def test_with_the_store_down_at_start_a_copy_leads_anyway_when_fail_open():
    lease, worker = FlakyStore(), Worker()
    lease.down = True
    task = start(lease, worker.make(), fail_open=True)
    await until(lambda: worker.active == 1)
    await finish(task)


async def test_with_the_store_down_at_start_a_copy_waits_when_fail_closed_and_leads_once_it_is_back():
    lease, worker = FlakyStore(), Worker()
    lease.down = True
    task = start(lease, worker.make(), fail_open=False)
    await asyncio.sleep(0.1)
    assert worker.started == 0
    lease.down = False
    await until(lambda: worker.active == 1)
    await finish(task)


async def test_a_leader_keeps_working_through_a_store_outage():
    lease, worker = FlakyStore(), Worker()
    task = start(lease, worker.make(), fail_open=False)
    await until(lambda: worker.active == 1)
    lease.down = True
    await asyncio.sleep(0.15)
    assert worker.active == 1 and worker.cancelled == 0, "an unknown answer is not a lost lease"
    await finish(task)


# --- the automation worker -------------------------------------------------------------------------------------------


async def test_the_worker_reports_leadership_on_its_gauge_and_works_only_as_leader():
    from app.workers import automation

    lease, worker = InMemoryLeaderLease(), Worker()
    stop = asyncio.Event()
    await lease.acquire(automation.LEASE_NAME, "other-copy", LEASE)
    task = asyncio.ensure_future(automation.run(lease, worker.make(), stop=stop, sleep=quick))
    await asyncio.sleep(0.1)
    assert AUTOMATION_LEADER._value.get() == 0 and worker.started == 0, "a standby is not the leader"
    await lease.release(automation.LEASE_NAME, "other-copy")
    await until(lambda: worker.active == 1)
    assert AUTOMATION_LEADER._value.get() == 1
    stop.set()
    await asyncio.wait_for(task, 5)
    assert AUTOMATION_LEADER._value.get() == 0 and worker.active == 0


def test_the_worker_uses_the_redis_lease_with_the_redis_store_and_a_local_one_otherwise(monkeypatch, caplog):
    from app.ai.config import ai_settings
    from app.workers import automation

    monkeypatch.setattr(ai_settings, "AI_PLATFORM_STORE", "redis")
    assert isinstance(automation.build_lease(), RedisLeaderLease)
    monkeypatch.setattr(ai_settings, "AI_PLATFORM_STORE", "memory")
    with caplog.at_level("WARNING"):
        assert isinstance(automation.build_lease(), InMemoryLeaderLease)
    assert "exactly one automation worker" in caplog.text


def test_the_lease_settings_are_bounded_and_default_to_failover_that_fails_open():
    from app.ai.config import AISettings

    defaults = AISettings(_env_file=None)
    assert defaults.AI_AUTOMATION_LEASE_SECONDS == 30.0 and defaults.AI_AUTOMATION_LEASE_FAIL_OPEN is True
    for bad in (0.5, 5000):
        with pytest.raises(ValueError):
            AISettings(_env_file=None, AI_AUTOMATION_LEASE_SECONDS=bad)


class _FakeQueue:
    def __init__(self) -> None:
        self.consuming = False

    async def bind(self, exchange, routing_key):
        pass

    async def consume(self, callback):
        self.consuming = True


class _FakeChannel:
    def __init__(self, queue) -> None:
        self.queue = queue

    async def set_qos(self, prefetch_count):
        pass

    async def declare_exchange(self, *args, **kwargs):
        return object()

    async def declare_queue(self, *args, **kwargs):
        return self.queue


class _FakeConnection:
    def __init__(self, queue) -> None:
        self.queue, self.closed = queue, False

    async def channel(self):
        return _FakeChannel(self.queue)

    async def close(self):
        self.closed = True


async def test_the_worker_stops_taking_ticks_the_moment_it_is_cancelled(monkeypatch):
    """A copy that lost the lease is cancelled; if its broker connection stayed open it would keep consuming and double-fire rules."""
    from app.workers import automation

    queue = _FakeQueue()
    connection = _FakeConnection(queue)

    async def connect(*args, **kwargs):
        return connection

    monkeypatch.setattr(automation.aio_pika, "connect_robust", connect)
    task = asyncio.ensure_future(automation.consume())
    await until(lambda: queue.consuming)
    assert not connection.closed
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert connection.closed
