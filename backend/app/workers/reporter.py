"""
Reporter (ambient batch agent, tracker 4.4): one weekly or monthly report per household. A one-shot job for cron.

    python -m app.workers.reporter --period weekly            # the last complete Monday-to-Sunday week
    python -m app.workers.reporter --period monthly           # the last complete calendar month
    python -m app.workers.reporter --period weekly --as-of 2026-11-16        # as if run on that local date
    python -m app.workers.reporter --period monthly --household-id home_x    # one home (re-run after a fix)

`--loop` keeps it running instead (the `reporter-scheduler` compose service, started by `docker compose up`): every
`AI_REPORTER_SCHEDULE_INTERVAL_SECONDS` it fills the last complete week and month for every home that lacks them, so a
report goes out within the hour after Sunday ends, and a stack that was down catches up when it starts again.

    python -m app.workers.reporter --loop

Or schedule the one-shot form outside the app, after the period has ended in the service's zone (`AI_AMBIENT_TIMEZONE`, Asia/Kolkata by
default): for example every Monday 01:00 for `weekly` and the 1st of the month at 02:00 for `monthly`. With compose:

    docker compose --profile reports run --rm reporter python -m app.workers.reporter --period weekly

Idempotent per home and period: a stored report is never regenerated (unique `household_id, kind, period start`), so a
cron that fires twice, or a rerun after a crash, only fills what is missing. Homes are read in pages by household id (a
keyset cursor), at most `AI_REPORTER_BATCH_SIZE` per page and `AI_REPORTER_CONCURRENCY` at a time; one home's failure is its
own outcome. A home with no readings in the period is `no_data` and stores nothing. The exit status is 1 if any home
failed (so the scheduler notices) and 0 otherwise. At the end the retention rule runs (`AI_REPORTS_RETENTION_DAYS`).
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import time
from datetime import date

from app.agents_platform.ambient.batch import OUTCOME_ERROR, PassSummary, run_bounded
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
from app.agents_platform.ambient.reporter.periods import Period, PeriodKind, last_complete_period
from app.agents_platform.ambient.reporter.notify import ReportEmailer
from app.agents_platform.ambient.reporter.runner import JOB, ReporterRunner
from app.agents_platform.ambient.reporter.service import ReportService
from app.agents_platform.ambient.reporter.sources import homes_without_report
from app.ai.config import AISettings, ai_settings
from app.core.config import settings
from app.core.logging_config import configure_logging
from app.core.metrics import AMBIENT_PASS_SECONDS, start_worker_metrics_server
from app.core.telemetry import configure_telemetry, shutdown_telemetry

logger = logging.getLogger("volta.reporter.worker")


def period_for(kind: PeriodKind, config: AISettings, *, clock: Clock = utcnow, as_of: date | None = None) -> Period:
    """The last complete period as of `as_of` (a local date), or as of now in the service's zone."""
    today = as_of or local_day(clock(), service_zone(config.AI_AMBIENT_TIMEZONE))
    return last_complete_period(kind, today)


