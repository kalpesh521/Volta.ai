"""
Device-command result worker (docs/ARCHITECTURE.md §4.4).

The simulator (the "device") has its own queue: it applies each command and acknowledges it with what it did. This
process records that outcome: the proposal's `applied` / `failed`, the override, the audit row and the notification.

DEVICE_COMMAND_RESULT_MODE:

* `device` (default): consume `DEVICE_RESULT_QUEUE` and record each acknowledgement (`results.record_device_result`).
  Every `DEVICE_COMMAND_ACK_SWEEP_SECONDS` a sweep fails commands sent more than `DEVICE_COMMAND_ACK_TIMEOUT_SECONDS`
  ago that no device answered. The command queue is still drained (and ignored) so it cannot grow without bound.
* `virtual`: no device answers. Each command is decided by a static rule (`execution.record_virtual_result`).

Run from backend/:

    python -m app.workers.device_commands
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import aio_pika
from aio_pika import ExchangeType
from aio_pika.abc import AbstractIncomingMessage

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.logging_config import configure_logging
from app.core.metrics import start_worker_metrics_server
from app.core.telemetry import configure_telemetry, consumer_span, shutdown_telemetry
from app.agents_platform.agents.device_action.execution import record_virtual_result
from app.agents_platform.agents.device_action.results import fail_unconfirmed, record_device_result

logger = logging.getLogger("volta.device_commands")


def _decode(body: bytes) -> dict[str, Any] | None:
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        logger.warning("device message payload was not JSON")
        return None
    return payload if isinstance(payload, dict) else None


async def handle_command(body: bytes, *, mode: str, session_factory=AsyncSessionLocal) -> dict[str, Any] | None:
    """A command as published to the devices. Only the virtual mode decides anything from it."""
    payload = _decode(body)
    if payload is None:
        return None
    if mode != "virtual":
        logger.debug("command id=%s sent; waiting for the device's result", payload.get("command_id"))
        return None
    async with session_factory() as session:
        result = await record_virtual_result(session, payload)
        await session.commit()
    logger.info(
        "virtual device result id=%s applied=%s status=%s", result.get("command_id"), result.get("applied"), result.get("status")
    )
    return result


async def handle_result(body: bytes, *, session_factory=AsyncSessionLocal) -> dict[str, Any] | None:
    """An acknowledgement from the device."""
    payload = _decode(body)
    if payload is None:
        return None
    async with session_factory() as session:
        result = await record_device_result(session, payload)
        await session.commit()
    logger.info("device result id=%s outcome=%s", result.get("command_id"), result.get("status"))
    return result


async def sweep_once(*, timeout_seconds: float, session_factory=AsyncSessionLocal) -> int:
    async with session_factory() as session:
        failed = await fail_unconfirmed(session, timeout_seconds=timeout_seconds)
        await session.commit()
    return failed


async def run_sweeper(stop: asyncio.Event, *, interval: float, timeout_seconds: float, session_factory=AsyncSessionLocal) -> None:
    while not stop.is_set():
        try:
            await sweep_once(timeout_seconds=timeout_seconds, session_factory=session_factory)
        except Exception:  # noqa: BLE001 - one bad pass (database blip) must not end the worker
            logger.exception("device acknowledgement sweep failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except TimeoutError:
            pass


def _consumer(handler, queue_name: str):
    async def on_message(message: AbstractIncomingMessage) -> None:
        with consumer_span(
            "device_command.process",
            message.headers,
            **{"messaging.system": "rabbitmq", "messaging.destination.name": queue_name},
        ):
            async with message.process(requeue=False):
                await handler(message.body)

    return on_message


async def consume() -> None:
    mode = settings.DEVICE_COMMAND_RESULT_MODE
    connection = await aio_pika.connect_robust(settings.RABBITMQ_URL)
    channel = await connection.channel()
    await channel.set_qos(prefetch_count=10)
    exchange = await channel.declare_exchange(settings.DEVICE_COMMAND_EXCHANGE, ExchangeType.TOPIC, durable=True)
    commands = await channel.declare_queue(settings.DEVICE_COMMAND_QUEUE, durable=True)
    await commands.bind(exchange, routing_key=settings.DEVICE_COMMAND_ROUTING_KEY)

    async def on_command(body: bytes) -> None:
        await handle_command(body, mode=mode)

    await commands.consume(_consumer(on_command, settings.DEVICE_COMMAND_QUEUE))
    stop = asyncio.Event()
    sweeper: asyncio.Task | None = None  # held here so the task is not garbage-collected
    if mode == "device":
        results = await channel.declare_queue(settings.DEVICE_RESULT_QUEUE, durable=True)
        await results.bind(exchange, routing_key=settings.DEVICE_RESULT_ROUTING_KEY)
        await results.consume(_consumer(handle_result, settings.DEVICE_RESULT_QUEUE))
        sweeper = asyncio.create_task(
            run_sweeper(
                stop,
                interval=settings.DEVICE_COMMAND_ACK_SWEEP_SECONDS,
                timeout_seconds=settings.DEVICE_COMMAND_ACK_TIMEOUT_SECONDS,
            ),
            name="device-ack-sweeper",
        )
        logger.info(
            "device mode: results on %s, unconfirmed commands fail after %ss",
            settings.DEVICE_RESULT_QUEUE,
            settings.DEVICE_COMMAND_ACK_TIMEOUT_SECONDS,
        )
    else:
        logger.warning("virtual mode: command results are decided by a static rule, not by a device")
    try:
        await asyncio.Future()
    finally:
        stop.set()
        if sweeper is not None:
            await asyncio.gather(sweeper, return_exceptions=True)


def main() -> None:
    configure_logging(settings.LOG_LEVEL, json_logs=settings.LOG_JSON)
    configure_telemetry(settings, service_name="volta-device-worker")
    start_worker_metrics_server(settings.WORKER_METRICS_PORT)
    try:
        asyncio.run(consume())
    finally:
        shutdown_telemetry()


if __name__ == "__main__":
    main()
