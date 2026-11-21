"""
Celery tasks for email. One worker process delivers everything:

    celery -A app.modules.mail.tasks:celery_app worker --loglevel=info -Q suryaa.notifications -P threads --concurrency=4

(`docker compose up email-worker` runs exactly this.) The threads pool is deliberate: sending is network wait, and one
process keeps the Prometheus counters on one `/metrics` port (`WORKER_METRICS_PORT`).

Delivery is at least once. `task_acks_late` re-delivers a message if the worker dies mid-send, so the same email can be sent
twice in that rare case; Resend is given an idempotency key per message to absorb it.
"""
from __future__ import annotations

import logging

from celery import Celery
from celery.signals import worker_init

from app.core.config import settings
from app.core.metrics import EMAIL_DELIVERIES, start_worker_metrics_server
from app.modules.mail.message import PermanentEmailError, RecoverableEmailError, TemplateError
from app.modules.mail.sender import deliver_email, deliver_templated

logger = logging.getLogger("volta.mail.worker")

celery_app = Celery(
    "suryaa",
    broker=(settings.CELERY_BROKER_URL or "").strip() or settings.RABBITMQ_URL,
)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,
    task_acks_late=True,
    task_default_queue="suryaa.notifications",
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_connection_timeout=5,
)


@worker_init.connect
def _start_metrics(**_kwargs) -> None:
    try:
        start_worker_metrics_server(settings.WORKER_METRICS_PORT)
    except OSError:  # the port is taken (a second worker on the same host): the worker still works
        logger.warning("worker metrics port %s is not available", settings.WORKER_METRICS_PORT)


@celery_app.task(bind=True, name="suryaa.send_email", max_retries=settings.EMAIL_MAX_RETRIES)
def send_email(self, template: str, to_email: str, context: dict, message_id: str = "") -> str:
    """Render `template` with `context` and send it. Retries a recoverable failure with a doubling pause."""
    try:
        return deliver_templated(template, to_email, context, message_id)
    except RecoverableEmailError as exc:
        attempt = self.request.retries
        if attempt >= self.max_retries:
            logger.error("email gave up template=%s after %d retries: %s", template, attempt, exc)
            EMAIL_DELIVERIES.labels(template=template, outcome="failed").inc()
            return "failed"
        EMAIL_DELIVERIES.labels(template=template, outcome="retried").inc()
        raise self.retry(exc=exc, countdown=settings.EMAIL_RETRY_BASE_SECONDS * (2**attempt))
    except (PermanentEmailError, TemplateError) as exc:
        logger.error("email rejected template=%s: %s", template, exc)
        EMAIL_DELIVERIES.labels(template=template, outcome="failed").inc()
        return "failed"


@celery_app.task(bind=True, name="suryaa.send_alert_email", max_retries=3, default_retry_delay=30)
def send_alert_email(self, to_email: str, subject: str, text: str) -> str:
    """The first version's task, kept so messages queued before an upgrade are still delivered."""
    try:
        return deliver_email(to_email, subject, text)
    except RecoverableEmailError as exc:
        raise self.retry(exc=exc)
    except PermanentEmailError:
        return "failed"
