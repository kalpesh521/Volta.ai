"""
Automation worker: evaluates approved rules on live telemetry (the Monitor, tracker 4.4).

    python -m app.workers.automation

It reads its own copy of every tick (a second queue bound to the telemetry exchange), so it never slows ingest down and
scales on its own. The queue is short-lived by design: a tick is only useful for seconds, so messages expire and the
oldest are dropped if the worker is away, and a stopped worker cannot make the broker grow.

Safe to start more than once. A rule's state (pending, firing, cooling) lives in the worker, and two workers evaluating the
same home would both fire it, so the copies elect one leader with a lease in Redis (`agents_platform/leader.py`): the leader
consumes, the others wait as standbys and take over within `AI_AUTOMATION_LEASE_SECONDS` if it dies. That is failover, not
scale-out: one copy still does all the work. Scaling out means partitioning homes (tracker 5.2). With `AI_PLATFORM_STORE=memory`
the lease cannot see other processes, so every copy would lead: use Redis whenever more than one copy runs.

The leader also expires rules left waiting for approval for more than a day (`expire_stale_pending`), every
`EXPIRY_INTERVAL_SECONDS`, so an abandoned dry run does not hold a pending slot forever.
"""
from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager

import aio_pika
from aio_pika import ExchangeType
from aio_pika.abc import AbstractIncomingMessage
from pydantic import ValidationError

from app.agents_platform.automation.executor import ExecutionResult, RuleExecutor
from app.agents_platform.automation.readings import reading_from_record
from app.agents_platform.automation.service import expire_stale_pending
from app.agents_platform.infra.redis import get_redis_provider
from app.agents_platform.leader import InMemoryLeaderLease, LeaderLease, RedisLeaderLease, run_as_leader
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.logging_config import configure_logging
from app.core.metrics import AUTOMATION_EVALUATIONS, AUTOMATION_LEADER, start_worker_metrics_server
from app.core.telemetry import configure_telemetry, consumer_span, shutdown_telemetry
from app.modules.energy.schemas import TelemetryRecord

logger = logging.getLogger("volta.automation.worker")


@asynccontextmanager
async def _session_scope():
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def process_payload(body: bytes, executor: RuleExecutor, scope=_session_scope) -> ExecutionResult | None:
    """
    Evaluate one telemetry message. Returns None for a message that is not a usable reading (dropped: a malformed
    tick must never stop the worker or be retried forever).
    """
    try:
        record = TelemetryRecord.model_validate(json.loads(body))
        reading = reading_from_record(record)
    except (ValueError, ValidationError, TypeError):
        logger.warning("automation worker dropped a message that is not a telemetry reading")
        return None
    names = {d.device_id: d.device_name.lower() for d in record.devices}
    try:
        async with scope() as db:
            return await executor.process(db, record.household_id, reading, record.timestamp, device_names=names)
    except Exception:  # noqa: BLE001 - one bad evaluation must not end the worker; the next tick is a fresh try
        AUTOMATION_EVALUATIONS.labels(outcome="error").inc()
        logger.exception("automation evaluation failed for %s", record.household_id)
        return None


EXPIRY_INTERVAL_SECONDS = 600.0


async def expire_pending_once(scope=_session_scope) -> int:
    """One expiry sweep. A failure is logged and reported as 0: the next sweep tries again."""
    try:
        async with scope() as db:
            expired = await expire_stale_pending(db)
    except Exception:  # noqa: BLE001 - a failed sweep must not end the worker
        logger.exception("expiring stale automation proposals failed")
        return 0
    if expired:
        logger.info("expired %d automation proposals nobody approved within a day", expired)
    return expired


async def expire_pending_forever(*, interval: float = EXPIRY_INTERVAL_SECONDS, sleep=asyncio.sleep, scope=_session_scope) -> None:
    while True:
        await expire_pending_once(scope)
        await sleep(interval)


async def declare_queue(channel: aio_pika.abc.AbstractChannel) -> aio_pika.abc.AbstractQueue:
    exchange = await channel.declare_exchange(settings.RABBITMQ_EXCHANGE, ExchangeType.TOPIC, durable=True)
    queue = await channel.declare_queue(
        settings.RABBITMQ_AUTOMATION_QUEUE,
        durable=True,
        arguments={
            "x-message-ttl": settings.RABBITMQ_AUTOMATION_TTL_MS,
            "x-max-length": settings.RABBITMQ_AUTOMATION_MAX_LENGTH,
            "x-overflow": "drop-head",
        },
    )
    await queue.bind(exchange, routing_key=settings.RABBITMQ_ROUTING_KEY)
    return queue


LEASE_NAME = "automation-worker"


async def consume() -> None:
    """Consume ticks until cancelled. Runs only while this copy is the leader (see `run`); the connection closes on cancel."""
    from app.ai.config import ai_settings

    executor = RuleExecutor(cache_seconds=ai_settings.AI_AUTOMATION_CACHE_SECONDS)
    connection = await aio_pika.connect_robust(settings.RABBITMQ_URL)
    sweeper = asyncio.create_task(expire_pending_forever())
    try:
        channel = await connection.channel()
        await channel.set_qos(prefetch_count=20)
        queue = await declare_queue(channel)

        async def on_message(message: AbstractIncomingMessage) -> None:
            with consumer_span("automation.evaluate", message.headers, **{"messaging.system": "rabbitmq"}):
                async with message.process(requeue=False):
                    await process_payload(message.body, executor)

        await queue.consume(on_message)
        logger.info("automation worker listening on %s", settings.RABBITMQ_AUTOMATION_QUEUE)
        await asyncio.Future()
    finally:
        sweeper.cancel()
        await connection.close()  # a copy that lost the lease must stop taking ticks at once


def build_lease() -> LeaderLease:
    from app.ai.config import ai_settings

    if ai_settings.AI_PLATFORM_STORE == "redis":
        return RedisLeaderLease(get_redis_provider())
    logger.warning("AI_PLATFORM_STORE=memory: the leader lease cannot see other processes, so run exactly one automation worker")
    return InMemoryLeaderLease()


def _report_leadership(leader: bool) -> None:
    AUTOMATION_LEADER.set(1 if leader else 0)


async def run(
    lease: LeaderLease | None = None,
    work=consume,
    *,
    stop: asyncio.Event | None = None,
    sleep=asyncio.sleep,
) -> None:
    """Work as the leader, wait as a standby otherwise. Returns when `stop` is set."""
    from app.ai.config import ai_settings

    AUTOMATION_LEADER.set(0)
    await run_as_leader(
        lease or build_lease(),
        LEASE_NAME,
        work,
        lease_seconds=ai_settings.AI_AUTOMATION_LEASE_SECONDS,
        fail_open=ai_settings.AI_AUTOMATION_LEASE_FAIL_OPEN,
        stop=stop,
        on_change=_report_leadership,
        sleep=sleep,
    )


def main() -> None:
    configure_logging(settings.LOG_LEVEL, json_logs=settings.LOG_JSON)
    configure_telemetry(settings, service_name="volta-automation-worker")
    start_worker_metrics_server(settings.WORKER_METRICS_PORT)
    try:
        asyncio.run(run())
    finally:
        shutdown_telemetry()


if __name__ == "__main__":
    main()