async def run_report_job(
    runner: ReporterRunner,
    period: Period,
    config: AISettings,
    *,
    session=session_scope,
    household_id: str | None = None,
    stop: asyncio.Event | None = None,
    clock: Clock = utcnow,
) -> PassSummary:
    """Generate the reports of `period` for every home that lacks one. Returns the outcome counts."""
    started = time.perf_counter()
    total = PassSummary()
    cursor: str | None = None
    while stop is None or not stop.is_set():
        async with session() as db:
            page = await homes_without_report(db, period, after=cursor, limit=config.AI_REPORTER_BATCH_SIZE, household_id=household_id)
        if not page:
            break
        if cursor is not None and min(target.household_id for target in page) <= cursor:
            # A page must lie entirely after the cursor. If it does not, the query is not honouring it and the next page would be
            # the same one: stop, loudly, and fail the exit status, instead of looping for ever (4.4i).
            logger.error("reporter paging did not advance past the cursor (%s); stopping instead of repeating the page", cursor)
            total.outcomes[OUTCOME_ERROR] += 1
            break
        cursor = page[-1].household_id

        async def handle(target: HouseholdTarget) -> str:
            async with session() as db:
                return (await runner.run(db, target, period)).outcome

        summary = await run_bounded(
            page,
            handle,
            job=JOB,
            concurrency=config.AI_REPORTER_CONCURRENCY,
            timeout_seconds=config.AI_RECOMMENDER_HOUSEHOLD_TIMEOUT_SECONDS * 2,  # a report reads up to 62 days of history
            stop=stop,
            label=lambda t: t.household_id,
        )
        total.outcomes.update(summary.outcomes)
        if len(page) < config.AI_REPORTER_BATCH_SIZE:
            break
    try:
        async with session() as db:
            removed = await ReportService(db, clock=clock).purge(config.AI_REPORTS_RETENTION_DAYS)
        if removed:
            logger.info("report retention removed %d reports", removed)
    except Exception:  # noqa: BLE001 - housekeeping must not fail the job
        logger.exception("report retention sweep failed")
    AMBIENT_PASS_SECONDS.labels(job=JOB).observe(time.perf_counter() - started)
    logger.info("reporter %s %s: %s in %.1fs", period.kind.value, period.key, total.as_dict(), time.perf_counter() - started)
    return total


async def run_schedule_pass(
    runner: ReporterRunner,
    config: AISettings,
    *,
    session=session_scope,
    stop: asyncio.Event | None = None,
    clock: Clock = utcnow,
) -> dict[PeriodKind, PassSummary]:
    """One scheduler tick: the last complete week, then the last complete month, for every home that lacks them."""
    results: dict[PeriodKind, PassSummary] = {}
    for kind in (PeriodKind.WEEKLY, PeriodKind.MONTHLY):
        if stop is not None and stop.is_set():
            break
        results[kind] = await run_report_job(
            runner, period_for(kind, config, clock=clock), config, session=session, stop=stop, clock=clock
        )
    return results


async def serve_schedule(
    runner: ReporterRunner, config: AISettings, stop: asyncio.Event, *, session=session_scope, clock: Clock = utcnow
) -> None:
    """Run `run_schedule_pass` now and then every `AI_REPORTER_SCHEDULE_INTERVAL_SECONDS` until `stop` is set."""
    interval = config.AI_REPORTER_SCHEDULE_INTERVAL_SECONDS
    logger.info("reporter scheduler started (every %ss, zone %s)", interval, config.AI_AMBIENT_TIMEZONE)
    while not stop.is_set():
        try:
            await run_schedule_pass(runner, config, session=session, stop=stop, clock=clock)
        except Exception:  # noqa: BLE001 - one failed tick (database restarting, say) must not end the scheduler
            logger.exception("reporter scheduler pass failed; retrying next interval")
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except asyncio.TimeoutError:
            pass
    logger.info("reporter scheduler stopped")


async def _main(args: argparse.Namespace) -> int:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    async with open_energy_service() as energy:
        runner = ReporterRunner(
            energy=energy, narrator=narrator_from_settings(ai_settings), settings=ai_settings, emailer=ReportEmailer()
        )
        if args.loop:
            await serve_schedule(runner, ai_settings, stop)
            return 0
        period = period_for(PeriodKind(args.period), ai_settings, as_of=args.as_of)
        summary = await run_report_job(runner, period, ai_settings, household_id=args.household_id, stop=stop)
    return 1 if summary.errors else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.workers.reporter", description=__doc__.split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--period", choices=[k.value for k in PeriodKind], help="one-shot: this period's reports, then exit")
    mode.add_argument("--loop", action="store_true", help="keep running: weekly and monthly reports as each period ends")
    parser.add_argument("--as-of", type=date.fromisoformat, default=None, help="local date to run as of (default: today)")
    parser.add_argument("--household-id", default=None, help="only this home")
    args = parser.parse_args(argv)
    configure_logging(settings.LOG_LEVEL, json_logs=settings.LOG_JSON)
    configure_telemetry(settings, service_name="volta-reporter")
    start_worker_metrics_server(settings.WORKER_METRICS_PORT)
    try:
        return asyncio.run(_main(args))
    finally:
        shutdown_telemetry()


if __name__ == "__main__":
    raise SystemExit(main())
