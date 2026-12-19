"""
Random identifiers and keyed hashes used by the OAuth server. Nothing here does I/O.

* Authorization codes: 256 bits (RFC 6749 §10.10 asks for at least 128). Stored only as their SHA-256.
* Refresh tokens: 256 bits, prefixed `vmr_` so a leaked one is recognisable to secret scanners and so the token endpoint
  can tell one from an access token (a JWT) without parsing it. Stored only as their SHA-256.
* Consent request ids: 128 bits. They appear in the consent page URL; the request is also bound to the first user
  who opens it, so a leaked id alone is not enough to act on it.
* Client secrets of confidential clients are never stored: each is HMAC(server key, client_id), recomputed on lookup.
  Rotating the key invalidates every client secret (and the key is the JWT key, so every token too).
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets

REFRESH_TOKEN_PREFIX = "vmr_"
_TOKEN_BYTES = 32
_REQUEST_ID_BYTES = 16
REQUEST_ID_PATTERN = r"^[A-Za-z0-9_-]{22}$"  # token_urlsafe(16)
_REQUEST_ID_RE = re.compile(REQUEST_ID_PATTERN)
_CLIENT_SECRET_LABEL = b"volta-mcp-oauth-client-secret:"
_IP_HASH_LABEL = b"volta-mcp-oauth-registration-ip:"


def new_authorization_code() -> str:
    return secrets.token_urlsafe(_TOKEN_BYTES)


def new_refresh_token() -> str:
    return REFRESH_TOKEN_PREFIX + secrets.token_urlsafe(_TOKEN_BYTES)


def new_request_id() -> str:
    return secrets.token_urlsafe(_REQUEST_ID_BYTES)


def is_request_id(value: str) -> bool:
    return bool(_REQUEST_ID_RE.fullmatch(value or ""))


def looks_like_refresh_token(value: str) -> bool:
    return isinstance(value, str) and value.startswith(REFRESH_TOKEN_PREFIX)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class KeyedHasher:
    """Derives client secrets and hashes registration IPs with one server key, each under its own label."""

    def __init__(self, key: str) -> None:
        if not key:
            raise ValueError("a non-empty key is required")
        self._key = key.encode()

    def client_secret(self, client_id: str) -> str:
        return self._mac(_CLIENT_SECRET_LABEL, client_id)

    def ip_hash(self, ip: str) -> str:
        return self._mac(_IP_HASH_LABEL, ip)

    def _mac(self, label: bytes, value: str) -> str:
        return hmac.new(self._key, label + value.encode(), hashlib.sha256).hexdigest()
