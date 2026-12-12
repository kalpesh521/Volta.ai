"""
Consume virtual-device commands without blocking telemetry generation, and acknowledge each one.

The simulator is the "device": after it applies (or refuses) a command it publishes a result on the same topic exchange
with routing key `device.result`. The backend device-worker records that result, so a proposal reads `applied` only
when the device said so (docs/ARCHITECTURE.md §4.4). Result body:

    {"command_id", "household_id", "device", "command",
     "status": "applied" | "rejected" | "failed", "reason": <code or null>,
     "power_kw": <draw on the first tick after applying, or null>, "applied_at": <ISO time>}
"""
from __future__ import annotations

import json
import logging
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any

import aio_pika
from aio_pika import DeliveryMode, ExchangeType, Message

logger = logging.getLogger("suryaa.device_commands")


def command_deadline(payload: dict[str, Any], now: datetime) -> datetime | None:
    minutes = payload.get("duration_minutes")
    if minutes is None:
        return None
    try:
        span = int(minutes)
    except (TypeError, ValueError):
        return None
    if span <= 0:
        return None
    issued = payload.get("issued_at")
    start = now
    if isinstance(issued, str):
        try:
            start = datetime.fromisoformat(issued)
        except ValueError:
            start = now
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return start + timedelta(minutes=span)


APPLIED, REJECTED, FAILED = "applied", "rejected", "failed"
_MAX_UNSENT_RESULTS = 500


def command_result(
    payload: dict[str, Any],
    status: str,
    *,
    reason: str | None = None,
    power_kw: float | None = None,
    applied_at: datetime | None = None,
) -> dict[str, Any]:
    """The acknowledgement for one command. `command_id` is echoed so the backend can match it to the proposal."""
    return {
        "command_id": payload.get("command_id"),
        "household_id": payload.get("household_id"),
        "device": payload.get("device"),
        "command": payload.get("command"),
        "status": status,
        "reason": reason,
        "power_kw": power_kw,
        "applied_at": (applied_at or datetime.now(timezone.utc)).isoformat(),
    }


class DeviceCommandListener:
    """
    Best-effort consumer and result publisher. A broker outage must not stop the simulator: results that could not be
    sent are kept (bounded) and retried on the next tick. One the backend never receives is failed there after its ack
    timeout, which is the honest outcome when the device cannot be heard from.
    """

    def __init__(
        self,
        url: str,
        exchange: str,
        queue: str,
        routing_key: str,
        result_routing_key: str = "device.result",
        result_queue: str = "device.results",
    ) -> None:
        self.url = url.strip()
        self.exchange_name = exchange.strip() or "device.commands"
        self.queue_name = queue.strip() or "simulator.device.commands"
        self.routing_key = routing_key.strip() or "device.command"
        self.result_routing_key = result_routing_key.strip() or "device.result"
        # Declared and bound here too, so a result sent before the backend worker first started is kept, not dropped.
        self.result_queue_name = result_queue.strip()
        self._connection: aio_pika.abc.AbstractRobustConnection | None = None
        self._queue: aio_pika.abc.AbstractQueue | None = None
        self._exchange: aio_pika.abc.AbstractExchange | None = None
        self._unsent: deque[dict[str, Any]] = deque(maxlen=_MAX_UNSENT_RESULTS)

    async def publish_results(self, results: list[dict[str, Any]]) -> int:
        """Send these results (and any left over from earlier ticks). Returns how many went out."""
        self._unsent.extend(result for result in results if result.get("command_id"))
        if not self.url or not self._unsent:
            return 0
        try:
            await self._ensure_queue()
            exchange = self._exchange
            assert exchange is not None
        except Exception as exc:
            logger.warning("device result publisher unavailable (%d waiting): %s", len(self._unsent), exc)
            self._queue = None
            return 0
        sent = 0
        while self._unsent:
            result = self._unsent[0]
            try:
                await exchange.publish(
                    Message(
                        body=json.dumps(result).encode("utf-8"),
                        content_type="application/json",
                        delivery_mode=DeliveryMode.PERSISTENT,
                        message_id=f"{result['command_id']}:result",
                        type="device.result",
                        app_id="suryaa-simulator",
                    ),
                    routing_key=self.result_routing_key,
                )
            except Exception as exc:
                logger.warning("device result publish failed (%d waiting): %s", len(self._unsent), exc)
                self._queue = None
                break
            self._unsent.popleft()
            sent += 1
        return sent

    async def poll(self, limit: int = 20) -> list[dict[str, Any]]:
        if not self.url:
            return []
        try:
            queue = await self._ensure_queue()
        except Exception as exc:
            logger.warning("device command listener unavailable: %s", exc)
            self._queue = None
            return []
        found: list[dict[str, Any]] = []
        while len(found) < limit:
            try:
                incoming = await queue.get(timeout=0.05, fail=False)
            except Exception as exc:
                logger.warning("device command poll failed: %s", exc)
                self._queue = None
                break
            if incoming is None:
                break
            try:
                payload = json.loads(incoming.body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                await incoming.reject(requeue=False)
                continue
            if isinstance(payload, dict):
                found.append(payload)
            await incoming.ack()
        return found

    async def aclose(self) -> None:
        self._queue = None
        self._exchange = None
        connection = self._connection
        self._connection = None
        if connection is not None and not connection.is_closed:
            await connection.close()

    async def _ensure_queue(self) -> aio_pika.abc.AbstractQueue:
        if self._queue is not None and self._connection is not None and not self._connection.is_closed:
            return self._queue
        self._connection = await aio_pika.connect_robust(self.url, timeout=3)
        channel = await self._connection.channel(publisher_confirms=True)
        exchange = await channel.declare_exchange(self.exchange_name, ExchangeType.TOPIC, durable=True)
        queue = await channel.declare_queue(self.queue_name, durable=True)
        await queue.bind(exchange, routing_key=self.routing_key)
        if self.result_queue_name:
            results = await channel.declare_queue(self.result_queue_name, durable=True)
            await results.bind(exchange, routing_key=self.result_routing_key)
        self._exchange = exchange
        self._queue = queue
        return queue
