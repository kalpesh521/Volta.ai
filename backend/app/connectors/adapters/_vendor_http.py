"""
HTTP plumbing for cloud adapters that need more than `_http.get_json`: POST bodies, request headers (a token), and the
response headers (Huawei returns its session token in one). Same rules as `_http`: every failure becomes an
`AdapterError` whose text is written here, never copied from httpx or the vendor, so no URL, token or password can end
up in `last_error`, a log line or an API response.

Also holds two small per-process caches the strict-rate-limit vendors need:

* `TtlCache`: discovery results (plant / device lists) that the vendors allow only a few times a day.
* the reading reuse window: "Test connection" followed by "Save" calls the adapter twice within seconds, and a vendor
  that allows one call per 5 minutes would refuse the second one. Its data only refreshes every 5 minutes anyway, so
  the adapter hands back the reading it fetched moments ago instead of calling again.
"""
from __future__ import annotations

import hashlib
from collections.abc import Callable
from typing import Any, Generic, TypeVar

import httpx

from app.connectors.adapters._http import DEFAULT_TIMEOUT, MAX_BODY_BYTES
from app.connectors.contracts import AdapterError

T = TypeVar("T")


async def request_json(
    method: str,
    url: str,
    *,
    label: str,
    headers: dict[str, str] | None = None,
    params: dict[str, str] | None = None,
    data: dict[str, str] | None = None,
    json_body: Any = None,
    transport: httpx.AsyncBaseTransport | None = None,
    timeout: httpx.Timeout = DEFAULT_TIMEOUT,
) -> tuple[Any, httpx.Response]:
    """Send one request and return (parsed JSON, response). `label` names the vendor in error messages."""
    send_headers = {"Accept": "application/json"}
    send_headers.update(headers or {})
    try:
        async with httpx.AsyncClient(transport=transport, timeout=timeout, follow_redirects=False) as client:
            response = await client.request(
                method, url, params=params, data=data, json=json_body, headers=send_headers
            )
    except httpx.TimeoutException:
        raise AdapterError(f"{label} did not answer in time", retryable=True) from None
    except httpx.HTTPError:
        raise AdapterError(f"Could not reach {label}", retryable=True) from None

    status = response.status_code
    if status in (401, 403):
        raise AdapterError(f"{label} rejected the credentials", retryable=False, auth=True)
    if status == 404:
        raise AdapterError(f"{label} does not know this address (HTTP 404)", retryable=False)
    if status == 429:
        raise AdapterError(f"{label} rate limit reached; will retry later", retryable=True)
    if status >= 500:
        raise AdapterError(f"{label} is unavailable (HTTP {status})", retryable=True)
    if status >= 300:
        raise AdapterError(f"{label} answered HTTP {status}", retryable=False)
    if len(response.content) > MAX_BODY_BYTES:
        raise AdapterError(f"{label} sent an unexpectedly large response", retryable=False)
    try:
        return response.json(), response
    except ValueError:
        raise AdapterError(f"{label} sent a response that is not JSON", retryable=True) from None


def credential_key(*parts: str) -> str:
    """A cache key for a credential set. Hashed, so a cache dump or a debugger never shows a secret."""
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part.encode("utf-8"))
        digest.update(b"\x00")
    return digest.hexdigest()


class TtlCache(Generic[T]):
    """A tiny per-process cache with expiry. Not shared between worker replicas (documented as a known limit)."""

    def __init__(self, ttl_s: float, monotonic: Callable[[], float], *, max_entries: int = 2048) -> None:
        self._ttl = ttl_s
        self._monotonic = monotonic
        self._max = max_entries
        self._items: dict[str, tuple[float, T]] = {}

    def get(self, key: str) -> T | None:
        hit = self._items.get(key)
        if hit is None:
            return None
        stored_at, value = hit
        if self._monotonic() - stored_at >= self._ttl:
            self._items.pop(key, None)
            return None
        return value

    def put(self, key: str, value: T) -> None:
        if len(self._items) >= self._max and key not in self._items:
            # Drop the oldest entry: the cache only saves vendor calls, losing an entry is harmless.
            oldest = min(self._items, key=lambda k: self._items[k][0])
            self._items.pop(oldest, None)
        self._items[key] = (self._monotonic(), value)

    def drop(self, key: str) -> None:
        self._items.pop(key, None)
