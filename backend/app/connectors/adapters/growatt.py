"""
Growatt OpenAPI v1 (cloud, token based).

Sources (read 2026-12-26):

* Growatt "Power station monitoring OpenAPI Protocol standards" v0.0.x (the official v1 spec; mirror:
  https://soulraven.github.io/growatt-monitor/assets/Growatt-Server-Open-API-protocol-standards.pdf): token in an
  HTTP header named `token`; every answer is `{data, error_code, error_msg}` with `error_code` 0 = success;
  `GET /v1/plant/list` → `plants[].plant_id`; `GET /v1/plant/data?plant_id=` → `current_power` (kW),
  `total_energy` (kWh), `last_update_time`, `timezone`; `GET /v1/device/list?plant_id=` → `devices[]` with
  `device_sn`, `type`, `last_update_time`.
* Growatt's current OpenAPI v1 pages on ShowDoc (https://www.showdoc.com.cn/262556420217021/6129822090975531 for
  MIN/TLX last data, .../6129764475556048 for MIX/SPH), which are not readable without a browser session; the request
  shapes below are as implemented by the `growattServer` client library that links those pages
  (https://github.com/indykoning/PyPi_GrowattServer, `growattServer/open_api_v1/`):
  `POST /v1/device/tlx/tlx_last_data` form `tlx_sn`, `POST /v1/device/mix/mix_last_data` form `mix_sn`.
  Device types (library, `device_list` docstring): 1 inverter, 2 storage, 3 other, 4 MAX, 5 SPH (MIX), 6 SPA,
  7 MIN (TLX), 8 PCS, 9 HPS, 10 PBD. Error codes (library `GrowattV1ApiErrorCode`): 10011 no privilege,
  10012 "Access Frequency Limitation of 5 Minutes/Time (Universal)", -1 wrong domain (the token belongs to another
  regional server). Rate limiting can also come back as HTTP 200 `{"success": false, "msg": "507"}`, which the library
  says has preceded a ~24 h lockout, so it is never retried quickly.
* Field names and units of the last-data documents as read by the Home Assistant Growatt integration
  (https://github.com/home-assistant/core/tree/dev/homeassistant/components/growatt_server/sensor, `tlx.py` and
  `sph.py`), which polls the same endpoints every 5 minutes.

Credentials: `token` (secret), `server` (one of the official regional hosts; empty = openapi.growatt.com),
`plant_id` and `device_sn` (both optional: the only plant / the only supported inverter is used, otherwise the user is
asked to choose).

What is read, per device type (W → kW, kWh as is, None when the field is absent):

* 7 MIN / TLX: `ppv` solar, `pacToLocalLoad` load, `pacToUserTotal` grid import, `pacToGridTotal` grid export,
  `bdc1/2ChargePower` and `bdc1/2DischargePower` battery, `bmsSoc` %, counters `epvTotal`, `elocalLoadTotal`,
  `etoUserTotal`, `etoGridTotal`, `fac` Hz.
* 5 SPH / MIX: `ppv`, `pcharge1`, `pdischarge1`, `bmsSOC`, `pacToUserTotal`, `pacToGridTotal`, counters `epvTotal`,
  `elocalLoadTotal`, `etogridTotal`, `vac1` V, `fac` Hz. No load power and no lifetime import counter are documented
  for SPH, so they stay None (the normalizer derives load when it can).
* Any other type (classic inverter, storage, MAX, …): the plant overview `current_power` (kW) as solar and
  `total_energy` as the solar counter; the device's own numbers go to `vendor_extra`.

Growatt's `time` field is local plant time without a zone, so samples are stamped with the fetch time and the vendor
time is kept in `vendor_extra.time`. Every other field we do not model is kept in `vendor_extra` too.

Rate limit: 5 minutes per call (code 10012). The worker polls every 360 s (one minute of margin over the documented
window, because a breach can lock the account for a day). Plant and device lists are cached for 6 hours per process,
so a steady-state poll is one call.
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

import httpx

from app.connectors.adapters._http import DEFAULT_TIMEOUT, num, scalar_extras
from app.connectors.adapters._vendor_http import TtlCache, credential_key, request_json
from app.connectors.contracts import AdapterError, PartialReading

LABEL = "Growatt"
DEFAULT_SERVER = "openapi.growatt.com"
# Official regional OpenAPI hosts (growattServer docs/openapiv1.md and its server list). Nothing else is ever called.
SERVERS = frozenset({"openapi.growatt.com", "openapi-cn.growatt.com", "openapi-us.growatt.com", "openapi-au.growatt.com"})
POLL_INTERVAL_S = 360
DISCOVERY_TTL_S = 6 * 3600.0
# A second fetch inside this window (Test connection, then Save) reuses the first reading instead of calling again.
REUSE_WINDOW_S = 290.0

TYPE_SPH = 5
TYPE_MIN = 7
SUPPORTED_TYPES = {TYPE_MIN: "tlx", TYPE_SPH: "mix"}

_TOKEN = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
_PLANT_ID = re.compile(r"^\d{1,15}$")
_DEVICE_SN = re.compile(r"^[A-Za-z0-9]{4,40}$")

_TLX_KNOWN = {
    "ppv", "pacToLocalLoad", "pacToUserTotal", "pacToGridTotal", "bdc1ChargePower", "bdc2ChargePower",
    "bdc1DischargePower", "bdc2DischargePower", "bmsSoc", "epvTotal", "elocalLoadTotal", "etoUserTotal",
    "etoGridTotal", "fac",
}
_MIX_KNOWN = {
    "ppv", "pcharge1", "pdischarge1", "bmsSOC", "pacToUserTotal", "pacToGridTotal", "epvTotal", "elocalLoadTotal",
    "etogridTotal", "vac1", "fac",
}
_PLANT_KNOWN = {"current_power", "total_energy"}


def normalize_server(raw: Any) -> str:
    """The regional host, from `openapi.growatt.com`, `https://openapi.growatt.com/v1/` or empty (default)."""
    text = str(raw or "").strip().lower()
    if not text:
        return DEFAULT_SERVER
    if text.startswith("https://"):
        text = text[8:]
    text = text.rstrip("/")
    if text.endswith("/v1"):
        text = text[:-3]
    if text not in SERVERS:
        raise AdapterError(
            "Server must be one of: " + ", ".join(sorted(SERVERS)), retryable=False
        )
    return text


def _credentials(credentials: dict[str, Any]) -> tuple[str, str, str | None, str | None]:
    token = str(credentials.get("token") or "").strip()
    if not token:
        raise AdapterError("API token is required", retryable=False)
    if not _TOKEN.match(token):
        raise AdapterError("API token format is not valid", retryable=False)
    server = normalize_server(credentials.get("server"))
    plant_id = str(credentials.get("plant_id") or "").strip() or None
    if plant_id is not None and not _PLANT_ID.match(plant_id):
        raise AdapterError("Plant ID must be the number shown for your plant", retryable=False)
    device_sn = str(credentials.get("device_sn") or "").strip() or None
    if device_sn is not None and not _DEVICE_SN.match(device_sn):
        raise AdapterError("Device serial number format is not valid", retryable=False)
    return token, server, plant_id, device_sn


def check_body(body: Any) -> Any:
    """Return `data` of a Growatt answer, or raise the matching `AdapterError`."""
    if not isinstance(body, dict):
        raise AdapterError("Growatt sent an unexpected response", retryable=True)
    if body.get("success") is False and str(body.get("msg")) == "507":
        raise AdapterError("Growatt rate limit reached; will retry later", retryable=True)
    raw = body.get("error_code")
    try:
        code = int(raw)
    except (TypeError, ValueError):
        raise AdapterError("Growatt sent an unexpected response", retryable=True) from None
    if code == 0:
        return body.get("data")
    if code == 10012:
        raise AdapterError("Growatt rate limit reached (one call per 5 minutes); will retry later", retryable=True)
    if code in (10011, 10008):
        raise AdapterError("Growatt rejected the API token", retryable=False, auth=True)
    if code == -1:
        raise AdapterError(
            "This token belongs to a different Growatt server: choose the server your account is on", retryable=False
        )
    if code == 10001:
        raise AdapterError("Growatt reported a system error; will retry later", retryable=True)
    raise AdapterError(f"Growatt answered error code {str(code)[:8]}", retryable=False)


def _w_to_kw(value: Any) -> float | None:
    watts = num(value)
    return None if watts is None else max(0.0, watts) / 1000.0


def _kwh(value: Any) -> float | None:
    kwh = num(value)
    return None if kwh is None else max(0.0, kwh)


def _sum_kw(source: dict[str, Any], *names: str) -> float | None:
    """Sum of the named W fields in kW; None if none of them is present."""
    values = [v for v in (_w_to_kw(source.get(n)) for n in names) if v is not None]
    return sum(values) if values else None


def _soc(value: Any) -> float | None:
    soc = num(value)
    return None if soc is None else max(0.0, min(100.0, soc))


def _device_fields(data: Any, kind: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise AdapterError("Growatt sent no device data", retryable=True)
    nested = data.get(kind)
    # The library returns `data` flat; a nested `{tlx: {...}}` / `{mix: {...}}` is accepted too.
    return nested if isinstance(nested, dict) else data


def parse_tlx(data: Any, *, timestamp: datetime) -> PartialReading:
    """`tlx_last_data` (MIN / TLX) → `PartialReading`. Pure; the tests feed recorded-shape fixtures."""
    d = _device_fields(data, "tlx")
    return PartialReading(
        timestamp=timestamp,
        solar_power_kw=_w_to_kw(d.get("ppv")),
        home_load_power_kw=_w_to_kw(d.get("pacToLocalLoad")),
        grid_import_power_kw=_w_to_kw(d.get("pacToUserTotal")),
        grid_export_power_kw=_w_to_kw(d.get("pacToGridTotal")),
        battery_charge_power_kw=_sum_kw(d, "bdc1ChargePower", "bdc2ChargePower"),
        battery_discharge_power_kw=_sum_kw(d, "bdc1DischargePower", "bdc2DischargePower"),
        battery_soc_percent=_soc(d.get("bmsSoc")),
        solar_energy_total_kwh=_kwh(d.get("epvTotal")),
        home_consumption_total_kwh=_kwh(d.get("elocalLoadTotal")),
        total_import_kwh=_kwh(d.get("etoUserTotal")),
        total_export_kwh=_kwh(d.get("etoGridTotal")),
        grid_frequency_hz=num(d.get("fac")),
        vendor_extra={"growatt_device_type": TYPE_MIN, **scalar_extras(d, _TLX_KNOWN)},
    )


def parse_mix(data: Any, *, timestamp: datetime) -> PartialReading:
    """`mix_last_data` (SPH / MIX) → `PartialReading`. Pure."""
    d = _device_fields(data, "mix")
    return PartialReading(
        timestamp=timestamp,
        solar_power_kw=_w_to_kw(d.get("ppv")),
        grid_import_power_kw=_w_to_kw(d.get("pacToUserTotal")),
        grid_export_power_kw=_w_to_kw(d.get("pacToGridTotal")),
        battery_charge_power_kw=_w_to_kw(d.get("pcharge1")),
        battery_discharge_power_kw=_w_to_kw(d.get("pdischarge1")),
        battery_soc_percent=_soc(d.get("bmsSOC")),
        solar_energy_total_kwh=_kwh(d.get("epvTotal")),
        home_consumption_total_kwh=_kwh(d.get("elocalLoadTotal")),
        total_export_kwh=_kwh(d.get("etogridTotal")),
        grid_voltage_v=num(d.get("vac1")),
        grid_frequency_hz=num(d.get("fac")),
        vendor_extra={"growatt_device_type": TYPE_SPH, **scalar_extras(d, _MIX_KNOWN)},
    )


def parse_plant(data: Any, *, timestamp: datetime, device: dict[str, Any] | None = None) -> PartialReading:
    """Plant overview (`plant/data`) → solar only. Used for device types without a supported last-data endpoint."""
    if not isinstance(data, dict):
        raise AdapterError("Growatt sent no plant data", retryable=True)
    kw = num(data.get("current_power"))
    extra = scalar_extras(data, _PLANT_KNOWN, prefix="plant_")
    if device is not None:
        extra.update(scalar_extras(device, set(), prefix="device_"))
    return PartialReading(
        timestamp=timestamp,
        solar_power_kw=None if kw is None else max(0.0, kw),
        solar_energy_total_kwh=_kwh(data.get("total_energy")),
        vendor_extra=extra,
    )


def _pick_plant(data: Any) -> str:
    plants = data.get("plants") if isinstance(data, dict) else None
    if not isinstance(plants, list):
        raise AdapterError("Growatt sent an unexpected plant list", retryable=True)
    ids = [str(p.get("plant_id")) for p in plants if isinstance(p, dict) and p.get("plant_id") is not None]
    if not ids:
        raise AdapterError("This Growatt token has no plant", retryable=False)
    if len(ids) > 1:
        raise AdapterError("This Growatt account has several plants: enter the plant ID", retryable=False)
    return ids[0]


def _pick_device(data: Any, device_sn: str | None) -> dict[str, Any] | None:
    """The device to read, or None to fall back to the plant overview."""
    devices = data.get("devices") if isinstance(data, dict) else None
    if not isinstance(devices, list):
        raise AdapterError("Growatt sent an unexpected device list", retryable=True)
    devices = [d for d in devices if isinstance(d, dict) and d.get("device_sn")]
    if device_sn is not None:
        for device in devices:
            if str(device.get("device_sn")).upper() == device_sn.upper():
                return device
        raise AdapterError("This device serial number is not in the plant", retryable=False)
    supported = [d for d in devices if num(d.get("type")) in SUPPORTED_TYPES]
    if len(supported) > 1:
        raise AdapterError(
            "This plant has several Growatt inverters: enter the serial number of the one to read", retryable=False
        )
    if supported:
        return supported[0]
    return devices[0] if len(devices) == 1 else None


class GrowattAdapter:
    provider = "growatt"
    min_poll_interval_s = POLL_INTERVAL_S

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: httpx.Timeout = DEFAULT_TIMEOUT,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._transport = transport
        self._timeout = timeout
        self._clock = clock
        self._monotonic = monotonic
        self._plants: TtlCache[str] = TtlCache(DISCOVERY_TTL_S, monotonic)
        # Wrapped in a 1-tuple: "no supported device, use the plant overview" (None) is a valid cached answer.
        self._devices: TtlCache[tuple[dict[str, Any] | None]] = TtlCache(DISCOVERY_TTL_S, monotonic)
        self._recent: TtlCache[list[PartialReading]] = TtlCache(REUSE_WINDOW_S, monotonic)

    async def _call(
        self, method: str, server: str, path: str, token: str, *, params: dict[str, str] | None = None,
        data: dict[str, str] | None = None,
    ) -> Any:
        body, _ = await request_json(
            method, f"https://{server}/v1/{path}", label=LABEL, headers={"token": token}, params=params, data=data,
            transport=self._transport, timeout=self._timeout,
        )
        return check_body(body)

    async def fetch_latest(self, credentials: dict[str, Any]) -> list[PartialReading]:
        token, server, plant_id, device_sn = _credentials(credentials)
        account = credential_key(server, token)
        recent_key = credential_key(account, plant_id or "", device_sn or "")
        cached = self._recent.get(recent_key)
        if cached is not None:
            return [reading.model_copy(deep=True) for reading in cached]

        if plant_id is None:
            plant_id = self._plants.get(account)
            if plant_id is None:
                plant_id = _pick_plant(await self._call("GET", server, "plant/list", token))
                self._plants.put(account, plant_id)

        device_key = credential_key(account, plant_id, device_sn or "")
        hit = self._devices.get(device_key)
        if hit is None:
            hit = (_pick_device(
                await self._call("GET", server, "device/list", token, params={"plant_id": plant_id}), device_sn
            ),)
            self._devices.put(device_key, hit)
        device = hit[0]

        now = self._clock().replace(microsecond=0)
        kind = SUPPORTED_TYPES.get(int(num(device.get("type")) or 0)) if device else None
        if kind == "tlx":
            data = await self._call("POST", server, "device/tlx/tlx_last_data", token, data={"tlx_sn": device["device_sn"]})
            reading = parse_tlx(data, timestamp=now)
        elif kind == "mix":
            data = await self._call("POST", server, "device/mix/mix_last_data", token, data={"mix_sn": device["device_sn"]})
            reading = parse_mix(data, timestamp=now)
        else:
            data = await self._call("GET", server, "plant/data", token, params={"plant_id": plant_id})
            reading = parse_plant(data, timestamp=now, device=device)
        self._recent.put(recent_key, [reading])
        return [reading.model_copy(deep=True)]
