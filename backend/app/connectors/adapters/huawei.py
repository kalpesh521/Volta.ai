"""
Huawei FusionSolar SmartPVMS Northbound API (cloud, "API account" created by the installer or owner in FusionSolar
under System → Company Management → Northbound Management).

Sources (read 2026-12-26):

* Huawei SmartPVMS Northbound API Reference (https://support.huawei.com/enterprise/en/doc/EDOC1100358266 and later
  versions EDOC1100465337 / EDOC1100492747 / EDOC1100544235; the pages need a browser session, so field tables were
  confirmed through the references below and through search-engine extracts of these pages).
* SmartPVMS V300R006C00 Interface Reference (https://pdfcoffee.com/smartpvms-v300r006c00-interface-reference-4-pdf-free.html):
  `POST https://{host}/thirdData/login` with `{"userName", "systemCode"}`; failCode table: 305 not logged in (log in
  again), 401 no permission for the interface, 407 access frequency too high, 20001 third-party system does not exist,
  20002 disabled, 20003 expired, 20004 server fault, 20007/20008 no such plant / device resources, 20009 interface not
  permitted; devTypeId list; "limited by one-minute access frequency when accessing the same northbound interface".
* iMaster NetEco V600R022C00 Northbound Interface Reference (search extract): calls per user every 5 minutes for
  real-time device data = Σ Roundup(devices of a type / 100), i.e. one call per device type per 5 minutes; plant and
  device lists Roundup(plants / 100) + 24 calls per day.
* The community Home Assistant integration (https://github.com/tijsverkoyen/homeassistant-fusionsolar,
  `fusion_solar/openapi/openapi_api.py`, `sensor.py`): token in the `xsrf-token` response header of the login, sent
  back as the `xsrf-token` request header; failCode 305 → log in again once; `/thirdData/stations` `{"pageNo": 1}` →
  `data.list[].plantCode`; `/thirdData/getDevList` `{"stationCodes"}` → `data[].id / devTypeId`;
  `/thirdData/getDevRealKpi` `{"devIds", "devTypeId"}` → `data[].devId / dataItemMap`.

Device types read: 1 string inverter and 38 residential inverter (`active_power` kW, `mppt_power` kW DC input,
`total_cap` kWh lifetime yield), 39 residential battery (`battery_soc` %, `ch_discharge_power` W), 47 power sensor
(`active_power` W). Other types (17 grid meter, whose `active_power` unit changed from kW to W between versions, EMMA,
ESS …) are not read.

Solar is the inverters' `mppt_power` when a battery is present (DC-coupled: the AC output already includes battery
flows) and their `active_power` otherwise.

NOT VERIFIED and therefore not mapped by default: the sign convention of the power sensor's `active_power` (import vs
export) and of the battery's `ch_discharge_power` (charge vs discharge). The Northbound reference pages we could read
do not state them. Until a real system confirms them, `METER_POSITIVE_MEANS` / `BATTERY_POSITIVE_MEANS` stay None:
grid and battery power are reported as unknown (None) and the raw signed values are kept in `vendor_extra`
(`meter_active_power_w`, `battery_ch_discharge_power_w`). Setting a constant after a real-system check enables the split.

Credentials: `region` (the FusionSolar host the account logs in at, e.g. `eu5.fusionsolar.huawei.com`, or just
`eu5`; only `*.fusionsolar.huawei.com` over HTTPS is accepted, so a user cannot point the backend at another host),
`username`, `system_code` (secret), `station_code` (optional: the only plant of the account is used otherwise).

Session: one token per account, cached per process. The Northbound API allows one session per account, so logging in
again elsewhere invalidates ours; failCode 305 triggers exactly one re-login and retry.

Rate limits: one real-time call per device type per 5 minutes, so the worker polls every 360 s (a minute of margin)
and makes one `getDevRealKpi` call per device type present (at most 3). The plant and device lists, limited to about
25 calls a day, are cached for 12 hours per process.
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any, Literal

import httpx

from app.connectors.adapters._http import DEFAULT_TIMEOUT, num, scalar_extras
from app.connectors.adapters._vendor_http import TtlCache, credential_key, request_json
from app.connectors.contracts import AdapterError, PartialReading, split_signed

LABEL = "Huawei FusionSolar"
HOST_SUFFIX = ".fusionsolar.huawei.com"
POLL_INTERVAL_S = 360
DISCOVERY_TTL_S = 12 * 3600.0
REUSE_WINDOW_S = 290.0

TYPE_STRING_INVERTER = 1
TYPE_RESIDENTIAL_INVERTER = 38
TYPE_BATTERY = 39
TYPE_POWER_SENSOR = 47
INVERTER_TYPES = (TYPE_STRING_INVERTER, TYPE_RESIDENTIAL_INVERTER)
READ_TYPES = (*INVERTER_TYPES, TYPE_BATTERY, TYPE_POWER_SENSOR)

# Unverified sign conventions (see the module docstring). None = do not split, report unknown.
METER_POSITIVE_MEANS: Literal["import", "export"] | None = None
BATTERY_POSITIVE_MEANS: Literal["charge", "discharge"] | None = None

_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_USERNAME = re.compile(r"^[^\s\x00-\x1f]{1,64}$")
_STATION_CODE = re.compile(r"^[A-Za-z0-9=_.:-]{1,64}$")
_SESSION_LOST = {305, 306}

_BATTERY_KNOWN = {"battery_soc", "ch_discharge_power"}
_METER_KNOWN = {"active_power"}


def normalize_region(raw: Any) -> str:
    """`eu5`, `eu5.fusionsolar.huawei.com` or `https://eu5.fusionsolar.huawei.com/` → the host. Anything else refused."""
    text = str(raw or "").strip().lower()
    if not text:
        raise AdapterError("FusionSolar region is required", retryable=False)
    if text.startswith("https://"):
        text = text[8:]
    text = text.rstrip("/")
    # A bare label ("eu5") is shorthand for its Huawei host; anything with a dot must already be a Huawei host.
    host = text if "." in text else f"{text}{HOST_SUFFIX}"
    labels = host[: -len(HOST_SUFFIX)].split(".") if host.endswith(HOST_SUFFIX) else []
    if len(host) > 253 or not labels or not all(_LABEL_RE.match(label) for label in labels):
        raise AdapterError(
            "Region must be your FusionSolar address, e.g. eu5.fusionsolar.huawei.com (only Huawei hosts are allowed)",
            retryable=False,
        )
    return host


def _credentials(credentials: dict[str, Any]) -> tuple[str, str, str, str | None]:
    host = normalize_region(credentials.get("region"))
    username = str(credentials.get("username") or "").strip()
    system_code = str(credentials.get("system_code") or "").strip()
    if not username or not system_code:
        raise AdapterError("API user name and system code are required", retryable=False)
    if not _USERNAME.match(username) or len(system_code) > 128:
        raise AdapterError("API user name or system code format is not valid", retryable=False)
    station = str(credentials.get("station_code") or "").strip() or None
    if station is not None and not _STATION_CODE.match(station):
        raise AdapterError("Plant code format is not valid", retryable=False)
    return host, username, system_code, station


def _fail_code(body: Any) -> int:
    if not isinstance(body, dict):
        raise AdapterError("Huawei FusionSolar sent an unexpected response", retryable=True)
    try:
        return int(body.get("failCode") or 0)
    except (TypeError, ValueError):
        raise AdapterError("Huawei FusionSolar sent an unexpected response", retryable=True) from None


def raise_for_fail_code(code: int) -> None:
    """Map a non-zero failCode (other than a lost session, which the caller handles) to an `AdapterError`."""
    if code == 0:
        return
    if code == 407:
        raise AdapterError("Huawei FusionSolar rate limit reached; will retry later", retryable=True)
    if code == 413:
        raise AdapterError("Huawei FusionSolar has temporarily locked this server's address", retryable=True)
    if code in (20001, 20002, 20003):
        raise AdapterError("Huawei FusionSolar rejected the API account (unknown, disabled or expired)", retryable=False, auth=True)
    if code in (401, 20009):
        raise AdapterError(
            "This FusionSolar API account may not read real-time data: ask your installer to grant it", retryable=False
        )
    if code == 20004:
        raise AdapterError("Huawei FusionSolar reported a server fault; will retry later", retryable=True)
    if code in (20007, 20008, 20010, 20011):
        raise AdapterError("Huawei FusionSolar does not know this plant or its devices", retryable=False)
    if code in _SESSION_LOST:
        raise AdapterError("Huawei FusionSolar ended the session again right after login; will retry later", retryable=True)
    raise AdapterError(f"Huawei FusionSolar answered failCode {str(code)[:8]}", retryable=False)


def _kpi_maps(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        raise AdapterError("Huawei FusionSolar sent unexpected device data", retryable=True)
    return [item["dataItemMap"] for item in data if isinstance(item, dict) and isinstance(item.get("dataItemMap"), dict)]


def _sum(values: list[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return sum(present) if present else None


def parse_kpis(
    kpis: dict[int, list[dict[str, Any]]],
    *,
    timestamp: datetime,
    meter_positive_means: Literal["import", "export"] | None = None,
    battery_positive_means: Literal["charge", "discharge"] | None = None,
) -> PartialReading:
    """`dataItemMap`s by devTypeId → `PartialReading`. Pure; the tests feed recorded-shape fixtures."""
    inverters = [m for t in INVERTER_TYPES for m in kpis.get(t, [])]
    batteries = kpis.get(TYPE_BATTERY, [])
    meters = kpis.get(TYPE_POWER_SENSOR, [])
    extra: dict[str, Any] = {}

    has_battery = bool(batteries)
    solar_key = "mppt_power" if has_battery else "active_power"
    solar = _sum([num(m.get(solar_key)) for m in inverters])
    if solar is not None:
        solar = max(0.0, solar)
    total = _sum([num(m.get("total_cap")) for m in inverters])
    for i, m in enumerate(inverters):
        # The power not used as solar (AC output with a battery, DC input without) is still worth keeping.
        extra.update(scalar_extras(m, {solar_key, "total_cap"}, prefix=f"inverter{i + 1}_" if len(inverters) > 1 else "inverter_"))

    grid_in: float | None = None
    grid_out: float | None = None
    if len(meters) == 1:
        meter_w = num(meters[0].get("active_power"))
        if meter_w is not None:
            extra["meter_active_power_w"] = meter_w
            if meter_positive_means is not None:
                grid_in, grid_out = split_signed(
                    meter_w / 1000.0, positive_means="in" if meter_positive_means == "import" else "out"
                )
        extra.update(scalar_extras(meters[0], _METER_KNOWN, prefix="meter_"))
    elif meters:
        extra["meter_count"] = len(meters)  # several meters: which one is the grid point is not known

    charge: float | None = None
    discharge: float | None = None
    soc: float | None = None
    if batteries:
        battery_w = _sum([num(m.get("ch_discharge_power")) for m in batteries])
        if battery_w is not None:
            extra["battery_ch_discharge_power_w"] = battery_w
            if battery_positive_means is not None:
                charge, discharge = split_signed(
                    battery_w / 1000.0, positive_means="in" if battery_positive_means == "charge" else "out"
                )
        if len(batteries) == 1:
            raw_soc = num(batteries[0].get("battery_soc"))
            soc = None if raw_soc is None else max(0.0, min(100.0, raw_soc))
            extra.update(scalar_extras(batteries[0], _BATTERY_KNOWN, prefix="battery_"))
        else:
            extra["battery_count"] = len(batteries)

    return PartialReading(
        timestamp=timestamp,
        solar_power_kw=solar,
        grid_import_power_kw=grid_in,
        grid_export_power_kw=grid_out,
        battery_charge_power_kw=charge,
        battery_discharge_power_kw=discharge,
        battery_soc_percent=soc,
        solar_energy_total_kwh=None if total is None else max(0.0, total),
        vendor_extra=extra,
    )


def _pick_station(data: Any) -> str:
    rows = data.get("list") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise AdapterError("Huawei FusionSolar sent an unexpected plant list", retryable=True)
    codes = [str(r["plantCode"]) for r in rows if isinstance(r, dict) and r.get("plantCode")]
    if not codes:
        raise AdapterError("This FusionSolar API account has no plant", retryable=False)
    if len(codes) > 1:
        raise AdapterError("This FusionSolar API account has several plants: enter the plant code", retryable=False)
    return codes[0]


def _group_devices(data: Any) -> dict[int, list[str]]:
    if not isinstance(data, list):
        raise AdapterError("Huawei FusionSolar sent an unexpected device list", retryable=True)
    groups: dict[int, list[str]] = {}
    for device in data:
        if not isinstance(device, dict) or device.get("id") is None:
            continue
        type_id = num(device.get("devTypeId"))
        if type_id is not None and int(type_id) in READ_TYPES:
            groups.setdefault(int(type_id), []).append(str(device["id"]))
    if not any(t in groups for t in INVERTER_TYPES):
        raise AdapterError("No supported Huawei inverter was found in this plant", retryable=False)
    return {t: ids[:100] for t, ids in groups.items()}  # the API takes at most 100 devices per call


class HuaweiAdapter:
    provider = "huawei"
    min_poll_interval_s = POLL_INTERVAL_S

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: httpx.Timeout = DEFAULT_TIMEOUT,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        monotonic: Callable[[], float] = time.monotonic,
        meter_positive_means: Literal["import", "export"] | None = METER_POSITIVE_MEANS,
        battery_positive_means: Literal["charge", "discharge"] | None = BATTERY_POSITIVE_MEANS,
    ) -> None:
        self._transport = transport
        self._timeout = timeout
        self._clock = clock
        self._meter_sign = meter_positive_means
        self._battery_sign = battery_positive_means
        self._tokens: dict[str, str] = {}  # account key → session token (never logged)
        self._stations: TtlCache[str] = TtlCache(DISCOVERY_TTL_S, monotonic)
        self._devices: TtlCache[dict[int, list[str]]] = TtlCache(DISCOVERY_TTL_S, monotonic)
        self._recent: TtlCache[list[PartialReading]] = TtlCache(REUSE_WINDOW_S, monotonic)

    async def _login(self, host: str, username: str, system_code: str, account: str) -> str:
        self._tokens.pop(account, None)
        body, response = await request_json(
            "POST", f"https://{host}/thirdData/login", label=LABEL,
            json_body={"userName": username, "systemCode": system_code},
            transport=self._transport, timeout=self._timeout,
        )
        token = response.headers.get("xsrf-token") or response.cookies.get("XSRF-TOKEN")
        code = _fail_code(body)
        if token and code == 0:
            self._tokens[account] = token
            return token
        if code in (407, 413, 20004):
            raise_for_fail_code(code)
        raise AdapterError("Huawei FusionSolar rejected the API user name or system code", retryable=False, auth=True)

    async def _call(self, host: str, username: str, system_code: str, path: str, payload: dict[str, Any]) -> Any:
        account = credential_key(host, username, system_code)
        token = self._tokens.get(account) or await self._login(host, username, system_code, account)
        for attempt in (1, 2):
            body, _ = await request_json(
                "POST", f"https://{host}/thirdData/{path}", label=LABEL, headers={"XSRF-TOKEN": token},
                json_body=payload, transport=self._transport, timeout=self._timeout,
            )
            code = _fail_code(body)
            if code in _SESSION_LOST and attempt == 1:
                token = await self._login(host, username, system_code, account)  # expired: log in once, retry once
                continue
            if code in _SESSION_LOST:
                self._tokens.pop(account, None)
            raise_for_fail_code(code)
            return body.get("data")
        raise AssertionError("unreachable")  # pragma: no cover

    async def fetch_latest(self, credentials: dict[str, Any]) -> list[PartialReading]:
        host, username, system_code, station = _credentials(credentials)
        account = credential_key(host, username, system_code)
        recent_key = credential_key(account, station or "")
        cached = self._recent.get(recent_key)
        if cached is not None:
            return [reading.model_copy(deep=True) for reading in cached]

        if station is None:
            station = self._stations.get(account)
            if station is None:
                station = _pick_station(await self._call(host, username, system_code, "stations", {"pageNo": 1}))
                self._stations.put(account, station)

        device_key = credential_key(account, station)
        groups = self._devices.get(device_key)
        if groups is None:
            groups = _group_devices(
                await self._call(host, username, system_code, "getDevList", {"stationCodes": station})
            )
            self._devices.put(device_key, groups)

        kpis: dict[int, list[dict[str, Any]]] = {}
        for type_id in READ_TYPES:
            ids = groups.get(type_id)
            if not ids:
                continue
            data = await self._call(
                host, username, system_code, "getDevRealKpi", {"devIds": ",".join(ids), "devTypeId": type_id}
            )
            kpis[type_id] = _kpi_maps(data)

        reading = parse_kpis(
            kpis, timestamp=self._clock().replace(microsecond=0),
            meter_positive_means=self._meter_sign, battery_positive_means=self._battery_sign,
        )
        self._recent.put(recent_key, [reading])
        return [reading.model_copy(deep=True)]
