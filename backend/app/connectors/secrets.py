"""
Seal and open a connection's vendor credentials (AES-256-GCM).

Stored form: base64(nonce || ciphertext+tag) of the credentials JSON, with the household id as authenticated data, so
a sealed blob copied onto another home's row does not open. The key comes from `CONNECTOR_SECRET_KEY`
(urlsafe base64, 32 bytes; same format as the PII vault key).

Empty key: outside production a key is derived from `JWT_SECRET_KEY` so local stacks work without setup, with a
warning; in production `connector_key()` raises, and the API and the worker call it at startup so they refuse to boot.

Credentials are never returned by an API, never logged, and never put in an exception message.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.agents_platform.guardrails.pii.vault import generate_key, parse_key

logger = logging.getLogger("volta.connectors.secrets")

_NONCE_BYTES = 12
_DEV_KEY_LABEL = b"volta-connector-dev-key|"

__all__ = ["CredentialsError", "connector_key", "decrypt_credentials", "encrypt_credentials", "generate_key"]


class CredentialsError(Exception):
    """The stored credentials could not be opened (wrong key, tampered or corrupt). Message holds no secret."""


def connector_key(settings: Any | None = None) -> bytes:
    """The AES key. Raises RuntimeError in production when `CONNECTOR_SECRET_KEY` is unset or malformed."""
    if settings is None:
        from app.core.config import settings as app_settings

        settings = app_settings
    encoded = (getattr(settings, "CONNECTOR_SECRET_KEY", "") or "").strip()
    production = str(getattr(settings, "ENVIRONMENT", "")).lower() == "production"
    if encoded:
        try:
            return parse_key(encoded)
        except (ValueError, TypeError) as exc:
            raise RuntimeError("CONNECTOR_SECRET_KEY must be urlsafe base64 of exactly 32 bytes") from exc
    if production:
        raise RuntimeError("CONNECTOR_SECRET_KEY must be set when ENVIRONMENT=production (inverter credentials at rest)")
    logger.warning("CONNECTOR_SECRET_KEY is empty: using a development key derived from JWT_SECRET_KEY")
    return hashlib.sha256(_DEV_KEY_LABEL + str(getattr(settings, "JWT_SECRET_KEY", "")).encode()).digest()


def encrypt_credentials(credentials: dict[str, Any], *, household_id: str, key: bytes | None = None) -> str:
    raw = json.dumps(credentials, separators=(",", ":"), sort_keys=True).encode()
    nonce = os.urandom(_NONCE_BYTES)
    sealed = AESGCM(key or connector_key()).encrypt(nonce, raw, household_id.encode())
    return base64.b64encode(nonce + sealed).decode()


def decrypt_credentials(blob: str | None, *, household_id: str, key: bytes | None = None) -> dict[str, Any]:
    if not blob:
        return {}
    try:
        raw = base64.b64decode(blob.encode(), validate=True)
        opened = AESGCM(key or connector_key()).decrypt(raw[:_NONCE_BYTES], raw[_NONCE_BYTES:], household_id.encode())
        value = json.loads(opened.decode())
    except (InvalidTag, ValueError, UnicodeDecodeError):
        # `from None`: the chained exception could carry plaintext fragments (a JSON decode error quotes its input).
        raise CredentialsError("stored credentials could not be decrypted") from None
    if not isinstance(value, dict):
        raise CredentialsError("stored credentials are not an object")
    return value
