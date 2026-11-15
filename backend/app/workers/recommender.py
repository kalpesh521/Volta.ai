"""
Recommender worker (ambient agent, tracker 4.4): daily recommendations per household, plus a run after a major event.

    python -m app.workers.recommender            # run until SIGTERM
    python -m app.workers.recommender --once     # one pass, then exit (cron, manual catch-up)

Every `AI_RECOMMENDER_INTERVAL_SECONDS` a pass looks for homes that have no run for today's local day (and homes with a
fresh major-event notification and no event run today), takes at most `AI_RECOMMENDER_BATCH_SIZE` of them, and works on
`AI_RECOMMENDER_CONCURRENCY` at a time. One home's failure or timeout is that home's outcome and never stops the pass.
A pass that filled its batch runs again at once, so a large fleet drains without waiting out the interval.

Idempotent: a finished run leaves a marker (`recommender_runs`, unique per home and run key), so restarting the worker, or
running two, never produces a second set of recommendations for the same home and day. Two replicas are therefore correct,
but they can both start on the same home and waste a model call; run ONE replica unless homes are partitioned (tracker 5.2).

SIGTERM stops the pass from starting new homes, lets the ones in flight finish, then exits.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta

from app.agents_platform.ambient.batch import PassSummary, run_bounded
from app.agents_platform.ambient.common import (
    Clock,
    HouseholdTarget,
    local_day,
    open_energy_service,
    service_zone,
    session_scope,
    utcnow,
)
from app.agents_platform.ambient.narration import narrator_from_settings
from app.agents_platform.ambient.recommender.runner import JOB, RecommenderRunner
from app.agents_platform.ambient.recommender.service import RecommendationService
from app.agents_platform.ambient.recommender.sources import due_after_events, due_daily
from app.ai.config import AISettings, ai_settings
from app.core.config import settings
from app.core.logging_config import configure_logging
from app.core.metrics import AMBIENT_PASS_SECONDS, start_worker_metrics_server
from app.core.telemetry import configure_telemetry, shutdown_telemetry

logger = logging.getLogger("volta.recommender.worker")

Item = tuple[HouseholdTarget, bool]  # (home, is this the event-driven run)


class RecommenderWorker:
    def __init__(
        self,
        runner_factory: Callable[[], RecommenderRunner],
        config: AISettings,
        *,
        session=session_scope,
        clock: Clock = utcnow,
        stop: asyncio.Event | None = None,
    ) -> None:
        self._runner_factory = runner_factory
        self._config = config
        self._session = session
        self._clock = clock
        self.stop = stop or asyncio.Event()
        self._zone = service_zone(config.AI_AMBIENT_TIMEZONE)
        self._last_purge: date | None = None

    async def select(self, now: datetime) -> list[Item]:
        """The homes to work on in this pass: event runs first (they are time-sensitive), then the daily backlog."""
        cfg, day = self._config, local_day(now, self._zone)
        batch: list[Item] = []
        async with self._session() as db:
            if cfg.AI_RECOMMENDER_EVENT_RUNS_ENABLED:
                since = now - timedelta(seconds=2 * cfg.AI_RECOMMENDER_INTERVAL_SECONDS)
                events = await due_after_events(
                    db, since=since, run_key=f"{day.isoformat()}:event", limit=cfg.AI_RECOMMENDER_BATCH_SIZE
                )
                batch.extend((t, True) for t in events)
            room = cfg.AI_RECOMMENDER_BATCH_SIZE - len(batch)
            if room > 0:
                batch.extend((t, False) for t in await due_daily(db, run_key=day.isoformat(), limit=room))
        return batch

    async def run_pass(self) -> tuple[PassSummary, int]:
        """One pass. Returns the outcomes and how many homes were selected (a full batch means more may be waiting)."""
        started = time.perf_counter()
        now = self._clock()
        items = await self.select(now)
        runner = self._runner_factory()  # a fresh runner per pass: the model-call cap is per pass

        async def handle(item: Item) -> str:
            target, event = item
            async with self._session() as db:
                return (await runner.run(db, target, event=event)).outcome

        summary = await run_bounded(
            items,
            handle,
            job=JOB,
            concurrency=self._config.AI_RECOMMENDER_CONCURRENCY,
            timeout_seconds=self._config.AI_RECOMMENDER_HOUSEHOLD_TIMEOUT_SECONDS,
            stop=self.stop,
            label=lambda item: item[0].household_id,
        )
        await self._purge_once_a_day(now)
        AMBIENT_PASS_SECONDS.labels(job=JOB).observe(time.perf_counter() - started)
        if items:
            logger.info("recommender pass: %d homes %s in %.1fs", len(items), summary.as_dict(), time.perf_counter() - started)
        return summary, len(items)

    async def _purge_once_a_day(self, now: datetime) -> None:
        day = local_day(now, self._zone)
        if self._last_purge == day:
            return
        try:
            async with self._session() as db:
                recs, runs = await RecommendationService(db, clock=lambda: now).purge(self._config.AI_RECOMMENDER_RETENTION_DAYS)
            self._last_purge = day
            if recs or runs:
                logger.info("recommender retention removed %d recommendations and %d run markers", recs, runs)
        except Exception:  # noqa: BLE001 - housekeeping must never stop the worker; it is retried on the next pass
            logger.exception("recommender retention sweep failed")

    async def serve(self) -> None:
        interval = self._config.AI_RECOMMENDER_INTERVAL_SECONDS
        while not self.stop.is_set():
            selected = 0
            try:
                _, selected = await self.run_pass()
            except Exception:  # noqa: BLE001 - a database blip must not end the worker; the next pass is a fresh try
                logger.exception("recommender pass failed")
            if selected >= self._config.AI_RECOMMENDER_BATCH_SIZE and not self.stop.is_set():
                continue  # the batch was full: more homes are probably waiting
            try:
                await asyncio.wait_for(self.stop.wait(), timeout=interval)
            except asyncio.TimeoutError:
                pass


async def _main(once: bool) -> int:
    async with open_energy_service() as energy:

        def runner_factory() -> RecommenderRunner:
            return RecommenderRunner(energy=energy, narrator=narrator_from_settings(ai_settings), settings=ai_settings)

        worker = RecommenderWorker(runner_factory, ai_settings)
        if once:
            summary, _ = await worker.run_pass()
            return 1 if summary.errors else 0
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, worker.stop.set)
        logger.info("recommender worker started (interval %ss, batch %d)", ai_settings.AI_RECOMMENDER_INTERVAL_SECONDS, ai_settings.AI_RECOMMENDER_BATCH_SIZE)
        await worker.serve()
        logger.info("recommender worker stopped")
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.workers.recommender", description=__doc__.split("\n\n")[0])
    parser.add_argument("--once", action="store_true", help="run one pass and exit (non-zero if any home failed)")
    args = parser.parse_args(argv)
    configure_logging(settings.LOG_LEVEL, json_logs=settings.LOG_JSON)
    configure_telemetry(settings, service_name="volta-recommender")
    start_worker_metrics_server(settings.WORKER_METRICS_PORT)
    try:
        return asyncio.run(_main(args.once))
    finally:
        shutdown_telemetry()


if __name__ == "__main__":
    raise SystemExit(main())
