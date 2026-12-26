"""
Connector worker: polls real inverters and publishes their readings on the simulator's route.

Every `CONNECTOR_POLL_TICK_SECONDS`:

1. **Claim** due connections (status active/error, a polling provider, `next_attempt_at <= now`) in one short transaction:
   `SELECT … FOR UPDATE SKIP LOCKED` on Postgres, then push `next_attempt_at` forward as a lease and commit. Another
   replica skips locked rows and, after the commit, sees the new `next_attempt_at`, so each connection is polled by one
   replica at a time. (SQLite in tests has no row locks; the lease alone is enough there.)
2. **Poll** each claimed connection, at most `CONNECTOR_MAX_CONCURRENCY` at once, with no transaction open: decrypt the
   credentials, `adapter.fetch_latest`, normalize every reading with the stored `CounterState`, publish the good payloads.
3. **Record** the outcome: success saves the counter state, capabilities and `last_success_at`, and schedules the next poll
   one interval later. Failure counts `consecutive_failures` and backs off exponentially (capped at `MAX_BACKOFF_S`); an
   auth failure (or credentials that no longer decrypt) sets `auth_failed` and stops polling until the user reconnects.
   If the user changed or removed the connection while it was being polled, the outcome is dropped.

The counter state is saved only after every payload was published, so a broker outage repeats the readings (the ingest
upsert is idempotent) instead of losing their energy.

Run from backend/:

    python -m app.workers.connectors
"""
from __future__ import annotations

import asyncio
import logging
import signal
import time
import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.connectors.adapters import PROVIDERS, get_adapter
from app.connectors.contracts import AdapterError, Capabilities
from app.connectors.models import (
    POLLED_STATUSES,
    STATUS_ACTIVE,
    STATUS_AUTH_FAILED,
    STATUS_ERROR,
    HomeDataConnection,
)
from app.connectors.normalizer import CounterState
from app.connectors.publisher import TelemetryPublisher, default_publisher
from app.connectors.secrets import CredentialsError, connector_key, decrypt_credentials
from app.connectors.service import (
    AdapterFactory,
    count_published,
    count_skipped,
    home_facts,
    normalize_checked,
    short_error,
)
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.logging_config import configure_logging
from app.core.metrics import (
    CONNECTOR_CONNECTIONS,
    CONNECTOR_POLL_SECONDS,
    CONNECTOR_POLLS,
    start_worker_metrics_server,
)
from app.modules.onboarding.models import SolarSystem

logger = logging.getLogger("volta.connectors.worker")

MAX_BACKOFF_S = 3600
# How long a claim holds a connection before another replica may take it (covers a hung vendor call).
MIN_LEASE_S = 120
POLLING_PROVIDERS = tuple(info.provider for info in PROVIDERS if info.supports_polling and info.available)

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def backoff_seconds(interval: int, failures: int, *, retryable: bool = True) -> int:
    """interval × 2^failures, capped. A non-retryable error waits the cap: polling sooner cannot fix it."""
    if not retryable:
        return MAX_BACKOFF_S
    return int(min(MAX_BACKOFF_S, max(interval, interval * (2 ** min(failures, 12)))))


@dataclass(frozen=True)
class Claim:
    id: uuid.UUID
    household_id: str
    provider: str
    encrypted_credentials: str | None
    counter_state: dict[str, Any] | None
    poll_interval_s: int
    consecutive_failures: int
    timezone: str | None = None


@dataclass
class CycleResult:
    claimed: int = 0
    succeeded: int = 0
    failed: int = 0
    published: int = 0


async def claim_due(session_factory: SessionFactory, *, now: datetime, limit: int) -> list[Claim]:
    async with session_factory() as session:
        stmt = (
            select(HomeDataConnection)
            .where(
                HomeDataConnection.status.in_(POLLED_STATUSES),
                HomeDataConnection.provider.in_(POLLING_PROVIDERS),
                HomeDataConnection.next_attempt_at.is_not(None),
                HomeDataConnection.next_attempt_at <= now,
            )
            .order_by(HomeDataConnection.next_attempt_at)
            .limit(limit)
        )
        if session.get_bind().dialect.name == "postgresql":
            stmt = stmt.with_for_update(skip_locked=True)
        rows = list((await session.execute(stmt)).scalars().all())
        claims: list[Claim] = []
        for row in rows:
            interval = max(int(row.poll_interval_s or 0), 1)
            row.last_attempt_at = now
            row.next_attempt_at = now + timedelta(seconds=max(interval, MIN_LEASE_S))
            claims.append(
                Claim(
                    id=row.id, household_id=row.household_id, provider=row.provider,
                    encrypted_credentials=row.encrypted_credentials, counter_state=row.counter_state,
                    poll_interval_s=interval, consecutive_failures=int(row.consecutive_failures or 0),
                    timezone=row.timezone,
                )
            )
        await session.commit()
        return claims


