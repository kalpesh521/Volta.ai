"""
Alert worker: evaluates every completed home's alert rules once a minute, so alerts fire without anyone pressing "Check now".

    python -m app.workers.alerts            # run until SIGTERM
    python -m app.workers.alerts --once     # one pass, then exit

Each pass:

1. lists the completed homes, and for each (at most `ALERTS_CONCURRENCY` at a time, `ALERTS_HOUSEHOLD_TIMEOUT_SECONDS` each)
   runs one step of `domain/alerts.evaluate_home` on its latest reading (`ops/alerting.AlertEvaluator`). The step's state
   (sustain timers, latches, cooldowns, the day's expected kWh) is stored per home, so a restart loses nothing;
2. sends the non-critical emails that were held back by a user's quiet hours, once those have ended.

Missing-data rules (inverter_offline) are held, neither fired nor cleared by age, while the worker cannot tell an
inverter's silence from our own outage:

* for `ALERTS_STARTUP_GRACE_SECONDS` after the worker starts: when the whole stack comes back after a night off, this
  worker can be up before the simulator, the ingest worker and the connector pollers have delivered a fresh reading
  (on 2026-12-21 it judged an 11-hour gap 40 seconds before the first tick arrived);
* while every home that has ever reported is silent at once (at least two of them): one inverter going quiet is a
  problem at that home, all of them going quiet together is our ingest or connector pipeline.

Polling the latest reading once a minute (rather than consuming every tick) is enough for alerts whose shortest window is
5 minutes, keeps the cost per home flat whatever the telemetry rate, and still notices a home that stopped sending data
(which a tick consumer never could: no tick, no evaluation).

Singleton by design: the copies elect one leader with the same Redis lease as the automation worker
(`agents_platform/leader.py`); standbys take over within `AI_AUTOMATION_LEASE_SECONDS`. The partial unique index on open
alerts means even two leaders during a Redis outage cannot create duplicate alerts.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import time
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.ambient.batch import PassSummary, run_bounded
from app.agents_platform.ambient.common import Clock, open_energy_service, session_scope, utcnow
from app.agents_platform.leader import LeaderLease, run_as_leader
from app.core.config import settings
from app.core.exceptions import EnergyNotFoundError
from app.core.logging_config import configure_logging
from app.core.metrics import start_worker_metrics_server
from app.core.telemetry import configure_telemetry, shutdown_telemetry
from app.modules.assistant.domain.alerts import INVERTER_OFFLINE_AFTER_SECONDS
from app.modules.assistant.domain.freshness import stale_threshold_seconds
from app.modules.assistant.notifications.deliver import release_deferred_emails
from app.modules.assistant.ops.alerting import AlertEvaluator
from app.modules.energy.service import EnergyService
from app.modules.onboarding.models import SolarSystem
from app.modules.onboarding.repository import OnboardingRepository

logger = logging.getLogger("volta.alerts.worker")

JOB = "alerts"
LEASE_NAME = "alert-worker"

SessionScope = Callable[[], AbstractAsyncContextManager[AsyncSession]]


class AlertWorkerSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_prefix="ALERTS_")

    INTERVAL_SECONDS: float = Field(default=60.0, ge=5.0, le=3600.0)
    CONCURRENCY: int = Field(default=8, ge=1, le=64)
    HOUSEHOLD_TIMEOUT_SECONDS: float = Field(default=20.0, ge=1.0, le=300.0)
    # After start, how long missing-data alerts wait for the producers to resume (see the module docstring).
    STARTUP_GRACE_SECONDS: float = Field(default=900.0, ge=0.0, le=6 * 3600.0)


# A platform-wide silence needs at least this many reporting homes: with one home, its silence is that home's own.
PLATFORM_SILENCE_MIN_HOMES = 2


async def completed_homes(db: AsyncSession) -> list[str]:
    rows = await db.execute(
        select(SolarSystem.household_id).where(SolarSystem.is_complete.is_(True)).order_by(SolarSystem.household_id)
    )
    return [row[0] for row in rows.all()]


class AlertWorker:
    def __init__(
        self,
        energy: EnergyService,
        config: AlertWorkerSettings | None = None,
        *,
        session: SessionScope = session_scope,
        clock: Clock = utcnow,
        stop: asyncio.Event | None = None,
    ) -> None:
        self._energy = energy
        self._config = config or AlertWorkerSettings()
        self._session = session
        self._clock = clock
        self.stop = stop or asyncio.Event()
        self._started_at: datetime | None = None  # the first pass; the startup grace counts from it
        self._platform_silent = False

    def in_startup_grace(self, now: datetime) -> bool:
        if self._started_at is None:
            self._started_at = now
        return (now - self._started_at).total_seconds() < self._config.STARTUP_GRACE_SECONDS

    async def platform_silent(self, homes: list[str], now: datetime) -> bool:
        """
        True when every home that has ever reported has been silent long enough to look offline (and there are at least
        `PLATFORM_SILENCE_MIN_HOMES` of them). Stops at the first home with a recent reading, which is normally the first.
        """
        reporting = 0
        for household_id in homes:
            try:
                live = await self._energy.get_live(household_id)
            except EnergyNotFoundError:
                continue
            reporting += 1
            limit = max(INVERTER_OFFLINE_AFTER_SECONDS, stale_threshold_seconds(live.data_source, 0))
            if (now - live.timestamp).total_seconds() <= limit:
                return False
        return reporting >= PLATFORM_SILENCE_MIN_HOMES

    async def _judge_gaps(self, homes: list[str], now: datetime) -> bool:
        if self.in_startup_grace(now):
            return False
        try:
            silent = await self.platform_silent(homes, now)
        except Exception:  # noqa: BLE001 - when we cannot tell, judge as before rather than hold alerts indefinitely
            logger.exception("platform silence check failed")
            silent = False
        if silent != self._platform_silent:
            self._platform_silent = silent
            if silent:
                logger.warning("no home has sent a reading recently: holding inverter_offline (platform outage?)")
            else:
                logger.info("readings are arriving again: inverter_offline is judged per home")
        return not silent

    async def evaluate_home(self, household_id: str, now: datetime, *, judge_gaps: bool = True) -> str:
        async with self._session() as db:
            system = await OnboardingRepository(db).get_system_by_household(household_id)
            if system is None or not system.is_complete:
                return "skipped"
            rows = await AlertEvaluator(db, self._energy, clock=lambda: now).run(
                system, system.user_id, judge_gaps=judge_gaps
            )
        return "alerted" if rows else "quiet"

    async def run_pass(self) -> PassSummary:
        """One pass over every completed home, then the held-back emails. One home's failure never stops the pass."""
        started = time.perf_counter()
        now = self._clock()
        async with self._session() as db:
            homes = await completed_homes(db)
        judge_gaps = await self._judge_gaps(homes, now)
        summary = await run_bounded(
            homes,
            lambda household_id: self.evaluate_home(household_id, now, judge_gaps=judge_gaps),
            job=JOB,
            concurrency=self._config.CONCURRENCY,
            timeout_seconds=self._config.HOUSEHOLD_TIMEOUT_SECONDS,
            stop=self.stop,
        )
        try:
            async with self._session() as db:
                released = await release_deferred_emails(db, now)
            if released:
                logger.info("released %d emails held for quiet hours", released)
        except Exception:  # noqa: BLE001 - email housekeeping must never stop alerting; retried next pass
            logger.exception("releasing quiet-hours emails failed")
        if summary.total:
            logger.debug("alert pass: %s in %.1fs", summary.as_dict(), time.perf_counter() - started)
        return summary

    async def serve(self) -> None:
        """Pass, wait the interval, repeat; returns when `stop` is set. Runs until cancelled under the leader lease."""
        while not self.stop.is_set():
            try:
                await self.run_pass()
            except Exception:  # noqa: BLE001 - a database blip must not end the worker; the next pass is a fresh try
                logger.exception("alert pass failed")
            try:
                await asyncio.wait_for(self.stop.wait(), timeout=self._config.INTERVAL_SECONDS)
            except asyncio.TimeoutError:
                pass


