"""
Publish normalized connector payloads on the simulator's route (`RABBITMQ_EXCHANGE` / `RABBITMQ_ROUTING_KEY`), with
the same envelope (persistent JSON, `household_id` / `data_source` headers), so the ingest worker treats a real home
exactly like a simulated one. Behind a tiny protocol so tests inject a fake.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any, Protocol

import aio_pika
from aio_pika import DeliveryMode, ExchangeType, Message

logger = logging.getLogger("volta.connectors.publisher")

APP_ID = "volta-connectors"


class TelemetryPublisher(Protocol):
    async def publish(self, payload: dict[str, Any]) -> None:
        """Publish one payload. Raises on failure (the caller keeps its state and retries)."""
        ...


def build_message(payload: dict[str, Any]) -> Message:
    try:
        ts = datetime.fromisoformat(str(payload.get("timestamp")))
    except ValueError:
        ts = datetime.now(timezone.utc)
    return Message(
        body=json.dumps(payload, separators=(",", ":"), default=str).encode("utf-8"),
        content_type="application/json",
        content_encoding="utf-8",
        delivery_mode=DeliveryMode.PERSISTENT,
        timestamp=ts,
        app_id=APP_ID,
        type="telemetry.ingest",
        headers={"household_id": str(payload.get("household_id", "")), "data_source": str(payload.get("data_source", ""))},
    )


class RabbitTelemetryPublisher:
    """Lazily connected, confirm-mode publisher. Unlike the simulator's it raises on failure: a real reading must not
    be silently dropped, and the counter state is only saved after a successful publish."""

    def __init__(self, url: str, *, exchange: str, exchange_type: str = "topic", routing_key: str, timeout: float = 5.0) -> None:
        self._url = url
        self._exchange_name = exchange
        self._exchange_type = ExchangeType.FANOUT if exchange_type.lower() == "fanout" else (
            ExchangeType.DIRECT if exchange_type.lower() == "direct" else ExchangeType.TOPIC
        )
        self._routing_key = routing_key
        self._timeout = timeout
        self._connection: aio_pika.abc.AbstractRobustConnection | None = None
        self._exchange: aio_pika.abc.AbstractExchange | None = None
        self._lock = asyncio.Lock()

    async def _ensure(self) -> aio_pika.abc.AbstractExchange:
        async with self._lock:
            if self._exchange is None or self._connection is None or self._connection.is_closed:
                self._connection = await aio_pika.connect_robust(
                    self._url, timeout=self._timeout, client_properties={"connection_name": APP_ID}
                )
                channel = await self._connection.channel(publisher_confirms=True)
                self._exchange = await channel.declare_exchange(self._exchange_name, self._exchange_type, durable=True)
            return self._exchange

    async def publish(self, payload: dict[str, Any]) -> None:
        exchange = await self._ensure()
        try:
            await exchange.publish(build_message(payload), routing_key=self._routing_key, timeout=self._timeout)
        except Exception:
            self._exchange = None
            raise

    async def aclose(self) -> None:
        self._exchange = None
        connection, self._connection = self._connection, None
        if connection is not None and not connection.is_closed:
            await connection.close()


def default_publisher() -> RabbitTelemetryPublisher:
    from app.core.config import settings

    return RabbitTelemetryPublisher(
        settings.RABBITMQ_URL,
        exchange=settings.RABBITMQ_EXCHANGE,
        exchange_type=settings.RABBITMQ_EXCHANGE_TYPE,
        routing_key=settings.RABBITMQ_ROUTING_KEY,
    )
