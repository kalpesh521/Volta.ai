"""
Emailing a report to the account holder, right after the Reporter stored it.

* Sent only for a report this run **generated**. A skipped or no-data run never emails, and the report is idempotent per home
  and period, so the same period is never emailed twice by the job.
* Sent only when email is configured, `EMAIL_REPORTS_ENABLED` is on, the account is active and the user has not turned report
  emails off (`users.email_reports_enabled`, switched off by the one-click link in every report email).
* Queued after the transaction commits (`DeferredMailer`), so a report that failed to store is never emailed.
* A failure here is logged and swallowed by the runner: the stored report is the product, the email is a copy of it. A report
  that was stored but whose email could not be queued is not retried by the job (tracker 4.7c).
* Message content is the stored HTML and text, already escaped by `render.py`, plus an unsubscribe footer (`mail/templates.py`).
"""
from __future__ import annotations

import uuid
from collections.abc import Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.ambient.reporter.models import ReportBody
from app.core.config import Settings, settings as app_settings
from app.models.user import User
from app.modules.mail import links
from app.modules.mail.mailer import DeferredMailer, MailPort
from app.modules.mail.providers import email_configured

MailerFactory = Callable[[AsyncSession], MailPort]


class ReportEmailer:
    def __init__(self, mailer_factory: MailerFactory = DeferredMailer, config: Settings | None = None) -> None:
        self._factory = mailer_factory
        self._config = config or app_settings

    async def send(self, db: AsyncSession, user_id: uuid.UUID, body: ReportBody, html: str, text: str) -> str:
        """"queued"-style status: "deferred" or "queued" when an email is on its way, "skipped" when none will be sent."""
        if not self._config.EMAIL_REPORTS_ENABLED or not email_configured(self._config):
            return "skipped"
        user = await db.get(User, user_id)
        if user is None or not user.is_active or not user.email_reports_enabled or not (user.email or "").strip():
            return "skipped"
        return self._factory(db).send(
            "report",
            user.email,
            label=body.label,
            kind=body.kind,
            body_html=html,
            body_text=text,
            unsubscribe_url=links.unsubscribe_url(user.id),
            app_url=links.app_url(),
        )
