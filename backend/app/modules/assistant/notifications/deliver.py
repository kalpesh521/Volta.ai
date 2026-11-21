"""
Save a notification, invalidate the list cache, then fan out to online users and email (the in-app delivery).

Other channels (`channels.py`, today only the signed webhook for `push`) are extra copies sent after the row is committed and
never able to block or undo the in-app delivery.
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from datetime import datetime, timezone
from functools import lru_cache

from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.config import get_ai_settings
from app.models.user import User
from app.modules.assistant.notifications.channels import (
    IN_APP,
    ChannelDispatcher,
    DeliveryResult,
    OutboundNotification,
)
from app.modules.assistant.notifications.models import HomeNotification
from app.modules.assistant.notifications.push import build_push_channel
from app.modules.assistant.domain.alerts import priority_for
from app.modules.assistant.notifications.bus import publish
from app.modules.assistant.notifications.cache import notification_cache
from app.modules.assistant.notifications.email_channel import EmailNotificationChannel
from app.modules.mail import links
from app.modules.mail.mailer import DeferredMailer
from app.modules.mail.providers import email_configured
from app.modules.assistant.notifications.serialize import notification_event

logger = logging.getLogger("volta.notifications")


async def save_notification(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    household_id: str,
    kind: str,
    title: str,
    body: str,
    ref_id: str | None = None,
    dedupe: str = "unread",
    channels: Sequence[str] = (IN_APP,),
) -> HomeNotification | None:
    if dedupe == "today" and await _created_today(db, household_id, kind):
        return None
    if dedupe not in ("today", "none") and await _open_kind(db, household_id, kind):
        return None  # "none" is for callers that already rate-limit themselves (a rule has a cooldown and a daily cap)
    priority = priority_for(kind)
    row = HomeNotification(
        user_id=user_id,
        household_id=household_id,
        kind=kind,
        priority=priority,
        title=title[:160],
        body=body[:500],
        ref_id=ref_id,
        email_status="pending" if priority == "critical" else "skipped",
    )
    db.add(row)
    await db.flush()
    await InAppChannel(db, row).send(OutboundNotification.from_row(row))
    send_extra_channels_after_commit(db, row, channels)
    return row


class InAppChannel:
    """
    The product's own delivery: the list cache, the WebSocket feed and the critical-alert email. The row is already saved by
    the time it runs, and an error here is the caller's error (a notification that cannot be fanned out is a failure).
    """

    name = IN_APP

    def __init__(self, db: AsyncSession, row: HomeNotification) -> None:
        self._db, self._row = db, row

    async def send(self, message: OutboundNotification) -> DeliveryResult:
        await fan_out(self._db, self._row)
        return DeliveryResult(IN_APP, "sent")


@lru_cache
def channel_dispatcher() -> ChannelDispatcher:
    """The extra channels the configuration enables: the signed webhook (URL and secret set), email (a provider is set)."""
    channels = {}
    push = build_push_channel(get_ai_settings())
    if push is not None:
        channels[push.name] = push
    if email_configured():
        channels["email"] = EmailNotificationChannel()
    return ChannelDispatcher(channels)


def reset_channel_dispatcher() -> None:
    """Rebuild the dispatcher from the current settings (tests; after a configuration change in a long-lived process)."""
    channel_dispatcher.cache_clear()


_PENDING = "volta.notifications.pending_channels"
_LISTENING = "volta.notifications.listening"


def send_extra_channels_after_commit(db: AsyncSession, row: HomeNotification, channels: Sequence[str]) -> None:
    """
    Queue the notification for the channels beyond in-app, to be sent once this session's transaction commits.

    Sending only after the commit means a rolled-back transaction never produces a push for a notification that does not
    exist. Nothing is queued when only in-app is asked for, so the common path costs nothing.
    """
    names = [name for name in dict.fromkeys(channels) if name != IN_APP]
    if not names:
        return
    sync = db.sync_session
    if not sync.info.get(_LISTENING):  # once per session; the listeners go away with the session
        sync.info[_LISTENING] = True
        event.listen(sync, "after_commit", _send_pending)
        event.listen(sync, "after_rollback", _discard_pending)
    sync.info.setdefault(_PENDING, []).append((OutboundNotification.from_row(row), names))


def _send_pending(session) -> None:
    pending = session.info.pop(_PENDING, None)
    if not pending:
        return
    dispatcher = channel_dispatcher()
    try:
        for message, names in pending:
            dispatcher.schedule(message, names)
    except RuntimeError:  # no running event loop (a synchronous caller): the in-app copy stands
        logger.warning("extra channels could not be scheduled without an event loop")


def _discard_pending(session) -> None:
    session.info.pop(_PENDING, None)


async def fan_out(db: AsyncSession, row: HomeNotification) -> None:
    await publish(row.household_id, notification_event(row))
    await notification_cache.invalidate(str(row.user_id), row.household_id)
    if row.priority != "critical":
        return
    row.email_status = await _queue_critical_email(db, row)


async def _queue_critical_email(db: AsyncSession, row: HomeNotification) -> str:
    """
    Email a critical notification once the transaction commits (a rolled-back alert is never emailed).
    The status is "queued", or "skipped" with no provider or no usable address. Delivery trouble later is the worker's.
    """
    address = await _user_email(db, row.user_id)
    if not address or not email_configured():
        return "skipped"
    DeferredMailer(db).send("critical_alert", address, title=row.title, body=row.body, app_url=links.app_url())
    return "queued"


async def _open_kind(db: AsyncSession, household_id: str, kind: str) -> bool:
    result = await db.execute(
        select(HomeNotification.id).where(
            HomeNotification.household_id == household_id,
            HomeNotification.kind == kind,
            HomeNotification.read_at.is_(None),
        )
    )
    return result.first() is not None


async def _created_today(db: AsyncSession, household_id: str, kind: str) -> bool:
    start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    result = await db.execute(
        select(HomeNotification.id).where(
            HomeNotification.household_id == household_id,
            HomeNotification.kind == kind,
            HomeNotification.created_at >= start,
        )
    )
    return result.first() is not None


async def _user_email(db: AsyncSession, user_id: uuid.UUID) -> str | None:
    result = await db.execute(select(User.email).where(User.id == user_id))
    email = result.scalar_one_or_none()
    text = (email or "").strip()
    return text or None
