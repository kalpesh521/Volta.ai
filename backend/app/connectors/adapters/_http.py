"""
Shared HTTP plumbing for polling adapters: one GET, JSON out, every failure mapped to an `AdapterError`.

Error text is written here, never copied from httpx: an httpx error message contains the request URL, and SolarEdge
puts the API key in the query string. So nothing a vendor or httpx says ends up in `last_error`, a log line or an
API response.
"""
from __future__ import annotations

from typing import Any

import httpx

from app.connectors.contracts import AdapterError

DEFAULT_TIMEOUT = httpx.Timeout(10.0, connect=5.0)
# A power-flow document is a few kB. Anything far larger is not the API we think it is.
MAX_BODY_BYTES = 512 * 1024


async def get_json(
    url: str,
    *,
    params: dict[str, str] | None = None,
    label: str,
    transport: httpx.AsyncBaseTransport | None = None,
    timeout: httpx.Timeout = DEFAULT_TIMEOUT,
) -> Any:
    """GET `url` and return its JSON. `label` names the vendor in error messages ("SolarEdge", "Fronius")."""
    try:
        async with httpx.AsyncClient(transport=transport, timeout=timeout, follow_redirects=False) as client:
            response = await client.get(url, params=params, headers={"Accept": "application/json"})
    except httpx.TimeoutException:
        raise AdapterError(f"{label} did not answer in time", retryable=True) from None
    except httpx.HTTPError:
        raise AdapterError(f"Could not reach {label}", retryable=True) from None

    status = response.status_code
    if status in (401, 403):
        raise AdapterError(f"{label} rejected the credentials", retryable=False, auth=True)
    if status == 404:
        raise AdapterError(f"{label} does not know this site or device (HTTP 404)", retryable=False)
    if status == 429:
        raise AdapterError(f"{label} rate limit reached; will retry later", retryable=True)
    if status >= 500:
        raise AdapterError(f"{label} is unavailable (HTTP {status})", retryable=True)
    if status >= 300:
        raise AdapterError(f"{label} answered HTTP {status}", retryable=False)
    if len(response.content) > MAX_BODY_BYTES:
        raise AdapterError(f"{label} sent an unexpectedly large response", retryable=False)
    try:
        return response.json()
    except ValueError:
        raise AdapterError(f"{label} sent a response that is not JSON", retryable=True) from None


def num(value: Any) -> float | None:
    """A finite float, or None for null / missing / non-numeric (vendors send "", "NaN", null)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out and out not in (float("inf"), float("-inf")) else None


def scalar_extras(source: dict[str, Any], known: set[str], *, prefix: str = "") -> dict[str, Any]:
    """Unmodelled vendor fields worth keeping: JSON scalars only, so a vendor can never bloat a record."""
    out: dict[str, Any] = {}
    for key, value in source.items():
        if key in known:
            continue
        if value is None or isinstance(value, (bool, int, float, str)):
            if isinstance(value, str) and len(value) > 120:
                continue
            out[f"{prefix}{key}"] = value
    return out
