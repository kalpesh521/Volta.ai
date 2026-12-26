"""
Email providers: Resend and SendGrid over their HTTPS APIs, and a console provider for development.

A provider is a small object with one method, `send(message)`. It returns the provider's own message id (or an empty string)
and raises `RecoverableEmailError` (worth retrying) or `PermanentEmailError` (not). Adding Amazon SES or another vendor is one
more class with the same method and one more branch in `resolved_provider_name`.

* The calls are synchronous: they run inside the Celery worker, never on the API's event loop.
* A key is read from settings and sent only in the `Authorization` header. It is never logged and never put in an error.
* The console provider logs the message with the recipient masked and every `token=` value in a link replaced by
  `[redacted]`: a reset or verification token in a log lets anyone who reads the log take over the account. A developer who
  really needs the working link locally sets `EMAIL_CONSOLE_SHOW_LINKS=true` (off by default). Production refuses both the
  console provider (`resolved_provider_name` returns "" there) and that switch.
"""
from __future__ import annotations

import logging
import re
from typing import Protocol

import httpx

from app.core.config import Settings, settings as app_settings
from app.modules.mail.message import (
    EmailMessage,
    PermanentEmailError,
    RecoverableEmailError,
    mask_address,
    split_address,
)

logger = logging.getLogger("volta.mail.providers")
console_logger = logging.getLogger("volta.mail.console")

RESEND_URL = "https://api.resend.com/emails"
SENDGRID_URL = "https://api.sendgrid.com/v3/mail/send"
_RETRY_STATUSES = frozenset({408, 425, 429})
_TAG_VALUE = re.compile(r"[^A-Za-z0-9_-]")
# The one-time secret in a reset, verification or unsubscribe link travels as `?token=...`.
_LINK_TOKEN = re.compile(r"([?&]token=)[^&\s\"'<>]+", re.IGNORECASE)
REDACTED = "[redacted]"


def redact_link_tokens(text: str) -> str:
    """Replace the value of every `token=` query parameter, so a logged message carries no usable link."""
    return _LINK_TOKEN.sub(lambda m: m.group(1) + REDACTED, text)


class EmailProvider(Protocol):
    name: str

    def send(self, message: EmailMessage) -> str: ...


def _raise_for_status(response: httpx.Response) -> None:
    if response.status_code < 300:
        return
    # The provider's error text explains what to fix (unverified sender, bad key). It does not contain our key.
    detail = f"{response.status_code} {response.text[:200]}"
    if response.status_code in _RETRY_STATUSES or response.status_code >= 500:
        raise RecoverableEmailError(detail)
    raise PermanentEmailError(detail)


def _post(client: httpx.Client | None, url: str, *, headers: dict, json: dict, timeout: float) -> httpx.Response:
    try:
        if client is not None:
            return client.post(url, headers=headers, json=json, timeout=timeout)
        return httpx.post(url, headers=headers, json=json, timeout=timeout)
    except httpx.TransportError as exc:  # timeouts, refused connections, TLS failures
        raise RecoverableEmailError(type(exc).__name__) from exc


class ResendProvider:
    name = "resend"

    def __init__(self, api_key: str, sender: str, *, reply_to: str = "", timeout: float = 10.0, client: httpx.Client | None = None):
        self._key, self._sender, self._reply_to = api_key.strip(), sender.strip(), reply_to.strip()
        self._timeout, self._client = timeout, client

    def send(self, message: EmailMessage) -> str:
        payload: dict = {"from": self._sender, "to": [message.to], "subject": message.subject, "text": message.text}
        if message.html:
            payload["html"] = message.html
        if self._reply_to:
            payload["reply_to"] = self._reply_to
        if message.headers:
            payload["headers"] = dict(message.headers)
        if message.category:
            payload["tags"] = [{"name": "category", "value": _TAG_VALUE.sub("_", message.category)[:256]}]
        headers = {"Authorization": f"Bearer {self._key}"}
        if message.message_id:
            headers["Idempotency-Key"] = message.message_id  # a retry of the same message is not sent twice
        response = _post(self._client, RESEND_URL, headers=headers, json=payload, timeout=self._timeout)
        _raise_for_status(response)
        try:
            return str(response.json().get("id", ""))
        except ValueError:
            return ""


