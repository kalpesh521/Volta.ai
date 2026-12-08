"""
Queueing an email. Two implementations of one small port, `MailPort.send(template, to, **context)`.

* `CeleryMailer` puts the message on the `suryaa.notifications` queue now. Use it where the caller has already committed (a
  background channel, a worker).
* `DeferredMailer(db)` waits for the request's transaction to commit and queues then. A password-reset token is a row in that
  transaction: queueing before the commit could email a link whose token a rollback then deletes, and a rolled-back signup
  must not welcome a user who does not exist. A rollback discards the pending emails.

Both check the template and its context immediately, so a missing field is an error in the code that asked, not a silent
failure in the worker. Both return a status string and **never raise for delivery trouble**: a broker outage must not fail a
signup or a password-reset request. The status is "queued", "skipped" (no provider, or no usable address) or "failed".
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Callable
from typing import Protocol

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, settings as app_settings
from app.core.metrics import EMAIL_DELIVERIES
from app.modules.mail.message import mask_address
from app.modules.mail.providers import email_configured
from app.modules.mail.templates import check_context

logger = logging.getLogger("volta.mail")


class MailPort(Protocol):
    def send(self, template: str, to: str, **context: str) -> str: ...


class CeleryMailer:
    def __init__(self, config: Settings | None = None) -> None:
        self._config = config or app_settings

    def send(self, template: str, to: str, **context: str) -> str:
        check_context(template, context)  # a programming error: raise it here
        if not to or "@" not in to or not email_configured(self._config):
            EMAIL_DELIVERIES.labels(template=template, outcome="skipped").inc()
            return "skipped"
        try:
            from app.modules.mail.tasks import send_email  # imported here: the Celery app is built on first use

            send_email.apply_async(args=[template, to, dict(context), uuid.uuid4().hex])
        except Exception:  # noqa: BLE001 - a broker outage must never fail the caller
            logger.warning("email could not be queued template=%s to=%s", template, mask_address(to), exc_info=True)
            EMAIL_DELIVERIES.labels(template=template, outcome="failed").inc()
            return "failed"
        return "queued"


_PENDING = "volta.mail.pending"
_LISTENING = "volta.mail.listening"
_in_flight: set[asyncio.Future] = set()


class DeferredMailer:
    """Queues after the session's transaction commits; a rollback drops the pending emails."""

    def __init__(self, db: AsyncSession, inner: MailPort | None = None) -> None:
        self._db = db
        self._inner: MailPort = inner or CeleryMailer()

    def send(self, template: str, to: str, **context: str) -> str:
        check_context(template, context)
        sync = self._db.sync_session
        if not sync.info.get(_LISTENING):  # once per session; the listeners go away with it
            sync.info[_LISTENING] = True
            event.listen(sync, "after_commit", _flush_pending)
            event.listen(sync, "after_rollback", _discard_pending)
        sync.info.setdefault(_PENDING, []).append(lambda: self._inner.send(template, to, **context))
        return "deferred"


def _flush_pending(session) -> None:
    pending: list[Callable[[], str]] = session.info.pop(_PENDING, None) or []
    for job in pending:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:  # a synchronous caller: do it inline
            _run(job)
            continue
        future = loop.run_in_executor(None, _run, job)  # the queue call blocks on the network: keep it off the event loop
        _in_flight.add(future)
        future.add_done_callback(_in_flight.discard)


def _run(job: Callable[[], str]) -> None:
    try:
        job()
    except Exception:  # noqa: BLE001 - nothing here may reach the request that committed
        logger.warning("deferred email failed", exc_info=True)


def _discard_pending(session) -> None:
    session.info.pop(_PENDING, None)


async def drain_deferred(timeout: float = 5.0) -> None:
    """Wait for queued-after-commit sends in flight (tests, shutdown)."""
    loop = asyncio.get_running_loop()
    # A send started on an event loop that has since closed can never report back to it (its done callback is
    # scheduled on that loop), so it would sit here forever and waiting on it raises "Event loop is closed".
    stale = {future for future in _in_flight if future.get_loop() is not loop}
    _in_flight.difference_update(stale)
    if _in_flight:
        await asyncio.wait(set(_in_flight), timeout=timeout)