async def _record(
    session_factory: SessionFactory, claim: Claim, *, now: datetime, apply: Callable[[HomeDataConnection], None]
) -> bool:
    async with session_factory() as session:
        row = (
            await session.execute(select(HomeDataConnection).where(HomeDataConnection.id == claim.id))
        ).scalar_one_or_none()
        if row is None or row.provider != claim.provider or row.encrypted_credentials != claim.encrypted_credentials:
            logger.info("connection changed while polling; outcome dropped household=%s", claim.household_id)
            return False
        apply(row)
        await session.commit()
        return True


async def poll_one(
    claim: Claim,
    *,
    session_factory: SessionFactory,
    adapters: AdapterFactory,
    publisher: TelemetryPublisher,
    now: datetime,
    key: bytes | None = None,
) -> tuple[bool, int]:
    """Poll one connection and record the outcome. Returns (succeeded, payloads published)."""
    started = time.perf_counter()
    outcome = "error"
    try:
        ok, published, outcome = await _poll(
            claim, session_factory=session_factory, adapters=adapters, publisher=publisher, now=now, key=key
        )
        return ok, published
    finally:
        CONNECTOR_POLLS.labels(provider=claim.provider, outcome=outcome).inc()
        CONNECTOR_POLL_SECONDS.labels(provider=claim.provider).observe(time.perf_counter() - started)


async def _poll(
    claim: Claim,
    *,
    session_factory: SessionFactory,
    adapters: AdapterFactory,
    publisher: TelemetryPublisher,
    now: datetime,
    key: bytes | None,
) -> tuple[bool, int, str]:
    """(succeeded, payloads published, metric outcome). Outcome `skipped`: the connection changed while it was
    polled, so nothing was recorded."""
    failures = claim.consecutive_failures + 1

    async def record(apply: Callable[[HomeDataConnection], None], outcome: str) -> tuple[bool, int, str]:
        kept = await _record(session_factory, claim, now=now, apply=apply)
        return False, 0, outcome if kept else "skipped"

    def fail(message: str, *, auth: bool = False, retryable: bool = True) -> Callable[[HomeDataConnection], None]:
        def apply(row: HomeDataConnection) -> None:
            row.consecutive_failures = failures
            row.last_error = short_error(message)
            if auth:
                row.status = STATUS_AUTH_FAILED
                row.next_attempt_at = None
            else:
                row.status = STATUS_ERROR
                row.next_attempt_at = now + timedelta(
                    seconds=backoff_seconds(claim.poll_interval_s, failures, retryable=retryable)
                )

        return apply

    async with session_factory() as session:
        system = (
            await session.execute(
                select(SolarSystem)
                .where(SolarSystem.household_id == claim.household_id)
                .options(selectinload(SolarSystem.battery_config))
            )
        ).scalar_one_or_none()
        facts = home_facts(system, claim.provider, claim.timezone) if system is not None else None
    if facts is None:
        return await record(fail("Home not found", retryable=False), "error")

    try:
        credentials = decrypt_credentials(claim.encrypted_credentials, household_id=claim.household_id, key=key)
        readings = await adapters(claim.provider).fetch_latest(credentials)
    except CredentialsError:
        logger.warning("stored credentials do not decrypt household=%s", claim.household_id)
        return await record(fail("Stored credentials can't be read; please reconnect", auth=True), "decrypt_failed")
    except AdapterError as exc:
        logger.info(
            "poll failed household=%s provider=%s auth=%s retryable=%s failures=%d",
            claim.household_id, claim.provider, exc.auth, exc.retryable, failures,
        )
        outcome = "auth_failed" if exc.auth else "retryable_error" if exc.retryable else "error"
        return await record(fail(str(exc), auth=exc.auth, retryable=exc.retryable), outcome)
    except Exception:  # noqa: BLE001 - one vendor's surprise must not stop the others
        logger.exception("poll crashed household=%s provider=%s", claim.household_id, claim.provider)
        return await record(fail("Unexpected error reading the inverter"), "retryable_error")

    try:
        state = CounterState.model_validate(claim.counter_state or {})
    except ValueError:
        state = CounterState()
    payloads: list[dict[str, Any]] = []
    skip_reasons: list[str] = []
    for reading in readings:
        outcome = normalize_checked(reading, facts, state)
        state = outcome.state
        if outcome.payload is not None:
            payloads.append(outcome.payload)
        else:
            skip_reasons.append(outcome.reason)
            if outcome.reason != "stale_or_duplicate":
                logger.info("reading skipped household=%s reason=%s", claim.household_id, outcome.reason)

    try:
        for payload in payloads:
            await publisher.publish(payload)
    except Exception:  # noqa: BLE001 - broker down: keep the old counter state so the readings are redone
        logger.warning("publish failed household=%s", claim.household_id, exc_info=True)
        return await record(fail("Could not queue readings; retrying"), "retryable_error")

    capabilities = Capabilities.from_reading(readings[-1]).model_dump() if readings else None

    def succeed(row: HomeDataConnection) -> None:
        row.counter_state = state.model_dump(mode="json")
        if capabilities is not None:
            row.capabilities = capabilities
        if payloads:
            row.last_success_at = now
        row.status = STATUS_ACTIVE
        row.last_error = None
        row.consecutive_failures = 0
        row.next_attempt_at = now + timedelta(seconds=claim.poll_interval_s)

    # Counted once the readings are queued: a broker outage redoes the same readings and must not count them twice.
    count_published(claim.provider, len(payloads))
    for reason in skip_reasons:
        count_skipped(claim.provider, reason)
    if not await _record(session_factory, claim, now=now, apply=succeed):
        return True, len(payloads), "skipped"
    return True, len(payloads), "ok"


