"""The links that go into emails, built from configuration. The frontend owns the pages; the API owns unsubscribe."""
from __future__ import annotations

import uuid
from urllib.parse import urlencode

from app.core.config import settings
from app.modules.mail.unsubscribe import sign_unsubscribe


def _join(base: str, path: str, query: dict[str, str] | None = None) -> str:
    url = base.rstrip("/") + "/" + path.lstrip("/")
    return f"{url}?{urlencode(query)}" if query else url


def app_url() -> str:
    return settings.FRONTEND_URL.rstrip("/") + "/"


def password_reset_url(raw_token: str) -> str:
    return _join(settings.FRONTEND_URL, settings.PASSWORD_RESET_URL_PATH, {"token": raw_token})


def verify_email_url(raw_token: str) -> str:
    return _join(settings.FRONTEND_URL, settings.EMAIL_VERIFY_URL_PATH, {"token": raw_token})


def unsubscribe_url(user_id: uuid.UUID, scope: str = "reports") -> str:
    return _join(settings.API_PUBLIC_URL, "/auth/email/unsubscribe", {"token": sign_unsubscribe(user_id, scope)})
