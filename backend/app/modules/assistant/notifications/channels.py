"""
Notification channels and the dispatcher that feeds them (tracker 4.4).

A notification always exists as an in-app row first; that is the product's own delivery (the bell, the WebSocket feed and,
for critical ones, the email) and it is done by `deliver.save_notification` exactly as before. Other channels are *extra*
copies of that same notification, sent after the row has been committed:

* `NotificationChannel` is the seam. `push.WebhookPushChannel` is the one implementation today; a real FCM or APNs provider
  is another class with the same two members, plugged in where `push_channel` is built (tracker 4.4k).
* A channel receives `OutboundNotification`: the id, kind, priority, title and body the in-app list already shows, the
  creation time, and the recipient's opaque user id so the provider can route it. Nothing else: no email address, name,
  phone number or home id, and no free text that the in-app list does not show.
* **A channel can never block or undo the in-app delivery.** Extra channels run in background tasks, are bounded in number,
  catch every exception, and report an outcome as a metric; there is no path from a channel failure back into the caller.
* Extra channels are best effort and not durable: if the process stops between the commit and the send, the push is lost
  (the in-app notification is not). A durable push queue would need its own table (tracker 4.4k).
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal, Protocol

from app.core.metrics import NOTIFICATION_DELIVERIES

logger = logging.getLogger("volta.notifications.channels")

IN_APP = "in_app"
PUSH = "push"
EMAIL = "email"
KNOWN_CHANNELS = frozenset({IN_APP, PUSH, EMAIL})


@dataclass(frozen=True)
class OutboundNotification:
    """What an extra channel is given. These seven fields are the whole contract: adding one is a privacy decision."""

    id: str
    kind: str
    priority: str
    title: str
    body: str
    created_at: datetime
    recipient: str  # the user's opaque id; the provider maps it to a device

    @classmethod
    def from_row(cls, row) -> "OutboundNotification":
        """From a saved `HomeNotification`: only the fields the in-app list shows, plus the recipient's opaque id."""
        created = row.created_at if row.created_at is not None else datetime.now(timezone.utc)
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        return cls(
            id=str(row.id), kind=row.kind, priority=row.priority, title=row.title, body=row.body,
            created_at=created, recipient=str(row.user_id),
        )

    def to_payload(self) -> dict[str, str]:
        return {
            "id": self.id,
            "kind": self.kind,
            "priority": self.priority,
            "title": self.title,
            "body": self.body,
            "created_at": self.created_at.isoformat(),
            "recipient": self.recipient,
        }


@dataclass(frozen=True)
class DeliveryResult:
    channel: str
    status: Literal["sent", "failed", "skipped"]
    detail: str = ""  # a short reason for logs and tests; never the notification's text


class NotificationChannel(Protocol):
    name: str

    async def send(self, message: OutboundNotification) -> DeliveryResult:
        """Deliver one notification. May raise; the dispatcher turns that into a `failed` outcome."""
        ...


class ChannelDispatcher:
    """Sends a notification to the extra channels it was asked for, in the background, with failures contained."""

    def __init__(self, channels: Mapping[str, NotificationChannel], *, max_in_flight: int = 50) -> None:
        self._channels = dict(channels)
        self._max_in_flight = max_in_flight
        self._tasks: set[asyncio.Task[None]] = set()

    def configured(self, name: str) -> bool:
        return name in self._channels

    def schedule(self, message: OutboundNotification, names: Iterable[str]) -> None:
        """Start the sends and return at once. Needs a running event loop; nothing here can raise into the caller."""
        for name in dict.fromkeys(names):
            if name == IN_APP:
                continue  # the in-app copy is the row itself
            channel = self._channels.get(name)
            if channel is None:
                NOTIFICATION_DELIVERIES.labels(channel=name, outcome="skipped").inc()
                logger.debug("channel %s requested but not configured; only the in-app notification was delivered", name)
                continue
            if len(self._tasks) >= self._max_in_flight:
                NOTIFICATION_DELIVERIES.labels(channel=name, outcome="dropped").inc()
                logger.warning("channel %s: %d sends already in flight; this one was dropped (the in-app copy exists)", name, len(self._tasks))
                continue
            task = asyncio.get_running_loop().create_task(self._run(channel, message))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def send(self, message: OutboundNotification, names: Iterable[str]) -> list[DeliveryResult]:
        """Send and wait, one channel after the other, each isolated from the rest. For tests and one-off tools."""
        results: list[DeliveryResult] = []
        for name in dict.fromkeys(names):
            channel = self._channels.get(name)
            if name == IN_APP or channel is None:
                continue
            results.append(await self._deliver(channel, message))
        return results

    async def drain(self, timeout: float = 10.0) -> None:
        """Wait for sends in flight (shutdown, tests). Sends still running after `timeout` are left to finish or be cancelled."""
        if self._tasks:
            await asyncio.wait(set(self._tasks), timeout=timeout)

    @property
    def in_flight(self) -> int:
        return len(self._tasks)

    async def _run(self, channel: NotificationChannel, message: OutboundNotification) -> None:
        await self._deliver(channel, message)

    async def _deliver(self, channel: NotificationChannel, message: OutboundNotification) -> DeliveryResult:
        try:
            result = await channel.send(message)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - a channel is allowed to fail in any way, and must never be able to break delivery
            logger.warning("channel %s failed for notification %s: %s", channel.name, message.id, type(exc).__name__)
            result = DeliveryResult(channel.name, "failed", type(exc).__name__)
        NOTIFICATION_DELIVERIES.labels(channel=result.channel, outcome=result.status).inc()
        return result
