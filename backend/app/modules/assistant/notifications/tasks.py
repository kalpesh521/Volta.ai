"""
Compatibility path for the worker command used before the mail package existed:

    celery -A app.modules.assistant.notifications.tasks:celery_app worker -Q suryaa.notifications

The tasks and the Celery app live in `app.modules.mail.tasks`; this re-exports them so both commands run the same worker.
"""
from app.modules.mail.tasks import celery_app, send_alert_email, send_email  # noqa: F401
