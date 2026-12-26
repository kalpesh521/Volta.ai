"""
The home's IANA timezone, from the free-text location onboarding stores.

Connectors need the zone for "today" sums that reset at local midnight. Onboarding keeps only a place name ("Pune,
India"), so saving a connection asks Open-Meteo's geocoding search for it (no key; same API the simulator's
`simulator/clients/geocoding.py` uses) and stores the zone on the connection row.

Never blocks a save: an empty location, no match, a timeout, an HTTP error or a zone this machine does not know all
return None, and the caller falls back to `CONNECTOR_DEFAULT_TIMEZONE`.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

logger = logging.getLogger("volta.connectors.timezones")

_MAX_QUERY_CHARS = 100


def valid_timezone(name: str | None) -> str | None:
    """`name` if it is a zone zoneinfo can load, otherwise None."""
    text = (name or "").strip()
    if not text or len(text) > 64:
        return None
    try:
        ZoneInfo(text)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return None
    return text


def zone_or_default(name: str | None, default: str) -> str:
    return valid_timezone(name) or valid_timezone(default) or "UTC"


def _queries(location: str) -> list[str]:
    """The whole text first, then the part before the first comma: the search matches place names, so "Pune, India"
    can miss where "Pune" hits."""
    text = " ".join(location.split())[:_MAX_QUERY_CHARS]
    out = [text] if len(text) >= 2 else []
    head = text.split(",", 1)[0].strip()
    if len(head) >= 2 and head != text:
        out.append(head)
    return out


async def _search(client: httpx.AsyncClient, base_url: str, query: str) -> str | None:
    response = await client.get(base_url, params={"name": query, "count": 1, "language": "en", "format": "json"})
    response.raise_for_status()
    payload: Any = response.json()
    rows = payload.get("results") if isinstance(payload, dict) else None
    for row in rows or []:
        if isinstance(row, dict):
            zone = valid_timezone(str(row.get("timezone") or ""))
            if zone:
                return zone
    return None


async def resolve_timezone(
    location: str | None,
    *,
    base_url: str,
    timeout_s: float,
    transport: httpx.AsyncBaseTransport | None = None,
) -> str | None:
    """The IANA zone for a place name, or None. Bounded by `timeout_s` in total, whatever happens."""
    queries = _queries(location or "")
    if not queries or not base_url.strip():
        return None
    timeout = max(0.1, float(timeout_s))

    async def lookup() -> str | None:
        async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
            for query in queries:
                zone = await _search(client, base_url, query)
                if zone:
                    return zone
        return None

    try:
        return await asyncio.wait_for(lookup(), timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - a geocoding hiccup must never fail a connection save
        logger.warning("timezone lookup failed (%s); using the default zone", type(exc).__name__)
        return None