async def run_cycle(
    *,
    session_factory: SessionFactory = AsyncSessionLocal,
    adapters: AdapterFactory = get_adapter,
    publisher: TelemetryPublisher,
    now: datetime | None = None,
    max_concurrency: int | None = None,
    key: bytes | None = None,
) -> CycleResult:
    now = now or _utcnow()
    limit = max(1, max_concurrency or settings.CONNECTOR_MAX_CONCURRENCY)
    claims = await claim_due(session_factory, now=now, limit=limit * 4)
    result = CycleResult(claimed=len(claims))
    if not claims:
        return result
    gate = asyncio.Semaphore(limit)

    async def guarded(claim: Claim) -> tuple[bool, int]:
        async with gate:
            return await poll_one(
                claim, session_factory=session_factory, adapters=adapters, publisher=publisher, now=now, key=key
            )

    for outcome in await asyncio.gather(*(guarded(c) for c in claims), return_exceptions=True):
        if isinstance(outcome, BaseException):
            logger.error("connection poll raised", exc_info=outcome)
            result.failed += 1
            continue
        ok, published = outcome
        result.published += published
        if ok:
            result.succeeded += 1
        else:
            result.failed += 1
    return result


_gauge_labels: set[tuple[str, str]] = set()


async def refresh_connection_gauge(session_factory: SessionFactory = AsyncSessionLocal) -> dict[tuple[str, str], int]:
    """Set `volta_connector_connections` from one GROUP BY. Label pairs that disappeared are set to 0, not left stale."""
    async with session_factory() as session:
        rows = (
            await session.execute(
                select(HomeDataConnection.provider, HomeDataConnection.status, func.count())
                .group_by(HomeDataConnection.provider, HomeDataConnection.status)
            )
        ).all()
    counts = {(str(provider), str(status)): int(n) for provider, status, n in rows}
    for labels in _gauge_labels - counts.keys():
        CONNECTOR_CONNECTIONS.labels(provider=labels[0], status=labels[1]).set(0)
    for (provider, status), n in counts.items():
        CONNECTOR_CONNECTIONS.labels(provider=provider, status=status).set(n)
    _gauge_labels.update(counts.keys())
    return counts


async def run(stop: asyncio.Event | None = None) -> None:
    stop = stop or asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass

    if not settings.CONNECTORS_ENABLED:
        logger.warning("CONNECTORS_ENABLED=false: connector worker idle")
        await stop.wait()
        return

    key = connector_key(settings)  # refuses to start in production without CONNECTOR_SECRET_KEY
    publisher = default_publisher()
    tick = max(0.5, float(settings.CONNECTOR_POLL_TICK_SECONDS))
    logger.info(
        "connector worker started providers=%s tick=%.1fs concurrency=%d",
        ",".join(POLLING_PROVIDERS), tick, settings.CONNECTOR_MAX_CONCURRENCY,
    )
    gauge_every = max(5.0, float(settings.CONNECTOR_GAUGE_REFRESH_SECONDS))
    gauge_due = 0.0
    try:
        while not stop.is_set():
            if time.monotonic() >= gauge_due:
                gauge_due = time.monotonic() + gauge_every
                try:
                    await refresh_connection_gauge()
                except Exception:  # noqa: BLE001 - a metrics query must not stop polling
                    logger.warning("connection gauge refresh failed", exc_info=True)
            try:
                result = await run_cycle(publisher=publisher, key=key)
                if result.claimed:
                    logger.info(
                        "cycle claimed=%d ok=%d failed=%d published=%d",
                        result.claimed, result.succeeded, result.failed, result.published,
                    )
            except Exception:  # noqa: BLE001 - a database blip must not end the worker
                logger.exception("connector cycle failed")
            try:
                await asyncio.wait_for(stop.wait(), timeout=tick)
            except TimeoutError:
                pass
    finally:
        logger.info("connector worker stopping")
        await publisher.aclose()


def main() -> None:
    configure_logging(settings.LOG_LEVEL, json_logs=settings.LOG_JSON)
    start_worker_metrics_server(settings.WORKER_METRICS_PORT)
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