class SendGridProvider:
    name = "sendgrid"

    def __init__(self, api_key: str, sender: str, *, reply_to: str = "", timeout: float = 10.0, client: httpx.Client | None = None):
        self._key, self._sender, self._reply_to = api_key.strip(), sender.strip(), reply_to.strip()
        self._timeout, self._client = timeout, client

    def send(self, message: EmailMessage) -> str:
        sender_name, sender_email = split_address(self._sender)
        from_field = {"email": sender_email, **({"name": sender_name} if sender_name else {})}
        content = [{"type": "text/plain", "value": message.text}]  # SendGrid requires text/plain first
        if message.html:
            content.append({"type": "text/html", "value": message.html})
        payload: dict = {
            "personalizations": [{"to": [{"email": message.to}]}],
            "from": from_field,
            "subject": message.subject,
            "content": content,
        }
        if self._reply_to:
            payload["reply_to"] = {"email": split_address(self._reply_to)[1]}
        if message.headers:
            payload["headers"] = dict(message.headers)
        if message.category:
            payload["categories"] = [message.category[:255]]
        if message.message_id:
            payload["custom_args"] = {"message_id": message.message_id}
        response = _post(self._client, SENDGRID_URL, headers={"Authorization": f"Bearer {self._key}"}, json=payload, timeout=self._timeout)
        _raise_for_status(response)
        return response.headers.get("X-Message-Id", "")


class ConsoleProvider:
    """
    Development only: writes the message to the log instead of sending it.

    The recipient is masked and link tokens are redacted unless `show_links` is set (EMAIL_CONSOLE_SHOW_LINKS, refused in
    production).
    """

    name = "console"

    def __init__(self, *, show_links: bool = False) -> None:
        self._show_links = show_links

    def send(self, message: EmailMessage) -> str:
        body = message.text if self._show_links else redact_link_tokens(message.text)
        console_logger.warning(
            "EMAIL (console provider, nothing was sent)\nTo: %s\nSubject: %s\nCategory: %s\n\n%s",
            mask_address(message.to), message.subject, message.category, body,
        )
        return "console"


def console_links_allowed(config: Settings) -> bool:
    """EMAIL_CONSOLE_SHOW_LINKS, never honoured in production."""
    return bool(config.EMAIL_CONSOLE_SHOW_LINKS) and config.ENVIRONMENT.strip().lower() != "production"


def resolved_provider_name(config: Settings | None = None) -> str:
    """
    "resend", "sendgrid", "console" or "" (email off).

    An explicit `EMAIL_PROVIDER` whose key is missing is OFF, never a silent switch to the other vendor. With none set, a
    provider that has a key is used. `console` needs no key but is refused in production.
    """
    config = config or app_settings
    explicit = (config.EMAIL_PROVIDER or "").strip().lower()
    resend_key, sendgrid_key = bool(config.RESEND_API_KEY.strip()), bool(config.SENDGRID_API_KEY.strip())
    if explicit == "console":
        return "" if config.ENVIRONMENT.strip().lower() == "production" else "console"
    if explicit == "resend":
        return "resend" if resend_key else ""
    if explicit == "sendgrid":
        return "sendgrid" if sendgrid_key else ""
    if explicit:
        return ""  # a name nobody supports
    if resend_key:
        return "resend"
    if sendgrid_key:
        return "sendgrid"
    return ""


def email_configured(config: Settings | None = None) -> bool:
    return resolved_provider_name(config) != ""


def build_provider(config: Settings | None = None, *, client: httpx.Client | None = None) -> EmailProvider | None:
    config = config or app_settings
    name = resolved_provider_name(config)
    if name == "resend":
        return ResendProvider(config.RESEND_API_KEY, config.EMAIL_FROM, reply_to=config.EMAIL_REPLY_TO, timeout=config.EMAIL_TIMEOUT_SECONDS, client=client)
    if name == "sendgrid":
        return SendGridProvider(config.SENDGRID_API_KEY, config.EMAIL_FROM, reply_to=config.EMAIL_REPLY_TO, timeout=config.EMAIL_TIMEOUT_SECONDS, client=client)
    if name == "console":
        return ConsoleProvider(show_links=console_links_allowed(config))
    return None
