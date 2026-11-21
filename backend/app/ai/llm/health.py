"""
Per-model circuit breaker, so a failing model is skipped instead of costing a timeout on every request.

    closed     calls flow; consecutive failures are counted, a success resets the count
    open       after `failure_threshold` consecutive failures: calls are refused for `cooldown_seconds`
    half_open  after the cool-down ONE probe call is let through: success closes, failure re-opens for another cool-down

State is in-process (one dict per worker process), which is deliberate: a breaker protects this process's latency, and
each process learning a provider is down after `failure_threshold` calls costs at most that many slow calls per
process per cool-down. Sharing it through Redis would add a network round trip to every model call (doc 20, MR3).

A probe whose outcome is never recorded (the request was cancelled mid-call) would otherwise hold the breaker half-open
forever, so a probe older than one cool-down is replaced by a new one.

The clock is injected (monotonic by default) so every transition is tested without sleeping. No locks: the service runs
on one asyncio loop per process and no method awaits.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum


class BreakerState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class _Entry:
    state: BreakerState = BreakerState.CLOSED
    failures: int = 0
    opened_at: float = 0.0
    probe_at: float = 0.0


Transition = Callable[[str, BreakerState], None]


class CircuitBreaker:
    def __init__(
        self,
        *,
        failure_threshold: int,
        cooldown_seconds: float,
        clock: Callable[[], float] = time.monotonic,
        on_transition: Transition | None = None,
    ) -> None:
        if failure_threshold < 1 or cooldown_seconds <= 0:
            raise ValueError("a circuit breaker needs failure_threshold >= 1 and cooldown_seconds > 0")
        self._threshold = failure_threshold
        self._cooldown = cooldown_seconds
        self._clock = clock
        self._on_transition = on_transition
        self._entries: dict[str, _Entry] = {}

    def _entry(self, key: str) -> _Entry:
        return self._entries.setdefault(key, _Entry())

    def _move(self, key: str, entry: _Entry, state: BreakerState) -> None:
        if entry.state is not state:
            entry.state = state
            if self._on_transition is not None:
                self._on_transition(key, state)

    def state(self, key: str) -> BreakerState:
        entry = self._entries.get(key)
        return entry.state if entry is not None else BreakerState.CLOSED

    def allow(self, key: str) -> bool:
        """Whether a call to `key` may be sent now. Letting a half-open probe through is itself a state change."""
        entry = self._entry(key)
        now = self._clock()
        if entry.state is BreakerState.CLOSED:
            return True
        if entry.state is BreakerState.OPEN:
            if now - entry.opened_at < self._cooldown:
                return False
            self._move(key, entry, BreakerState.HALF_OPEN)
            entry.probe_at = now
            return True
        # half-open: one probe at a time, unless the last one was never recorded (it started a cool-down ago)
        if now - entry.probe_at >= self._cooldown:
            entry.probe_at = now
            return True
        return False

    def record_success(self, key: str) -> None:
        entry = self._entry(key)
        entry.failures = 0
        self._move(key, entry, BreakerState.CLOSED)

    def record_failure(self, key: str) -> None:
        """A failed or timed-out call. In half-open the probe failed: open again for a full cool-down."""
        entry = self._entry(key)
        now = self._clock()
        if entry.state is BreakerState.HALF_OPEN:
            entry.opened_at = now
            self._move(key, entry, BreakerState.OPEN)
            return
        if entry.state is BreakerState.OPEN:
            return  # a call that started before the breaker opened; the cool-down already runs
        entry.failures += 1
        if entry.failures >= self._threshold:
            entry.opened_at = now
            self._move(key, entry, BreakerState.OPEN)

    def snapshot(self) -> dict[str, dict[str, object]]:
        """Every model seen so far, for the admin page: state and consecutive failures."""
        return {key: {"state": e.state.value, "failures": e.failures} for key, e in sorted(self._entries.items())}
