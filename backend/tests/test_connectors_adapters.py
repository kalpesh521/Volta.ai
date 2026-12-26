"""Vendor adapters against recorded-shape fixtures via httpx.MockTransport: units, direction signs, missing battery,
night samples, auth vs retryable errors, and that no secret ends up in an error message. No network."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.connectors.adapters import PROVIDERS, get_adapter, provider_info
from app.connectors.adapters.fronius import FroniusAdapter, normalize_host
from app.connectors.adapters.solaredge import OVERVIEW_EVERY_S, SolarEdgeAdapter
from app.connectors.adapters.webhook import WebhookParseError, parse_readings
from app.connectors.contracts import AdapterError, Capabilities, HomeFacts
from app.connectors.normalizer import normalize
from app.modules.energy.schemas import TelemetryRecord

FIXTURES = Path(__file__).parent / "fixtures" / "connectors"
NOW = datetime(2026, 12, 19, 4, 45, tzinfo=timezone.utc)
SE_CREDS = {"site_id": "123456", "api_key": "ABCDEF0123456789SECRET"}


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def solaredge(flow: str, *, overview: dict | None = None, calls: list | None = None, status: int = 200, clock_s=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        if status != 200:
            return httpx.Response(status, json={"error": "nope"})
        if request.url.path.endswith("/currentPowerFlow"):
            return httpx.Response(200, json=fixture(flow))
        if request.url.path.endswith("/overview"):
            return httpx.Response(200, json=overview or fixture("solaredge_overview.json"))
        return httpx.Response(404)

    ticks = clock_s if clock_s is not None else [0.0]
    return SolarEdgeAdapter(transport=httpx.MockTransport(handler), clock=lambda: NOW, monotonic=lambda: ticks[0])


def fronius(name: str | None = None, *, status: int = 200, raise_exc: Exception | None = None, calls: list | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        if raise_exc is not None:
            raise raise_exc
        if status != 200:
            return httpx.Response(status)
        return httpx.Response(200, json=fixture(name or "fronius_day.json"))

    return FroniusAdapter(transport=httpx.MockTransport(handler), clock=lambda: NOW, check_address=False)


# ----------------------------------------------------------------------------------------------- SolarEdge


async def test_solaredge_day_kw_directions_from_connections():
    calls: list = []
    [r] = await solaredge("solaredge_power_flow_day.json", calls=calls).fetch_latest(SE_CREDS)
    assert r.solar_power_kw == 4.5 and r.home_load_power_kw == 2.0
    assert (r.grid_import_power_kw, r.grid_export_power_kw) == (0.0, 1.5)  # LOAD → Grid is export
    assert (r.battery_charge_power_kw, r.battery_discharge_power_kw) == (1.0, 0.0)  # PV → Storage is charge
    assert r.battery_soc_percent == 64
    assert r.vendor_extra["lifetime_energy_wh"] == 761985.75
    assert r.vendor_extra["storage_critical"] is False and r.vendor_extra["updateRefreshRate"] == 3
    assert r.solar_energy_total_kwh is None, "overview energy is informational, not a per-sample counter"
    assert calls[0].url.params["api_key"] == SE_CREDS["api_key"]
    assert calls[0].url.path == "/site/123456/currentPowerFlow"


async def test_solaredge_w_unit_is_converted_and_import_discharge():
    [r] = await solaredge("solaredge_power_flow_w_unit.json").fetch_latest(SE_CREDS)
    assert r.solar_power_kw == pytest.approx(1.0) and r.home_load_power_kw == pytest.approx(2.3)
    assert (r.grid_import_power_kw, r.grid_export_power_kw) == (pytest.approx(0.8), 0.0)
    assert (r.battery_charge_power_kw, r.battery_discharge_power_kw) == (0.0, pytest.approx(0.5))


async def test_solaredge_missing_battery_leaves_battery_unknown_and_normalizes_for_no_battery_home():
    [r] = await solaredge("solaredge_power_flow_no_battery.json").fetch_latest(SE_CREDS)
    assert r.battery_charge_power_kw is None and r.battery_soc_percent is None
    caps = Capabilities.from_reading(r)
    assert caps.solar and caps.grid and not caps.battery_soc
    out = normalize(r, HomeFacts(household_id="home_x", provider="solaredge", has_battery=False))
    record = TelemetryRecord.model_validate(out.payload)
    assert record.grid_import_power_kw == pytest.approx(0.7)


async def test_solaredge_night_sample_is_zero_solar_not_missing():
    [r] = await solaredge("solaredge_power_flow_night.json").fetch_latest(SE_CREDS)
    assert r.solar_power_kw == 0.0
    out = normalize(r, HomeFacts(household_id="home_x", provider="solaredge", has_battery=True, battery_usable_kwh=9.5))
    assert out.reason == "ok"
    assert out.payload["grid_import_power_kw"] == pytest.approx(0.6)
    assert out.payload["battery_soc_percent"] == 20


async def test_solaredge_overview_is_called_at_most_every_half_hour_per_site():
    calls: list = []
    clock = [0.0]
    adapter = solaredge("solaredge_power_flow_day.json", calls=calls, clock_s=clock)
    await adapter.fetch_latest(SE_CREDS)
    clock[0] = 600.0
    [second] = await adapter.fetch_latest(SE_CREDS)
    clock[0] = OVERVIEW_EVERY_S + 1
    await adapter.fetch_latest(SE_CREDS)
    overview_calls = [c for c in calls if c.url.path.endswith("/overview")]
    assert len(overview_calls) == 2
    assert "lifetime_energy_wh" not in second.vendor_extra


@pytest.mark.parametrize("status", [401, 403])
async def test_solaredge_auth_error_is_not_retryable_and_hides_the_key(status):
    with pytest.raises(AdapterError) as err:
        await solaredge("solaredge_power_flow_day.json", status=status).fetch_latest(SE_CREDS)
    assert err.value.auth is True and err.value.retryable is False
    assert SE_CREDS["api_key"] not in str(err.value)


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_solaredge_rate_limit_and_server_errors_are_retryable(status):
    with pytest.raises(AdapterError) as err:
        await solaredge("solaredge_power_flow_day.json", status=status).fetch_latest(SE_CREDS)
    assert err.value.retryable is True and err.value.auth is False


async def test_solaredge_timeout_is_retryable_and_hides_the_key():
    def handler(request):
        raise httpx.ReadTimeout(f"timed out {request.url}", request=request)

    adapter = SolarEdgeAdapter(transport=httpx.MockTransport(handler), clock=lambda: NOW)
    with pytest.raises(AdapterError) as err:
        await adapter.fetch_latest(SE_CREDS)
    assert err.value.retryable and SE_CREDS["api_key"] not in str(err.value)


@pytest.mark.parametrize(
    "creds", [{}, {"site_id": "12/../x", "api_key": "ABCDEF0123456789"}, {"site_id": "1", "api_key": "a b"}]
)
async def test_solaredge_bad_credentials_rejected_before_any_call(creds):
    calls: list = []
    with pytest.raises(AdapterError) as err:
        await solaredge("solaredge_power_flow_day.json", calls=calls).fetch_latest(creds)
    assert not err.value.retryable and calls == []


async def test_solaredge_unknown_unit_is_an_error():
    body = fixture("solaredge_power_flow_day.json")
    body["siteCurrentPowerFlow"]["unit"] = "hp"
    adapter = SolarEdgeAdapter(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body)), clock=lambda: NOW)
    with pytest.raises(AdapterError):
        await adapter.fetch_latest(SE_CREDS)


async def test_solaredge_grid_power_without_direction_is_left_unknown():
    body = fixture("solaredge_power_flow_no_battery.json")
    body["siteCurrentPowerFlow"]["connections"] = []
    adapter = SolarEdgeAdapter(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body)), clock=lambda: NOW)
    [r] = await adapter.fetch_latest(SE_CREDS)
    assert r.grid_import_power_kw is None and r.grid_export_power_kw is None
    out = normalize(r, HomeFacts(household_id="h", provider="solaredge", has_battery=False))
    assert out.payload["grid_import_power_kw"] == pytest.approx(0.7)  # derived from the balance instead
    assert out.field_quality["grid_import_power_kw"] == "derived"


# ----------------------------------------------------------------------------------------------- Fronius


async def test_fronius_day_signs_units_soc_and_counter():
    calls: list = []
    [r] = await fronius("fronius_day.json", calls=calls).fetch_latest({"host": "192.168.1.50"})
    assert str(calls[0].url) == "http://192.168.1.50/solar_api/v1/GetPowerFlowRealtimeData.fcgi"
    assert r.solar_power_kw == pytest.approx(3.2) and r.home_load_power_kw == pytest.approx(1.3)
    assert (r.grid_import_power_kw, r.grid_export_power_kw) == (0.0, pytest.approx(1.1))  # P_Grid − = export
    assert (r.battery_charge_power_kw, r.battery_discharge_power_kw) == (pytest.approx(0.8), 0.0)  # P_Akku − = charge
    assert r.battery_soc_percent == 72.5
    assert r.solar_energy_total_kwh == pytest.approx(1530.0)
    assert r.timestamp.isoformat() == "2026-12-19T10:15:30+05:30"
    assert r.vendor_extra["Mode"] == "bidirectional" and "P_PV" not in r.vendor_extra
    out = normalize(r, HomeFacts(household_id="h", provider="fronius", has_battery=True, battery_usable_kwh=9.5))
    TelemetryRecord.model_validate(out.payload)
    assert out.payload["data_quality"] == "partial"  # SOH is not reported → marked missing, never 0


async def test_fronius_night_null_pv_is_zero_and_flagged():
    [r] = await fronius("fronius_night.json").fetch_latest({"host": "inverter.lan:8080"})
    assert r.solar_power_kw == 0.0 and r.vendor_extra["pv_reported_null"] is True
    assert (r.battery_charge_power_kw, r.battery_discharge_power_kw) == (0.0, pytest.approx(0.45))
    assert (r.grid_import_power_kw, r.grid_export_power_kw) == (pytest.approx(0.05), 0.0)


async def test_fronius_without_battery():
    [r] = await fronius("fronius_no_battery.json").fetch_latest({"host": "10.0.0.7"})
    assert r.battery_charge_power_kw is None and r.battery_soc_percent is None
    out = normalize(r, HomeFacts(household_id="h", provider="fronius", has_battery=False))
    assert out.payload["home_load_power_kw"] == pytest.approx(2.8)


async def test_fronius_unreachable_is_retryable():
    with pytest.raises(AdapterError) as err:
        await fronius(raise_exc=httpx.ConnectError("no route")).fetch_latest({"host": "192.168.1.50"})
    assert err.value.retryable and not err.value.auth


async def test_fronius_head_error_code_is_an_error():
    body = fixture("fronius_day.json")
    body["Head"]["Status"]["Code"] = 255
    adapter = FroniusAdapter(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body)), check_address=False)
    with pytest.raises(AdapterError):
        await adapter.fetch_latest({"host": "192.168.1.50"})


@pytest.mark.parametrize("host", ["", "http://x/evil", "ftp://x", "a b", "x/../y", "host:port"])
def test_fronius_host_validation(host):
    with pytest.raises(AdapterError):
        normalize_host({"host": host})


@pytest.mark.parametrize("host", ["127.0.0.1", "169.254.169.254", "0.0.0.0", "[::1]:80", "localhost"])
async def test_fronius_refuses_loopback_and_metadata_addresses(host):
    calls: list = []
    adapter = FroniusAdapter(transport=httpx.MockTransport(lambda r: calls.append(r) or httpx.Response(200)))
    with pytest.raises(AdapterError) as err:
        await adapter.fetch_latest({"host": host})
    assert not err.value.retryable and calls == []


# ----------------------------------------------------------------------------------------------- webhook + catalogue


def test_webhook_parse_keeps_unknown_fields_as_vendor_extra_and_sorts():
    readings = parse_readings(
        [
            {"timestamp": "2026-12-19T10:05:00+05:30", "solar_power_kw": 2, "inverter_temp_c": 41, "nested": {"x": 1}},
            {"timestamp": "2026-12-19T10:00:00+05:30", "solar_power_kw": 1},
        ]
    )
    assert [r.solar_power_kw for r in readings] == [1, 2]
    assert readings[1].vendor_extra == {"inverter_temp_c": 41}


@pytest.mark.parametrize("body", [None, [], "x", [{"solar_power_kw": 1}], [1], [{"timestamp": "t", "solar_power_kw": "a"}]])
def test_webhook_parse_rejects_bad_bodies(body):
    with pytest.raises(WebhookParseError):
        parse_readings(body)


def test_catalogue_and_registry():
    names = [p.provider for p in PROVIDERS]
    assert names == ["solaredge", "fronius", "webhook", "growatt", "huawei"]
    assert provider_info("growatt").available is True
    assert provider_info("huawei").available is False and "webhook" in provider_info("huawei").note.lower()
    assert provider_info("solaredge").min_poll_interval_s == 600
    assert provider_info("fronius").min_poll_interval_s == 60
    assert [f.name for f in provider_info("solaredge").fields if f.secret] == ["api_key"]
    for name in ("simulator", "nope"):
        with pytest.raises(KeyError):
            get_adapter(name)


async def test_fronius_private_addresses_follow_the_setting(monkeypatch):
    from app.core.config import settings

    def adapter(calls):
        return FroniusAdapter(transport=httpx.MockTransport(
            lambda r: calls.append(r) or httpx.Response(200, json=fixture("fronius_day.json"))), clock=lambda: NOW)

    calls: list = []
    monkeypatch.setattr(settings, "CONNECTOR_ALLOW_PRIVATE_HOSTS", False)
    for host in ("192.168.1.50", "10.0.0.7", "172.16.0.2"):
        with pytest.raises(AdapterError):
            await adapter(calls).fetch_latest({"host": host})
    assert calls == []
    monkeypatch.setattr(settings, "CONNECTOR_ALLOW_PRIVATE_HOSTS", True)
    [reading] = await adapter(calls).fetch_latest({"host": "192.168.1.50"})
    assert reading.solar_power_kw is not None and len(calls) == 1
    with pytest.raises(AdapterError):  # loopback and cloud metadata stay refused even then
        await adapter(calls).fetch_latest({"host": "169.254.169.254"})
