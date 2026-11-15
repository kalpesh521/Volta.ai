"""
The `push` channel: a signed webhook (tracker 4.4).

There is no push provider in this project. This channel posts each notification to **one https URL the operator put in the
configuration** (`AI_PUSH_WEBHOOK_URL`), where a small service (or a real FCM / APNs bridge) takes it from there. It is off
unless both the URL and a secret are set.

What makes it safe to leave on:

* **The destination is configuration, never input.** No request, rule, notification or model output can name a URL. The URL
  must be https, must not carry credentials, and must not be a private, loopback or link-local address literal (including
  the cloud metadata address). Redirects are **not followed**, so an https endpoint cannot send the request on to somewhere
  else. (Hostnames are not re-resolved against private ranges: the host is the operator's own.)
* **Every request is signed.** `X-Volta-Signature: sha256=<hex>` is HMAC-SHA256 over `"<timestamp>.<body>"` with the secret;
  `X-Volta-Timestamp` is the Unix time in seconds, so the receiver can reject replays; `X-Volta-Id` is the notification id,
  the receiver's idempotency key (a retry sends the same id). A URL without a secret is refused, never sent unsigned.
* **Bounded.** A timeout per attempt, at most `AI_PUSH_WEBHOOK_MAX_ATTEMPTS` attempts with a doubling pause, retrying only
  timeouts, connection errors, 429 and 5xx. Any other 4xx is final.
* **Nothing but what the in-app list shows**: `OutboundNotification.to_payload()`. The secret and the body are never logged.

The payload is a JSON object with the fields `id`, `kind`, `priority`, `title`, `body`, `created_at` and `recipient`.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import json
import logging
import time
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx

from app.ai.config import AISettings
from app.modules.assistant.notifications.channels import PUSH, DeliveryResult, OutboundNotification

logger = logging.getLogger("volta.notifications.push")

SIGNATURE_HEADER = "X-Volta-Signature"
TIMESTAMP_HEADER = "X-Volta-Timestamp"
ID_HEADER = "X-Volta-Id"
_RETRY_STATUSES = frozenset({408, 425, 429})


class PushConfigError(ValueError):
    """The webhook URL or secret is not acceptable. The channel is then not built (push stays off)."""


def validate_webhook_url(url: str) -> str:
    """Return the URL if it is an acceptable destination, else raise `PushConfigError`."""
    parts = urlsplit(url.strip())
    if parts.scheme != "https":
        raise PushConfigError("the push webhook URL must start with https://")
    host = parts.hostname
    if not host:
        raise PushConfigError("the push webhook URL has no host")
    if parts.username or parts.password:
        raise PushConfigError("the push webhook URL must not contain credentials")
    if host.lower() in {"localhost", "localhost.localdomain"} or host.lower().endswith(".localhost"):
        raise PushConfigError("the push webhook URL must not point at localhost")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return url.strip()  # a name, not an address literal
    if not address.is_global:  # private, loopback, link-local (169.254.169.254 included), reserved, unspecified
        raise PushConfigError("the push webhook URL must not be a private or local address")
    return url.strip()


def sign(secret: str, timestamp: str, body: bytes) -> str:
    """`sha256=<hex>` of the HMAC-SHA256 of `"<timestamp>.<body>"`. The receiver recomputes it the same way."""
    mac = hmac.new(secret.encode("utf-8"), timestamp.encode("ascii") + b"." + body, hashlib.sha256)
    return "sha256=" + mac.hexdigest()


class WebhookPushChannel:
    name = PUSH

    def __init__(
        self,
        url: str,
        secret: str,
        *,
        timeout_seconds: float = 3.0,
        max_attempts: int = 3,
        backoff_seconds: float = 0.5,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], object] = asyncio.sleep,
    ) -> None:
        if not secret.strip():
            raise PushConfigError("a push webhook needs a secret: requests are never sent unsigned")
        self._url = validate_webhook_url(url)
        self._secret = secret
        self._timeout = timeout_seconds
        self._max_attempts = max(1, max_attempts)
        self._backoff = backoff_seconds
        self._transport = transport
        self._clock = clock
        self._sleep = sleep

    async def send(self, message: OutboundNotification) -> DeliveryResult:
        body = json.dumps(message.to_payload(), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        last = "no attempt"
        async with httpx.AsyncClient(transport=self._transport, timeout=self._timeout, follow_redirects=False) as client:
            for attempt in range(1, self._max_attempts + 1):
                timestamp = str(int(self._clock()))  # a retry is a new request: a fresh timestamp, the same id
                headers = {
                    "Content-Type": "application/json",
                    ID_HEADER: message.id,
                    TIMESTAMP_HEADER: timestamp,
                    SIGNATURE_HEADER: sign(self._secret, timestamp, body),
                }
                try:
                    response = await client.post(self._url, content=body, headers=headers)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    last = type(exc).__name__
                else:
                    if response.is_success:
                        return DeliveryResult(PUSH, "sent", f"http {response.status_code} after {attempt} attempt(s)")
                    last = f"http {response.status_code}"
                    if response.status_code not in _RETRY_STATUSES and response.status_code < 500:
                        return DeliveryResult(PUSH, "failed", last)  # a 4xx the receiver means: retrying cannot help
                if attempt < self._max_attempts:
                    await self._sleep(self._backoff * 2 ** (attempt - 1))
        logger.warning("push webhook gave up on notification %s after %d attempt(s): %s", message.id, self._max_attempts, last)
        return DeliveryResult(PUSH, "failed", f"{last} after {self._max_attempts} attempt(s)")


def build_push_channel(settings: AISettings, *, transport: httpx.AsyncBaseTransport | None = None) -> WebhookPushChannel | None:
    """The webhook channel if it is configured, else None. A bad URL or a missing secret is logged and leaves push off."""
    url = (settings.AI_PUSH_WEBHOOK_URL or "").strip()
    if not url:
        return None
    secret = settings.AI_PUSH_WEBHOOK_SECRET.get_secret_value() if settings.AI_PUSH_WEBHOOK_SECRET else ""
    try:
        return WebhookPushChannel(
            url,
            secret,
            timeout_seconds=settings.AI_PUSH_WEBHOOK_TIMEOUT_SECONDS,
            max_attempts=settings.AI_PUSH_WEBHOOK_MAX_ATTEMPTS,
            backoff_seconds=settings.AI_PUSH_WEBHOOK_BACKOFF_SECONDS,
            transport=transport,
        )
    except PushConfigError as exc:
        logger.error("push notifications are OFF: %s", exc)
        return None
