"""
Signed one-click unsubscribe tokens.

Not a JWT on purpose: a token that ends up in an email must never be usable as an access token, so it has its own format and its
own key (derived from the JWT secret with a different label). `payload.mac`, both base64url: the payload is `<user id>:<scope>`
and the mac is HMAC-SHA256 over it. There is no expiry, because an email is read months later and the only thing the token can
do is switch one kind of email off for one user.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import uuid

from app.core.config import settings

SCOPE_REPORTS = "reports"
_SCOPES = frozenset({SCOPE_REPORTS})


def _key() -> bytes:
    return hashlib.sha256(b"volta-email-unsubscribe:" + settings.JWT_SECRET_KEY.encode()).digest()


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign_unsubscribe(user_id: uuid.UUID, scope: str = SCOPE_REPORTS) -> str:
    if scope not in _SCOPES:
        raise ValueError(f"unknown unsubscribe scope {scope!r}")
    payload = f"{user_id}:{scope}".encode()
    return f"{_b64(payload)}.{_b64(hmac.new(_key(), payload, hashlib.sha256).digest())}"


def verify_unsubscribe(token: str) -> tuple[uuid.UUID, str] | None:
    """The user id and scope the token was signed for, or None for anything that is not a valid token."""
    try:
        payload_part, mac_part = token.split(".", 1)
        payload, mac = _unb64(payload_part), _unb64(mac_part)
        if not hmac.compare_digest(hmac.new(_key(), payload, hashlib.sha256).digest(), mac):
            return None
        user_part, scope = payload.decode().split(":", 1)
        return (uuid.UUID(user_part), scope) if scope in _SCOPES else None
    except (ValueError, UnicodeDecodeError):
        return None
