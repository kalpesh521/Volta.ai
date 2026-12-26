"""Growatt and Huawei FusionSolar adapters against documented-shape fixtures via httpx.MockTransport: units, direction,
missing battery, night, auth vs retryable errors, Huawei re-login on an expired session (exactly one retry), host
allow-lists, discovery caching, the reuse window for Test-then-Save, and that no secret ends up in an error message.
No network."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from app.connectors.adapters import get_adapter, provider_info
from app.connectors.adapters.growatt import GrowattAdapter, normalize_server
from app.connectors.adapters.huawei import HuaweiAdapter, normalize_region, parse_kpis
from app.connectors.contracts import AdapterError, Capabilities, HomeFacts
from app.connectors.normalizer import CounterState, normalize

FIXTURES = Path(__file__).parent / "fixtures" / "connectors"
NOW = datetime(2026, 12, 19, 4, 45, tzinfo=timezone.utc)
GW_TOKEN = "gw0123456789abcdefSECRETtoken"
GW_CREDS = {"token": GW_TOKEN}
HW_CODE = "Hw-System-Code-SECRET!"
HW_SESSION = "x-session-token-SECRET"
HW_CREDS = {"region": "eu5", "username": "volta_api", "system_code": HW_CODE}


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


# ----------------------------------------------------------------------------------------------- Growatt


def growatt(routes: dict[str, object], *, calls: list | None = None, ticks: Clock | None = None) -> GrowattAdapter:
    """`routes` maps the path after /v1/ to a fixture name, an httpx.Response or an exception."""

    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        path = request.url.path.removeprefix("/v1/")
        route = routes.get(path)
        if route is None:
            return httpx.Response(404)
        if isinstance(route, Exception):
            raise route
        if isinstance(route, httpx.Response):
            return route
        return httpx.Response(200, json=fixture(str(route)))

    return GrowattAdapter(transport=httpx.MockTransport(handler), clock=lambda: NOW, monotonic=ticks or Clock())


GW_MIN = {
    "plant/list": "growatt_plant_list.json",
    "device/list": "growatt_device_list_min.json",
    "device/tlx/tlx_last_data": "growatt_tlx_day.json",
}


async def test_growatt_min_day_units_directions_counters_and_requests():
    calls: list = []
    [r] = await growatt(GW_MIN, calls=calls).fetch_latest(GW_CREDS)
    assert r.timestamp == NOW
    assert r.solar_power_kw == pytest.approx(4.5) and r.home_load_power_kw == pytest.approx(2.0)
    assert (r.grid_import_power_kw, r.grid_export_power_kw) == (0.0, pytest.approx(1.5))
    assert (r.battery_charge_power_kw, r.battery_discharge_power_kw) == (pytest.approx(1.0), 0.0)
    assert r.battery_soc_percent == 64
    assert r.solar_energy_total_kwh == pytest.approx(15234.5) and r.home_consumption_total_kwh == pytest.approx(9876.4)
    assert r.total_import_kwh == pytest.approx(2345.6) and r.total_export_kwh == pytest.approx(6543.2)
    assert r.grid_frequency_hz == pytest.approx(50.01)
    assert r.vendor_extra["pac"] == "3270.4" and r.vendor_extra["time"] == "2026-12-19 10:10:12"
    assert r.vendor_extra["growatt_device_type"] == 7 and "ppv" not in r.vendor_extra

    assert [c.url.path for c in calls] == ["/v1/plant/list", "/v1/device/list", "/v1/device/tlx/tlx_last_data"]
    assert all(c.url.host == "openapi.growatt.com" and c.url.scheme == "https" for c in calls)
    assert all(c.headers["token"] == GW_TOKEN for c in calls)
    assert calls[1].url.params["plant_id"] == "1356789"
    assert calls[2].method == "POST" and parse_qs(calls[2].content.decode()) == {"tlx_sn": ["NHB1234567"]}

    caps = Capabilities.from_reading(r)
    assert caps.solar and caps.load and caps.grid and caps.battery_power and caps.battery_soc and caps.lifetime_counters


async def test_growatt_min_night_discharge_and_import():
    routes = {**GW_MIN, "device/tlx/tlx_last_data": "growatt_tlx_night.json"}
    [r] = await growatt(routes).fetch_latest(GW_CREDS)
    assert r.solar_power_kw == 0.0, "night is zero solar, not missing"
    assert (r.grid_import_power_kw, r.grid_export_power_kw) == (pytest.approx(0.5), 0.0)
    assert (r.battery_charge_power_kw, r.battery_discharge_power_kw) == (0.0, pytest.approx(0.8))
    assert r.battery_soc_percent == 41


async def test_growatt_min_without_battery_leaves_battery_unknown_and_normalizes():
    routes = {**GW_MIN, "device/tlx/tlx_last_data": "growatt_tlx_no_battery.json"}
    [r] = await growatt(routes).fetch_latest(GW_CREDS)
    assert r.battery_charge_power_kw is None and r.battery_discharge_power_kw is None
    assert r.battery_soc_percent is None and r.home_consumption_total_kwh is None
    outcome = normalize(r, HomeFacts(household_id="h1", provider="growatt", has_battery=False), CounterState())
    assert outcome.payload is not None
    assert outcome.payload["battery_soc_percent"] == 0.0 and outcome.payload["battery_status"] == "unavailable"


async def test_growatt_sph_mapping_and_form_field():
    calls: list = []
    routes = {
        "plant/list": "growatt_plant_list.json",
        "device/list": "growatt_device_list_sph.json",
        "device/mix/mix_last_data": "growatt_mix_day.json",
    }
    [r] = await growatt(routes, calls=calls).fetch_latest(GW_CREDS)
    assert parse_qs(calls[-1].content.decode()) == {"mix_sn": ["SPH0012345"]}
    assert r.solar_power_kw == pytest.approx(3.8)
    assert (r.battery_charge_power_kw, r.battery_discharge_power_kw) == (pytest.approx(0.6), 0.0)
    assert r.battery_soc_percent == 77
    assert (r.grid_import_power_kw, r.grid_export_power_kw) == (0.0, pytest.approx(1.2))
    assert r.home_load_power_kw is None, "SPH documents no load power: left for the normalizer"
    assert r.total_import_kwh is None and r.total_export_kwh == pytest.approx(3100.2)
    assert r.grid_voltage_v == pytest.approx(238.4)
    assert r.vendor_extra["pacToUserR"] == 0.0 and r.vendor_extra["echarge1Total"] == 900.0
    outcome = normalize(r, HomeFacts(household_id="h1", provider="growatt", has_battery=True), CounterState())
    assert outcome.payload is not None and outcome.field_quality["home_load_power_kw"] == "derived"


async def test_growatt_unknown_device_type_falls_back_to_plant_overview_and_keeps_device_numbers():
    calls: list = []
    routes = {
        "plant/list": "growatt_plant_list.json",
        "device/list": "growatt_device_list_unknown.json",
        "plant/data": "growatt_plant_data.json",
    }
    [r] = await growatt(routes, calls=calls).fetch_latest(GW_CREDS)
    assert calls[-1].url.path == "/v1/plant/data" and calls[-1].url.params["plant_id"] == "1356789"
    assert r.solar_power_kw == pytest.approx(2.75) and r.solar_energy_total_kwh == pytest.approx(15234.5)
    assert r.grid_import_power_kw is None and r.battery_soc_percent is None
    assert r.vendor_extra["device_type"] == 6 and r.vendor_extra["device_model"] == "SPA 3000TL BL"
    assert r.vendor_extra["plant_timezone"] == "GMT+5:30"


async def test_growatt_discovery_is_cached_and_test_then_save_reuses_the_reading():
    calls: list = []
    ticks = Clock()
    adapter = growatt(GW_MIN, calls=calls, ticks=ticks)
    first = await adapter.fetch_latest(GW_CREDS)
    ticks.t = 10.0  # "Save" right after "Test connection"
    again = await adapter.fetch_latest(GW_CREDS)
    assert again == first and len(calls) == 3
    again[0].vendor_extra["mutated"] = True
    assert "mutated" not in (await adapter.fetch_latest(GW_CREDS))[0].vendor_extra

    ticks.t = 360.0  # next poll: discovery cached, one call
    await adapter.fetch_latest(GW_CREDS)
    assert [c.url.path for c in calls[3:]] == ["/v1/device/tlx/tlx_last_data"]


async def test_growatt_explicit_plant_and_device_skip_discovery_lists():
    calls: list = []
    routes = {"device/list": "growatt_device_list_two.json", "device/tlx/tlx_last_data": "growatt_tlx_day.json"}
    creds = {**GW_CREDS, "plant_id": "1356789", "device_sn": "nhb7654321", "server": "https://openapi-us.growatt.com/v1/"}
    await growatt(routes, calls=calls).fetch_latest(creds)
    assert [c.url.path for c in calls] == ["/v1/device/list", "/v1/device/tlx/tlx_last_data"]
    assert calls[0].url.host == "openapi-us.growatt.com"
    assert parse_qs(calls[1].content.decode()) == {"tlx_sn": ["NHB7654321"]}


@pytest.mark.parametrize(
    ("routes", "creds", "message"),
    [
        ({"plant/list": "growatt_plant_list_two.json"}, GW_CREDS, "several plants"),
        ({**GW_MIN, "device/list": "growatt_device_list_two.json"}, GW_CREDS, "several Growatt inverters"),
        (GW_MIN, {**GW_CREDS, "device_sn": "ZZZ0000000"}, "not in the plant"),
    ],
)
async def test_growatt_ambiguous_or_unknown_choice_asks_the_user(routes, creds, message):
    with pytest.raises(AdapterError) as err:
        await growatt(routes).fetch_latest(creds)
    assert message in str(err.value) and err.value.retryable is False


@pytest.mark.parametrize("fixture_name", ["growatt_auth_failed.json"])
async def test_growatt_auth_error_is_not_retryable_and_hides_the_token(fixture_name):
    with pytest.raises(AdapterError) as err:
        await growatt({"plant/list": fixture_name}).fetch_latest(GW_CREDS)
    assert err.value.auth is True and err.value.retryable is False
    assert GW_TOKEN not in str(err.value)


@pytest.mark.parametrize("status", [401, 403])
async def test_growatt_http_auth_status_is_auth(status):
    with pytest.raises(AdapterError) as err:
        await growatt({"plant/list": httpx.Response(status, text=GW_TOKEN)}).fetch_latest(GW_CREDS)
    assert err.value.auth is True and GW_TOKEN not in str(err.value)


@pytest.mark.parametrize(
    "route",
    [
        "growatt_rate_limited.json",
        "growatt_rate_limited_507.json",
        httpx.Response(429),
        httpx.Response(502),
        httpx.ConnectTimeout("timed out with token " + GW_TOKEN),
        httpx.ConnectError("https://openapi.growatt.com/v1/?token=" + GW_TOKEN),
    ],
)
async def test_growatt_rate_limit_5xx_and_network_errors_are_retryable(route):
    routes = {**GW_MIN, "device/tlx/tlx_last_data": route}
    with pytest.raises(AdapterError) as err:
        await growatt(routes).fetch_latest(GW_CREDS)
    assert err.value.retryable is True and err.value.auth is False
    assert GW_TOKEN not in str(err.value)


async def test_growatt_wrong_region_is_a_clear_non_retryable_error():
    with pytest.raises(AdapterError) as err:
        await growatt({"plant/list": "growatt_wrong_domain.json"}).fetch_latest(GW_CREDS)
    assert "different Growatt server" in str(err.value) and err.value.retryable is False and not err.value.auth


@pytest.mark.parametrize(
    "server",
    ["evil.example.com", "openapi.growatt.com.evil.net", "http://openapi.growatt.com", "openapi.growatt.com:8443",
     "169.254.169.254", "openapi.growatt.com/v1/../x", "server.growatt.com"],
)
async def test_growatt_server_allow_list_refuses_other_hosts_before_any_call(server):
    calls: list = []
    with pytest.raises(AdapterError) as err:
        await growatt(GW_MIN, calls=calls).fetch_latest({**GW_CREDS, "server": server})
    assert err.value.retryable is False and calls == []


def test_growatt_server_normalization():
    assert normalize_server("") == "openapi.growatt.com"
    assert normalize_server(" HTTPS://openapi-cn.growatt.com/v1/ ") == "openapi-cn.growatt.com"
    assert normalize_server("openapi-au.growatt.com") == "openapi-au.growatt.com"


@pytest.mark.parametrize(
    "creds",
    [{}, {"token": "short"}, {"token": "has spaces in it!"}, {**GW_CREDS, "plant_id": "abc"}, {**GW_CREDS, "device_sn": "x/../y"}],
)
async def test_growatt_bad_credentials_rejected_before_any_call(creds):
    calls: list = []
    with pytest.raises(AdapterError) as err:
        await growatt(GW_MIN, calls=calls).fetch_latest(creds)
    assert err.value.retryable is False and calls == []


# ----------------------------------------------------------------------------------------------- Huawei


def huawei(
    routes: dict[str, object] | None = None,
    *,
    calls: list | None = None,
    ticks: Clock | None = None,
    login: object = "huawei_login_ok.json",
    **kwargs,
) -> HuaweiAdapter:
    """`routes` maps the path after /thirdData/ (getDevRealKpi keyed by devTypeId) to a fixture, response, exception
    or a list of those (served in order, the last one repeating)."""
    routes = routes or {}
    served: dict[str, int] = {}
    tokens = iter([HW_SESSION, HW_SESSION + "-2", HW_SESSION + "-3"])

    def pick(key: str, route: object) -> object:
        if isinstance(route, list):
            index = served.get(key, 0)
            served[key] = index + 1
            return route[min(index, len(route) - 1)]
        return route

    def respond(route: object, headers: dict | None = None) -> httpx.Response:
        if isinstance(route, Exception):
            raise route
        if isinstance(route, httpx.Response):
            return route
        return httpx.Response(200, json=fixture(str(route)), headers=headers)

    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        path = request.url.path.removeprefix("/thirdData/")
        if path == "login":
            route = pick("login", login)
            headers = {"xsrf-token": next(tokens)} if route == "huawei_login_ok.json" else None
            return respond(route, headers)
        key = path
        if path == "getDevRealKpi":
            key = f"getDevRealKpi:{json.loads(request.content)['devTypeId']}"
        route = routes.get(key)
        if route is None:
            return httpx.Response(404)
        return respond(pick(key, route))

    return HuaweiAdapter(transport=httpx.MockTransport(handler), clock=lambda: NOW, monotonic=ticks or Clock(), **kwargs)


HW_DAY = {
    "stations": "huawei_stations.json",
    "getDevList": "huawei_dev_list_battery.json",
    "getDevRealKpi:38": "huawei_kpi_inverter_day.json",
    "getDevRealKpi:39": "huawei_kpi_battery_day.json",
    "getDevRealKpi:47": "huawei_kpi_meter_day.json",
}


def paths(calls: list) -> list[str]:
    out = []
    for c in calls:
        path = c.url.path.removeprefix("/thirdData/")
        if path == "getDevRealKpi":
            path += f":{json.loads(c.content)['devTypeId']}"
        out.append(path)
    return out


async def test_huawei_day_with_battery_login_discovery_units_and_unverified_signs_left_unknown():
    calls: list = []
    [r] = await huawei(HW_DAY, calls=calls).fetch_latest(HW_CREDS)
    assert paths(calls) == ["login", "stations", "getDevList", "getDevRealKpi:38", "getDevRealKpi:39", "getDevRealKpi:47"]
    assert all(c.url.host == "eu5.fusionsolar.huawei.com" and c.url.scheme == "https" and c.method == "POST" for c in calls)
    assert json.loads(calls[0].content) == {"userName": "volta_api", "systemCode": HW_CODE}
    assert "xsrf-token" not in calls[0].headers
    assert all(c.headers["xsrf-token"] == HW_SESSION for c in calls[1:])
    assert json.loads(calls[1].content) == {"pageNo": 1}
    assert json.loads(calls[2].content) == {"stationCodes": "NE=33554792"}
    assert json.loads(calls[3].content) == {"devIds": "1000000038", "devTypeId": 38}

    assert r.timestamp == NOW
    assert r.solar_power_kw == pytest.approx(4.5), "with a battery, solar is the DC input (mppt_power, kW)"
    assert r.solar_energy_total_kwh == pytest.approx(12345.6)
    assert r.battery_soc_percent == 64
    # Sign conventions are not confirmed by the documentation: direction stays unknown, raw values are kept.
    assert r.grid_import_power_kw is None and r.grid_export_power_kw is None
    assert r.battery_charge_power_kw is None and r.battery_discharge_power_kw is None
    assert r.vendor_extra["meter_active_power_w"] == 1500.0 and r.vendor_extra["battery_ch_discharge_power_w"] == 1000.0
    assert r.vendor_extra["inverter_day_cap"] == 18.2 and r.vendor_extra["inverter_active_power"] == 3.5
    assert r.vendor_extra["meter_reverse_active_cap"] == 6543.2 and r.vendor_extra["battery_charge_cap"] == 900.1
    assert "SDongleA" not in json.dumps(r.vendor_extra)


async def test_huawei_sign_split_once_conventions_are_configured():
    adapter = huawei(HW_DAY, meter_positive_means="export", battery_positive_means="charge")
    [r] = await adapter.fetch_latest(HW_CREDS)
    assert (r.grid_import_power_kw, r.grid_export_power_kw) == (0.0, pytest.approx(1.5))
    assert (r.battery_charge_power_kw, r.battery_discharge_power_kw) == (pytest.approx(1.0), 0.0)

    night = {
        **HW_DAY,
        "getDevRealKpi:38": "huawei_kpi_inverter_night.json",
        "getDevRealKpi:39": "huawei_kpi_battery_night.json",
        "getDevRealKpi:47": "huawei_kpi_meter_night.json",
    }
    [n] = await huawei(night, meter_positive_means="export", battery_positive_means="charge").fetch_latest(HW_CREDS)
    assert n.solar_power_kw == 0.0, "night is zero solar, not missing"
    assert (n.grid_import_power_kw, n.grid_export_power_kw) == (pytest.approx(0.5), 0.0)
    assert (n.battery_charge_power_kw, n.battery_discharge_power_kw) == (0.0, pytest.approx(0.8))
    assert n.battery_soc_percent == 41

    [opposite] = await huawei(HW_DAY, meter_positive_means="import", battery_positive_means="discharge").fetch_latest(HW_CREDS)
    assert (opposite.grid_import_power_kw, opposite.grid_export_power_kw) == (pytest.approx(1.5), 0.0)
    assert (opposite.battery_charge_power_kw, opposite.battery_discharge_power_kw) == (0.0, pytest.approx(1.0))


async def test_huawei_without_battery_uses_ac_output_and_leaves_battery_unknown():
    routes = {
        "stations": "huawei_stations.json",
        "getDevList": "huawei_dev_list_no_battery.json",
        "getDevRealKpi:38": "huawei_kpi_inverter_no_battery.json",
        "getDevRealKpi:47": "huawei_kpi_meter_day.json",
    }
    calls: list = []
    [r] = await huawei(routes, calls=calls).fetch_latest(HW_CREDS)
    assert "getDevRealKpi:39" not in paths(calls)
    assert r.solar_power_kw == pytest.approx(3.2), "without a battery, solar is the AC output (active_power, kW)"
    assert r.battery_soc_percent is None and r.battery_charge_power_kw is None and r.battery_discharge_power_kw is None
    assert Capabilities.from_reading(r).battery_soc is False


def test_huawei_meter_power_is_watts_converted_to_kw():
    kpis = {38: [{"active_power": 2.0}], 47: [{"active_power": -2500.0}]}
    r = parse_kpis(kpis, timestamp=NOW, meter_positive_means="export")
    assert (r.grid_import_power_kw, r.grid_export_power_kw) == (pytest.approx(2.5), 0.0)


def test_huawei_several_inverters_are_summed_and_several_meters_are_not_guessed():
    kpis = {
        38: [{"active_power": 2.0, "total_cap": 100.0}, {"active_power": 1.5, "total_cap": 50.0}],
        47: [{"active_power": 100.0}, {"active_power": -300.0}],
    }
    r = parse_kpis(kpis, timestamp=NOW, meter_positive_means="export")
    assert r.solar_power_kw == pytest.approx(3.5) and r.solar_energy_total_kwh == pytest.approx(150.0)
    assert r.grid_import_power_kw is None and r.vendor_extra["meter_count"] == 2


async def test_huawei_expired_session_relogs_in_exactly_once_and_retries():
    calls: list = []
    ticks = Clock()
    routes = {
        **HW_DAY,
        "getDevRealKpi:38": ["huawei_kpi_inverter_day.json", "huawei_session_expired.json", "huawei_kpi_inverter_day.json"],
    }
    adapter = huawei(routes, calls=calls, ticks=ticks)
    await adapter.fetch_latest(HW_CREDS)
    ticks.t = 360.0  # next poll: the cached session has expired on the vendor side
    calls.clear()
    [r] = await adapter.fetch_latest(HW_CREDS)
    assert paths(calls) == ["getDevRealKpi:38", "login", "getDevRealKpi:38", "getDevRealKpi:39", "getDevRealKpi:47"]
    assert calls[0].headers["xsrf-token"] == HW_SESSION
    assert all(c.headers["xsrf-token"] == HW_SESSION + "-2" for c in calls[2:]), "the new session is used from then on"
    assert r.solar_power_kw == pytest.approx(4.5)


async def test_huawei_session_expiring_again_after_relogin_is_retryable_and_not_looped():
    calls: list = []
    routes = {**HW_DAY, "stations": "huawei_session_expired.json"}
    with pytest.raises(AdapterError) as err:
        await huawei(routes, calls=calls).fetch_latest(HW_CREDS)
    assert paths(calls) == ["login", "stations", "login", "stations"]
    assert err.value.retryable is True and HW_CODE not in str(err.value) and HW_SESSION not in str(err.value)


async def test_huawei_token_is_cached_and_discovery_and_reading_reuse_save_calls():
    calls: list = []
    ticks = Clock()
    adapter = huawei(HW_DAY, calls=calls, ticks=ticks)
    first = await adapter.fetch_latest(HW_CREDS)
    ticks.t = 5.0
    assert await adapter.fetch_latest(HW_CREDS) == first and len(calls) == 6
    ticks.t = 360.0
    await adapter.fetch_latest(HW_CREDS)
    assert paths(calls[6:]) == ["getDevRealKpi:38", "getDevRealKpi:39", "getDevRealKpi:47"]


async def test_huawei_explicit_station_code_skips_the_plant_list():
    calls: list = []
    await huawei(HW_DAY, calls=calls).fetch_latest({**HW_CREDS, "station_code": "NE=33554792"})
    assert "stations" not in paths(calls)


@pytest.mark.parametrize(
    ("routes", "message"),
    [
        ({**HW_DAY, "stations": "huawei_stations_two.json"}, "several plants"),
        ({**HW_DAY, "getDevList": "huawei_dev_list_no_inverter.json"}, "No supported Huawei inverter"),
    ],
)
async def test_huawei_ambiguous_plant_or_missing_inverter_is_clear(routes, message):
    with pytest.raises(AdapterError) as err:
        await huawei(routes).fetch_latest(HW_CREDS)
    assert message in str(err.value) and err.value.retryable is False


@pytest.mark.parametrize("login", ["huawei_login_failed.json", httpx.Response(200, json={"success": True, "failCode": 0})])
async def test_huawei_login_failure_is_auth_not_retryable_and_hides_secrets(login):
    with pytest.raises(AdapterError) as err:
        await huawei(HW_DAY, login=login).fetch_latest(HW_CREDS)
    assert err.value.auth is True and err.value.retryable is False
    assert HW_CODE not in str(err.value) and "volta_api" not in str(err.value)


async def test_huawei_login_token_from_cookie_is_accepted():
    cookie = httpx.Response(
        200, json=fixture("huawei_login_ok.json"), headers={"set-cookie": f"XSRF-TOKEN={HW_SESSION}; Path=/; Secure"}
    )
    calls: list = []
    await huawei(HW_DAY, login=cookie, calls=calls).fetch_latest(HW_CREDS)
    assert calls[1].headers["xsrf-token"] == HW_SESSION


@pytest.mark.parametrize(
    ("route", "auth"),
    [
        ("huawei_no_permission.json", False),
        (httpx.Response(403), True),
        (httpx.Response(200, json={"success": False, "failCode": 20001, "data": None}), True),
        (httpx.Response(200, json={"success": False, "failCode": 20003, "data": None}), True),
    ],
)
async def test_huawei_permission_errors_are_not_retryable(route, auth):
    with pytest.raises(AdapterError) as err:
        await huawei({**HW_DAY, "getDevRealKpi:38": route}).fetch_latest(HW_CREDS)
    assert err.value.retryable is False and err.value.auth is auth


@pytest.mark.parametrize(
    "route",
    [
        "huawei_rate_limited.json",
        httpx.Response(429),
        httpx.Response(503),
        httpx.ReadTimeout("timeout " + HW_CODE),
        httpx.ConnectError(f"https://eu5.fusionsolar.huawei.com/?systemCode={HW_CODE}"),
    ],
)
async def test_huawei_rate_limit_5xx_and_network_errors_are_retryable(route):
    with pytest.raises(AdapterError) as err:
        await huawei({**HW_DAY, "getDevRealKpi:39": route}).fetch_latest(HW_CREDS)
    assert err.value.retryable is True and err.value.auth is False
    assert HW_CODE not in str(err.value) and HW_SESSION not in str(err.value)


async def test_huawei_rate_limited_login_is_retryable():
    with pytest.raises(AdapterError) as err:
        await huawei(HW_DAY, login="huawei_rate_limited.json").fetch_latest(HW_CREDS)
    assert err.value.retryable is True and err.value.auth is False


@pytest.mark.parametrize(
    "region",
    ["evil.example.com", "eu5.fusionsolar.huawei.com.evil.net", "http://eu5.fusionsolar.huawei.com",
     "eu5.fusionsolar.huawei.com:8443", "eu5.fusionsolar.huawei.com/thirdData", "169.254.169.254", "[::1]",
     "user@eu5.fusionsolar.huawei.com", "fusionsolar.huawei.com", "eu5..fusionsolar.huawei.com", ""],
)
async def test_huawei_host_allow_list_refuses_other_hosts_before_any_call(region):
    calls: list = []
    with pytest.raises(AdapterError) as err:
        await huawei(HW_DAY, calls=calls).fetch_latest({**HW_CREDS, "region": region})
    assert err.value.retryable is False and calls == []


def test_huawei_region_normalization():
    assert normalize_region("eu5") == "eu5.fusionsolar.huawei.com"
    assert normalize_region(" https://INTL.fusionsolar.huawei.com/ ") == "intl.fusionsolar.huawei.com"
    assert normalize_region("region01eu5.fusionsolar.huawei.com") == "region01eu5.fusionsolar.huawei.com"
    assert normalize_region("localhost") == "localhost.fusionsolar.huawei.com", "a bare label always stays on Huawei"


@pytest.mark.parametrize(
    "creds",
    [{"region": "eu5"}, {**HW_CREDS, "username": "has space"}, {**HW_CREDS, "station_code": "NE=1; DROP"}],
)
async def test_huawei_bad_credentials_rejected_before_any_call(creds):
    calls: list = []
    with pytest.raises(AdapterError):
        await huawei(HW_DAY, calls=calls).fetch_latest(creds)
    assert calls == []


# ----------------------------------------------------------------------------------------------- catalogue


def test_catalogue_offers_growatt_and_huawei_with_fields_and_shared_adapters():
    growatt_info, huawei_info = provider_info("growatt"), provider_info("huawei")
    # Huawei stays hidden until its meter and battery sign conventions are confirmed on a real plant.
    assert growatt_info.available and not huawei_info.available
    assert growatt_info.label == "Growatt" and huawei_info.label == "Huawei FusionSolar"
    assert growatt_info.min_poll_interval_s == 360 and huawei_info.min_poll_interval_s == 360
    assert growatt_info.supports_polling and huawei_info.supports_polling
    assert [f.name for f in growatt_info.fields if f.secret] == ["token"]
    assert [f.name for f in huawei_info.fields if f.secret] == ["system_code"]
    assert [f.name for f in growatt_info.fields if not f.required] == ["server", "plant_id", "device_sn"]
    assert [f.name for f in huawei_info.fields if not f.required] == ["station_code"]
    assert "6 minutes" in growatt_info.note and "reports them" in growatt_info.note
    assert "coming soon" in huawei_info.note.lower() and "webhook" in huawei_info.note.lower()
    assert get_adapter("growatt") is get_adapter("growatt") and get_adapter("huawei") is get_adapter("huawei")
    assert get_adapter("growatt").provider == "growatt" and get_adapter("huawei").provider == "huawei"
