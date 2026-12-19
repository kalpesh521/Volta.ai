"""
Fronius Solar API v1 (local, on the inverter / Datamanager).

Credentials: `host` — the inverter's address as the BACKEND sees it (IP or name, optional `:port`). The Solar API is
only on the home's LAN, so the backend must be able to reach it: in practice through the customer's relay / VPN / port
forward. Without that, use the webhook option and let a device on the LAN push readings.

`GET http://{host}/solar_api/v1/GetPowerFlowRealtimeData.fcgi` → `Body.Data.Site`:

* `P_PV` W (null when the inverter is asleep at night → 0, flagged `vendor_extra.pv_reported_null`)
* `P_Load` W, negative = consumption
* `P_Grid` W, + import / − export
* `P_Akku` W, + discharge / − charge (null without a battery)
* `E_Total` Wh, lifetime PV energy
* `Body.Data.Inverters.*.SOC` %; `Head.Timestamp` ISO time of the sample.

Safety: the host is user input and the backend fetches it, so loopback, link-local (cloud metadata), multicast and
unspecified addresses are refused, after DNS resolution too. Only the one fixed path is requested, redirects are not
followed, and nothing from the response but parsed numbers is ever stored or shown. Private LAN ranges are allowed:
that is where inverters live.
"""
from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

import httpx

from app.connectors.adapters._http import DEFAULT_TIMEOUT, get_json, num, scalar_extras
from app.connectors.contracts import AdapterError, PartialReading, split_signed

LABEL = "Fronius"
PATH = "/solar_api/v1/GetPowerFlowRealtimeData.fcgi"

_HOST = re.compile(r"^(?:\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?)(?::\d{1,5})?$")
_KNOWN_SITE_KEYS = {"P_PV", "P_Load", "P_Grid", "P_Akku", "E_Total"}


def _blocked(address: str, *, allow_private: bool) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return True
    if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
        return True
    # A private address is the backend's own network (Redis, Postgres, other services) unless the backend runs
    # on the customer's LAN. Hosted deployments reach the inverter through a public relay or port forward instead.
    return ip.is_private and not allow_private


def normalize_host(credentials: dict[str, Any]) -> tuple[str, str]:
    """(host for the URL, bare hostname or IP). Accepts an optional http:// prefix; refuses paths and other schemes."""
    raw = str(credentials.get("host") or "").strip()
    if raw.lower().startswith("http://"):
        raw = raw[7:]
    raw = raw.rstrip("/")
    if not raw:
        raise AdapterError("Inverter host is required", retryable=False)
    if not _HOST.match(raw):
        raise AdapterError("Inverter host must be an IP address or host name, optionally with :port", retryable=False)
    if raw.startswith("["):
        bare = raw[1:raw.index("]")]
    else:
        bare = raw.rsplit(":", 1)[0] if raw.count(":") == 1 else raw
    return raw, bare


async def _check_reachable_target(bare: str, *, allow_private: bool) -> None:
    try:
        ipaddress.ip_address(bare)
        addresses = [bare]
    except ValueError:
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(bare, None, type=socket.SOCK_STREAM)
        except (OSError, UnicodeError):
            raise AdapterError("Could not resolve the inverter host name", retryable=True) from None
        addresses = [info[4][0] for info in infos]
    if not addresses or any(_blocked(a, allow_private=allow_private) for a in addresses):
        raise AdapterError("This inverter address is not allowed", retryable=False)


def parse_power_flow(body: Any, *, now: datetime) -> PartialReading:
    """One `GetPowerFlowRealtimeData` document → `PartialReading`. Pure; the tests feed recorded fixtures."""
    if not isinstance(body, dict):
        raise AdapterError("Fronius sent an unexpected response", retryable=True)
    head = body.get("Head") if isinstance(body.get("Head"), dict) else {}
    status = head.get("Status") if isinstance(head.get("Status"), dict) else {}
    code = status.get("Code", 0)
    if code not in (0, None):
        raise AdapterError(f"Fronius reported status code {str(code)[:6]}", retryable=True)
    data = (body.get("Body") or {}).get("Data") if isinstance(body.get("Body"), dict) else None
    site = data.get("Site") if isinstance(data, dict) else None
    if not isinstance(site, dict):
        raise AdapterError("Fronius sent no Site data", retryable=True)

    extra = scalar_extras(site, _KNOWN_SITE_KEYS)
    pv_w = num(site.get("P_PV"))
    if pv_w is None and "P_PV" in site:
        pv_w = 0.0  # Fronius sends null while the inverter sleeps (night)
        extra["pv_reported_null"] = True
    load_w = num(site.get("P_Load"))
    grid_in, grid_out = split_signed(None if (g := num(site.get("P_Grid"))) is None else g / 1000.0, positive_means="in")
    charge, discharge = split_signed(
        None if (a := num(site.get("P_Akku"))) is None else a / 1000.0, positive_means="out"
    )
    e_total = num(site.get("E_Total"))

    soc: float | None = None
    inverters = data.get("Inverters") if isinstance(data, dict) else None
    if isinstance(inverters, dict):
        for key in sorted(inverters):
            inverter = inverters[key]
            if isinstance(inverter, dict) and num(inverter.get("SOC")) is not None:
                soc = max(0.0, min(100.0, num(inverter.get("SOC"))))  # type: ignore[arg-type]
                break

    timestamp = now
    raw_ts = head.get("Timestamp")
    if isinstance(raw_ts, str):
        try:
            parsed = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
            timestamp = parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            pass

    return PartialReading(
        timestamp=timestamp,
        solar_power_kw=None if pv_w is None else max(0.0, pv_w) / 1000.0,
        home_load_power_kw=None if load_w is None else max(0.0, -load_w) / 1000.0,
        grid_import_power_kw=grid_in,
        grid_export_power_kw=grid_out,
        battery_charge_power_kw=charge,
        battery_discharge_power_kw=discharge,
        battery_soc_percent=soc,
        solar_energy_total_kwh=None if e_total is None else e_total / 1000.0,
        vendor_extra=extra,
    )


class FroniusAdapter:
    provider = "fronius"
    min_poll_interval_s = 60

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: httpx.Timeout = DEFAULT_TIMEOUT,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        check_address: bool = True,
    ) -> None:
        self._transport = transport
        self._timeout = timeout
        self._clock = clock
        self._check_address = check_address

    async def fetch_latest(self, credentials: dict[str, Any]) -> list[PartialReading]:
        host, bare = normalize_host(credentials)
        if self._check_address:
            from app.core.config import settings

            await _check_reachable_target(bare, allow_private=settings.CONNECTOR_ALLOW_PRIVATE_HOSTS)
        body = await get_json(f"http://{host}{PATH}", label=LABEL, transport=self._transport, timeout=self._timeout)
        return [parse_power_flow(body, now=self._clock().replace(microsecond=0))]
