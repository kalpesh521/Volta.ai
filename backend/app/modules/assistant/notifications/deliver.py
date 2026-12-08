"""
Save a notification, invalidate the list cache, then fan out to online users and email (the in-app delivery).

Other channels (`channels.py`, today only the signed webhook for `push`) are extra copies sent after the row is committed and
never able to block or undo the in-app delivery.

The user's notification preferences (`preferences.py`) decide, for non-critical kinds, whether the live pop-up is sent and
whether the notification is emailed now, held for the end of quiet hours (`email_status="deferred"`, released by the alert
worker through `release_deferred_emails`), or not at all. Critical alerts are always popped up and emailed.
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone, tzinfo
from functools import lru_cache
from zoneinfo import ZoneInfo

from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError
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
from app.modules.assistant.domain.alerts import DEFAULT_TIMEZONE, local_day_start, priority_for
from app.modules.assistant.notifications.preferences import Preferences, delivery_plan, in_quiet_hours, load_preferences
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
    zone: tzinfo | None = None,
    now: datetime | None = None,
) -> HomeNotification | None:
    """
    Save and deliver one notification; None when de-duplication suppressed it.

    `dedupe`: "unread" (one open notification per home and kind), "today" (one per local calendar day of the home, `zone`,
    default Asia/Kolkata) or "none" (callers that rate-limit themselves: a rule has a cooldown and a daily cap).
    """
    now = now or datetime.now(timezone.utc)
    if dedupe == "today" and await _created_today(db, household_id, kind, zone or ZoneInfo(DEFAULT_TIMEZONE), now):
        return None
    if dedupe not in ("today", "none") and await _open_kind(db, household_id, kind):
        return None
    priority = priority_for(kind)
    plan = delivery_plan(kind, await load_preferences(db, user_id), now)
    row = HomeNotification(
        user_id=user_id,
        household_id=household_id,
        kind=kind,
        priority=priority,
        title=title[:160],
        body=body[:500],
        ref_id=ref_id,
        email_status={"send": "pending", "defer": "deferred"}.get(plan.email, "skipped"),
        created_at=now,
    )
    try:
        async with db.begin_nested():  # the partial unique index refuses a second open alert of a kind (a concurrent writer)
            db.add(row)
            await db.flush()
    except IntegrityError:
        return None
    await InAppChannel(db, row, popup=plan.in_app_popup).send(OutboundNotification.from_row(row))
    if plan.email != "off":
        channels = [name for name in channels if name != "email"]  # emailed by the alert path already: never twice
    send_extra_channels_after_commit(db, row, channels)
    return row


class InAppChannel:
    """
    The product's own delivery: the list cache, the WebSocket feed and the critical-alert email. The row is already saved by
    the time it runs, and an error here is the caller's error (a notification that cannot be fanned out is a failure).
    """

    name = IN_APP

    def __init__(self, db: AsyncSession, row: HomeNotification, *, popup: bool = True) -> None:
        self._db, self._row, self._popup = db, row, popup

    async def send(self, message: OutboundNotification) -> DeliveryResult:
        await fan_out(self._db, self._row, popup=self._popup)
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


async def fan_out(db: AsyncSession, row: HomeNotification, *, popup: bool = True) -> None:
    """The cache always; the live pop-up unless the user turned it off; the email when it is due now ("pending")."""
    if popup:
        await publish(row.household_id, notification_event(row))
    await notification_cache.invalidate(str(row.user_id), row.household_id)
    if row.email_status == "pending":
        row.email_status = await _queue_email(db, row)


async def _queue_email(db: AsyncSession, row: HomeNotification) -> str:
    """
    Email a notification once the transaction commits (a rolled-back alert is never emailed): the critical-alert template
    for critical ones, the plain notification template otherwise. The status is "queued", or "skipped" with no provider or
    no usable address. Delivery trouble later is the email worker's.
    """
    address = await _user_email(db, row.user_id)
    if not address or not email_configured():
        return "skipped"
    template = "critical_alert" if row.priority == "critical" else "notification"
    DeferredMailer(db).send(template, address, title=row.title, body=row.body, app_url=links.app_url())
    return "queued"


DEFERRED_EMAIL_MAX_AGE = timedelta(hours=24)  # held longer than a day, an email is news nobody needs: dropped


async def release_deferred_emails(db: AsyncSession, now: datetime | None = None, *, limit: int = 200) -> int:
    """
    Send the emails held back by quiet hours whose quiet hours have ended. Called by the alert worker every pass.
    Returns how many were queued. Older than a day: marked "skipped" instead (the in-app copy is still there).
    """
    now = now or datetime.now(timezone.utc)
    result = await db.execute(
        select(HomeNotification)
        .where(HomeNotification.email_status == "deferred")
        .order_by(HomeNotification.created_at)
        .limit(limit)
    )
    queued = 0
    prefs_cache: dict[uuid.UUID, Preferences] = {}
    for row in result.scalars():
        created = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=timezone.utc)
        if now - created > DEFERRED_EMAIL_MAX_AGE:
            row.email_status = "skipped"
            continue
        if row.user_id not in prefs_cache:
            prefs_cache[row.user_id] = await load_preferences(db, row.user_id)
        prefs = prefs_cache[row.user_id]
        if in_quiet_hours(now, prefs.quiet_hours):
            continue
        row.email_status = await _queue_email(db, row)
        queued += row.email_status == "queued"
    await db.flush()
    return queued


async def _open_kind(db: AsyncSession, household_id: str, kind: str) -> bool:
    result = await db.execute(
        select(HomeNotification.id).where(
            HomeNotification.household_id == household_id,
            HomeNotification.kind == kind,
            HomeNotification.read_at.is_(None),
        )
    )
    return result.first() is not None


async def _created_today(db: AsyncSession, household_id: str, kind: str, zone: tzinfo, now: datetime) -> bool:
    """Created since midnight of the home's local day (IST for Indian homes), not UTC midnight (05:30 IST)."""
    start = local_day_start(now, zone).astimezone(timezone.utc)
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
