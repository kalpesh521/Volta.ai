"""
SolarEdge Monitoring API (cloud).

Credentials: `site_id` (digits, from the monitoring portal URL) and `api_key` (Admin → Site Access → API Access).

* `GET /site/{siteId}/currentPowerFlow?api_key=…` → `siteCurrentPowerFlow`: `PV`, `LOAD`, `GRID`, `STORAGE` each with
  `currentPower` in `unit` (kW, sometimes W), `STORAGE.chargeLevel` (%), and `connections` [{from, to}] that say which
  way the power goes (`LOAD→Grid` = export, `GRID→Load` = import, `STORAGE→Load` = discharge, `PV→Storage` = charge).
  Magnitudes come without sign; a grid or battery power whose direction no connection states is left unknown, and the
  normalizer derives it from the balance when it can.
* `GET /site/{siteId}/overview` → `lifeTimeData.energy` (Wh). Rate limit is 300 requests / day / site, so the worker
  polls every 600 s (144 power-flow calls a day) and calls the overview at most every `OVERVIEW_EVERY_S` per site.
  Its value is kept under `vendor_extra.lifetime_energy_wh`, not as a lifetime counter: a counter that is only present on
  some samples would make the normalizer credit 30 minutes of energy to one 10-minute interval.

The power-flow document carries no timestamp: the sample is stamped with the fetch time.
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

import httpx

from app.connectors.adapters._http import DEFAULT_TIMEOUT, get_json, num, scalar_extras
from app.connectors.contracts import AdapterError, PartialReading

BASE_URL = "https://monitoringapi.solaredge.com"
LABEL = "SolarEdge"
OVERVIEW_EVERY_S = 1800.0

_SITE_ID = re.compile(r"^\d{1,12}$")
_API_KEY = re.compile(r"^[A-Za-z0-9]{8,128}$")
_KNOWN_FLOW_KEYS = {"unit", "connections", "PV", "LOAD", "GRID", "STORAGE"}
_KNOWN_ELEMENT_KEYS = {"currentPower", "chargeLevel"}
_UNIT_TO_KW = {"w": 0.001, "kw": 1.0, "mw": 1000.0}


def _credentials(credentials: dict[str, Any]) -> tuple[str, str]:
    site_id = str(credentials.get("site_id") or "").strip()
    api_key = str(credentials.get("api_key") or "").strip()
    if not site_id or not api_key:
        raise AdapterError("Site ID and API key are required", retryable=False)
    if not _SITE_ID.match(site_id):
        raise AdapterError("Site ID must be the number from your SolarEdge monitoring URL", retryable=False)
    if not _API_KEY.match(api_key):
        raise AdapterError("API key format is not valid", retryable=False)
    return site_id, api_key


def parse_power_flow(body: Any, *, timestamp: datetime) -> PartialReading:
    """One `currentPowerFlow` document → `PartialReading`. Pure; the tests feed recorded fixtures."""
    flow = body.get("siteCurrentPowerFlow") if isinstance(body, dict) else None
    if not isinstance(flow, dict):
        raise AdapterError("SolarEdge sent an unexpected power-flow response", retryable=True)

    unit = str(flow.get("unit") or "kW").strip().lower()
    if unit not in _UNIT_TO_KW:
        raise AdapterError(f"SolarEdge reported an unknown power unit '{unit[:8]}'", retryable=False)
    factor = _UNIT_TO_KW[unit]

    def element(name: str) -> dict[str, Any] | None:
        value = flow.get(name)
        return value if isinstance(value, dict) else None

    def power(name: str) -> float | None:
        el = element(name)
        value = num(el.get("currentPower")) if el else None
        return None if value is None else abs(value) * factor

    links: set[tuple[str, str]] = set()
    for link in flow.get("connections") or []:
        if isinstance(link, dict):
            links.add((str(link.get("from", "")).upper(), str(link.get("to", "")).upper()))

    pv = power("PV")
    load = power("LOAD")

    grid = power("GRID")
    grid_in: float | None
    grid_out: float | None
    if grid is None:
        grid_in = grid_out = None
    elif grid == 0:
        grid_in = grid_out = 0.0
    elif ("LOAD", "GRID") in links or ("PV", "GRID") in links or ("STORAGE", "GRID") in links:
        grid_in, grid_out = 0.0, grid
    elif ("GRID", "LOAD") in links or ("GRID", "STORAGE") in links:
        grid_in, grid_out = grid, 0.0
    else:
        grid_in = grid_out = None  # a magnitude with no stated direction: do not guess

    storage = element("STORAGE")
    charge: float | None = None
    discharge: float | None = None
    soc: float | None = None
    extra: dict[str, Any] = scalar_extras(flow, _KNOWN_FLOW_KEYS)
    if storage is not None:
        battery = power("STORAGE")
        soc = num(storage.get("chargeLevel"))
        status = str(storage.get("status") or "").lower()
        if battery is None:
            pass
        elif battery == 0:
            charge = discharge = 0.0
        elif any(src == "STORAGE" for src, _ in links) or status == "discharging":
            charge, discharge = 0.0, battery
        elif any(dst == "STORAGE" for _, dst in links) or status == "charging":
            charge, discharge = battery, 0.0
        extra.update(scalar_extras(storage, _KNOWN_ELEMENT_KEYS, prefix="storage_"))
    for name in ("PV", "LOAD", "GRID"):
        el = element(name)
        if el is not None:
            extra.update(scalar_extras(el, _KNOWN_ELEMENT_KEYS, prefix=f"{name.lower()}_"))

    return PartialReading(
        timestamp=timestamp,
        solar_power_kw=pv,
        home_load_power_kw=load,
        grid_import_power_kw=grid_in,
        grid_export_power_kw=grid_out,
        battery_charge_power_kw=charge,
        battery_discharge_power_kw=discharge,
        battery_soc_percent=None if soc is None else max(0.0, min(100.0, soc)),
        vendor_extra=extra,
    )


def parse_overview(body: Any) -> float | None:
    overview = body.get("overview") if isinstance(body, dict) else None
    if not isinstance(overview, dict):
        return None
    lifetime = overview.get("lifeTimeData")
    return num(lifetime.get("energy")) if isinstance(lifetime, dict) else None


class SolarEdgeAdapter:
    provider = "solaredge"
    min_poll_interval_s = 600

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: httpx.Timeout = DEFAULT_TIMEOUT,
        base_url: str = BASE_URL,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._transport = transport
        self._timeout = timeout
        self._base = base_url.rstrip("/")
        self._clock = clock
        self._monotonic = monotonic
        self._overview_at: dict[str, float] = {}  # site id → when this process last called the overview

    async def fetch_latest(self, credentials: dict[str, Any]) -> list[PartialReading]:
        site_id, api_key = _credentials(credentials)
        params = {"api_key": api_key}
        body = await get_json(
            f"{self._base}/site/{site_id}/currentPowerFlow", params=params, label=LABEL,
            transport=self._transport, timeout=self._timeout,
        )
        reading = parse_power_flow(body, timestamp=self._clock().replace(microsecond=0))

        now = self._monotonic()
        last = self._overview_at.get(site_id)
        if last is None or now - last >= OVERVIEW_EVERY_S:
            self._overview_at[site_id] = now
            try:
                overview = await get_json(
                    f"{self._base}/site/{site_id}/overview", params=params, label=LABEL,
                    transport=self._transport, timeout=self._timeout,
                )
            except AdapterError as exc:
                if exc.auth:
                    raise
                overview = None  # the power flow is what matters; the lifetime figure can wait
            lifetime_wh = parse_overview(overview) if overview is not None else None
            if lifetime_wh is not None:
                reading.vendor_extra["lifetime_energy_wh"] = lifetime_wh
        return [reading]
