"""Render a template and hand it to the provider. Synchronous: it runs in the mail worker (and in tests)."""
from __future__ import annotations

import logging
from collections.abc import Mapping

from app.core.config import Settings
from app.core.metrics import EMAIL_DELIVERIES
from app.modules.mail.message import EmailMessage, mask_address
from app.modules.mail.providers import EmailProvider, build_provider
from app.modules.mail.templates import render

logger = logging.getLogger("volta.mail")


def deliver_templated(
    template: str,
    to_email: str,
    context: Mapping[str, str],
    message_id: str = "",
    *,
    config: Settings | None = None,
    provider: EmailProvider | None = None,
) -> str:
    """
    "sent" or "skipped" (no provider is configured). Raises `RecoverableEmailError`, `PermanentEmailError` or `TemplateError`.

    The recipient is logged masked, and never the subject, the body or a link: reset and verification links are credentials.
    """
    provider = provider if provider is not None else build_provider(config)
    if provider is None:
        EMAIL_DELIVERIES.labels(template=template, outcome="skipped").inc()
        return "skipped"
    rendered = render(template, context)
    message = EmailMessage(
        to=to_email,
        subject=rendered.subject,
        text=rendered.text,
        html=rendered.html,
        headers=rendered.headers,
        category=template,
        message_id=message_id,
    )
    provider_id = provider.send(message)
    EMAIL_DELIVERIES.labels(template=template, outcome="sent").inc()
    logger.info("email sent template=%s provider=%s to=%s provider_id=%s", template, provider.name, mask_address(to_email), provider_id or "-")
    return "sent"


def deliver_email(to_email: str, subject: str, text: str, *, config: Settings | None = None, provider: EmailProvider | None = None) -> str:
    """A plain-text message with a caller-written subject. Kept for emails queued by the first version of the alert task."""
    provider = provider if provider is not None else build_provider(config)
    if provider is None:
        return "skipped"
    provider.send(EmailMessage(to=to_email, subject=" ".join(subject.split())[:200], text=text, category="alert"))
    return "sent"
