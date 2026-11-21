"""
The `email` channel: a rule whose notify action says `"channel": "email"` also emails the homeowner.

It is an extra channel like `push` (see `channels.py`): it runs after the notification row has committed, in the background,
bounded, and a failure here can never undo or delay the in-app notification.

* **The address is not in the notification contract.** `OutboundNotification` carries only an opaque user id, by design. This
  channel looks the address up itself, from the account, when it sends. Nothing a rule says can name a recipient.
* **A critical notification is skipped here.** The alert path already emails every critical notification (low battery, outage,
  inverter fault); sending a second copy for the same event would be spam. The rule still gets its one email from that path.
* **Only an active account is emailed.** Whether email is on at all is decided by the provider configuration: with no provider
  the channel is not built and the dispatcher counts the send as skipped.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.models.user import User
from app.modules.assistant.notifications.channels import EMAIL, DeliveryResult, OutboundNotification
from app.modules.mail import links
from app.modules.mail.mailer import CeleryMailer, MailPort

logger = logging.getLogger("volta.notifications.email")

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]


class EmailNotificationChannel:
    name = EMAIL

    def __init__(self, mailer: MailPort | None = None, session_factory: SessionFactory = AsyncSessionLocal) -> None:
        self._mailer: MailPort = mailer or CeleryMailer()
        self._session_factory = session_factory

    async def send(self, message: OutboundNotification) -> DeliveryResult:
        if message.priority == "critical":
            return DeliveryResult(EMAIL, "skipped", "critical alerts are emailed by the alert path")
        address = await self._address(message.recipient)
        if address is None:
            return DeliveryResult(EMAIL, "skipped", "no active account with an address")
        # Queueing talks to the broker over the network: keep it off the event loop.
        status = await asyncio.to_thread(
            self._mailer.send, "notification", address, title=message.title, body=message.body, app_url=links.app_url()
        )
        if status == "queued":
            return DeliveryResult(EMAIL, "sent", "queued")
        return DeliveryResult(EMAIL, "failed" if status == "failed" else "skipped", status)

    async def _address(self, recipient: str) -> str | None:
        try:
            user_id = uuid.UUID(recipient)
        except ValueError:
            return None
        async with self._session_factory() as db:
            user = await db.get(User, user_id)
        if user is None or not user.is_active:
            return None
        return (user.email or "").strip() or None
