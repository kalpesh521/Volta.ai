"""
Bounded, failure-isolated batch execution shared by the Recommender worker and the Reporter run.

One household's problem (a timeout, an exception, a bad row) is that household's outcome and never stops the batch.
At most `concurrency` households are worked on at once, so a pass cannot open an unbounded number of database
sessions or model calls. A set `stop` event lets in-flight households finish and skips the rest (clean SIGTERM).
"""
from __future__ import annotations

import asyncio
import logging
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import TypeVar

from app.core.metrics import AMBIENT_IN_FLIGHT, AMBIENT_RUNS

logger = logging.getLogger("volta.ambient.batch")

T = TypeVar("T")

OUTCOME_ERROR = "error"
OUTCOME_TIMEOUT = "timeout"
OUTCOME_STOPPED = "stopped"


@dataclass
class PassSummary:
    outcomes: Counter[str] = field(default_factory=Counter)

    @property
    def total(self) -> int:
        return sum(self.outcomes.values())

    @property
    def errors(self) -> int:
        return self.outcomes[OUTCOME_ERROR] + self.outcomes[OUTCOME_TIMEOUT]

    def as_dict(self) -> dict[str, int]:
        return dict(self.outcomes)


async def run_bounded(
    targets: Sequence[T],
    handler: Callable[[T], Awaitable[str]],
    *,
    job: str,
    concurrency: int,
    timeout_seconds: float,
    stop: asyncio.Event | None = None,
    label: Callable[[T], str] = str,
) -> PassSummary:
    """Run `handler` for every target. `handler` returns the outcome name; an exception or a timeout is an outcome."""
    summary = PassSummary()
    gate = asyncio.Semaphore(max(1, concurrency))

    async def one(target: T) -> None:
        async with gate:
            if stop is not None and stop.is_set():
                summary.outcomes[OUTCOME_STOPPED] += 1  # not counted as a run: it will be picked up by the next pass
                return
            AMBIENT_IN_FLIGHT.labels(job=job).inc()
            try:
                outcome = await asyncio.wait_for(handler(target), timeout=timeout_seconds)
            except asyncio.TimeoutError:
                outcome = OUTCOME_TIMEOUT
                logger.warning("%s timed out after %.0fs for %s", job, timeout_seconds, label(target))
            except Exception:  # noqa: BLE001 - one household must never stop the batch
                outcome = OUTCOME_ERROR
                logger.exception("%s failed for %s", job, label(target))
            finally:
                AMBIENT_IN_FLIGHT.labels(job=job).dec()
            summary.outcomes[outcome] += 1
            AMBIENT_RUNS.labels(job=job, outcome=outcome).inc()

    await asyncio.gather(*(one(t) for t in targets))
    return summary