def build_lease() -> LeaderLease:
    from app.workers.automation import build_lease as automation_lease

    return automation_lease()  # same store choice and warning as the automation worker


async def _serve_as_leader(stop: asyncio.Event, lease: LeaderLease | None = None) -> None:
    from app.ai.config import ai_settings

    async def work() -> None:
        async with open_energy_service() as energy:
            await AlertWorker(energy, stop=asyncio.Event()).serve()  # its own event: the lease cancels it on loss

    await run_as_leader(
        lease or build_lease(),
        LEASE_NAME,
        work,
        lease_seconds=ai_settings.AI_AUTOMATION_LEASE_SECONDS,
        fail_open=ai_settings.AI_AUTOMATION_LEASE_FAIL_OPEN,
        stop=stop,
    )


async def _main(once: bool) -> int:
    if once:
        # A one-off pass is run by hand on a stack that is already up: no startup grace, or it would never judge gaps.
        config = AlertWorkerSettings().model_copy(update={"STARTUP_GRACE_SECONDS": 0.0})
        async with open_energy_service() as energy:
            summary = await AlertWorker(energy, config).run_pass()
        return 1 if summary.errors else 0
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    logger.info("alert worker started (every %ss)", AlertWorkerSettings().INTERVAL_SECONDS)
    await _serve_as_leader(stop)
    logger.info("alert worker stopped")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.workers.alerts", description=__doc__.split("\n\n")[0])
    parser.add_argument("--once", action="store_true", help="run one pass and exit (non-zero if any home failed)")
    args = parser.parse_args(argv)
    configure_logging(settings.LOG_LEVEL, json_logs=settings.LOG_JSON)
    configure_telemetry(settings, service_name="volta-alert-worker")
    start_worker_metrics_server(settings.WORKER_METRICS_PORT)
    try:
        return asyncio.run(_main(args.once))
    finally:
        shutdown_telemetry()


if __name__ == "__main__":
    raise SystemExit(main())
