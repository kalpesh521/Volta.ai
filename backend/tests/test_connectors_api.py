"""Connection API: catalogue, test/save/remove, credentials never echoed, ownership, webhook intake, and the simulator
leaving connected homes alone. Vendors are fakes; RabbitMQ is a recording publisher."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.connectors.adapters.solaredge import SolarEdgeAdapter
from app.connectors.adapters import get_adapter
from app.connectors.models import HomeDataConnection
from app.connectors.router import get_connector_adapters, get_telemetry_publisher, get_timezone_resolver
from app.connectors.secrets import decrypt_credentials
from app.connectors.service import token_digest
from app.modules.energy.schemas import TelemetryRecord
from main import app
from tests.assistant_helpers import INGEST_HEADERS, auth_headers
from tests.onboarding_helpers import complete_hybrid_onboarding

FIXTURES = Path(__file__).parent / "fixtures" / "connectors"
SECRET = "ABCDEF0123456789TOPSECRET"
SE = {"provider": "solaredge", "credentials": {"site_id": "123456", "api_key": SECRET}}


class RecordingPublisher:
    def __init__(self, *, fail: bool = False) -> None:
        self.payloads: list[dict] = []
        self.fail = fail

    async def publish(self, payload: dict) -> None:
        if self.fail:
            raise ConnectionError("broker down")
        self.payloads.append(payload)


def solaredge_adapters(status: int = 200, fixture: str = "solaredge_power_flow_day.json"):
    body = json.loads((FIXTURES / fixture).read_text())
    overview = json.loads((FIXTURES / "solaredge_overview.json").read_text())

    def handler(request: httpx.Request) -> httpx.Response:
        if status != 200:
            return httpx.Response(status)
        return httpx.Response(200, json=overview if request.url.path.endswith("/overview") else body)

    adapter = SolarEdgeAdapter(transport=httpx.MockTransport(handler))
    return lambda provider: adapter if provider == "solaredge" else get_adapter(provider)


@pytest.fixture(autouse=True)
def no_geocoding():
    """Saving a connection looks up the home's timezone; never over the network in tests."""
    async def resolver(location):
        return None

    app.dependency_overrides[get_timezone_resolver] = lambda: resolver


@pytest.fixture
def publisher():
    pub = RecordingPublisher()
    app.dependency_overrides[get_telemetry_publisher] = lambda: pub
    yield pub


@pytest.fixture
def vendor_ok():
    app.dependency_overrides[get_connector_adapters] = lambda: solaredge_adapters()


async def home(client, email: str) -> tuple[dict, str]:
    headers = await auth_headers(client, email)
    return headers, await complete_hybrid_onboarding(client, headers)


async def test_providers_catalogue_requires_auth_and_lists_contract(client):
    assert (await client.get("/energy/connectors/providers")).status_code == 401
    headers = await auth_headers(client, "prov@example.com")
    body = (await client.get("/energy/connectors/providers", headers=headers)).json()
    first = body["providers"][0]
    assert set(first) == {"provider", "label", "fields", "min_poll_interval_s", "supports_polling", "available", "note"}
    assert set(first["fields"][0]) == {"name", "label", "secret", "help", "required"}
    growatt = next(p for p in body["providers"] if p["provider"] == "growatt")
    assert growatt["available"] is True and growatt["note"]
    huawei = next(p for p in body["providers"] if p["provider"] == "huawei")
    assert huawei["available"] is False and "webhook" in huawei["note"].lower()


async def test_no_connection_is_demo_data(client):
    headers, _ = await home(client, "demo@example.com")
    body = (await client.get("/energy/me/connection", headers=headers)).json()
    assert body == {
        "provider": "simulator", "status": "not_connected", "capabilities": None, "last_success_at": None,
        "last_error": None, "poll_interval_s": None, "label": "Demo data",
    }


async def test_test_endpoint_returns_sample_and_saves_nothing(client, db_session, vendor_ok):
    headers, hid = await home(client, "test@example.com")
    res = await client.post("/energy/me/connection/test", json=SE, headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ok"] is True and body["error"] is None
    assert body["sample"] == {
        "solar_power_kw": 4.5, "home_load_power_kw": 2.0, "grid_import_power_kw": 0.0, "grid_export_power_kw": 1.5,
        "battery_soc_percent": 64,
    }
    assert body["capabilities"]["battery_soc"] is True and body["capabilities"]["battery_soh"] is False
    assert SECRET not in res.text
    assert (await db_session.execute(select(HomeDataConnection))).scalars().all() == []


async def test_test_endpoint_reports_auth_failure_in_body(client):
    app.dependency_overrides[get_connector_adapters] = lambda: solaredge_adapters(status=401)
    headers, _ = await home(client, "bad@example.com")
    body = (await client.post("/energy/me/connection/test", json=SE, headers=headers)).json()
    assert body["ok"] is False and "rejected the credentials" in body["error"] and body["sample"] is None


async def test_put_saves_encrypted_never_echoes_and_get_shows_status(client, db_session, vendor_ok):
    headers, hid = await home(client, "put@example.com")
    res = await client.put("/energy/me/connection", json=SE, headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["provider"] == "solaredge" and body["status"] == "active" and body["poll_interval_s"] == 600
    assert body["label"].startswith("SolarEdge") and "webhook_url" not in body
    assert SECRET not in res.text and "credentials" not in body

    row = (await db_session.execute(select(HomeDataConnection).where(HomeDataConnection.household_id == hid))).scalar_one()
    assert SECRET not in (row.encrypted_credentials or "")
    assert decrypt_credentials(row.encrypted_credentials, household_id=hid) == SE["credentials"]
    assert row.next_attempt_at is not None

    got = await client.get("/energy/me/connection", headers=headers)
    assert got.json()["status"] == "active" and SECRET not in got.text


async def test_put_failure_is_400_and_saves_nothing(client, db_session):
    app.dependency_overrides[get_connector_adapters] = lambda: solaredge_adapters(status=403)
    headers, _ = await home(client, "putfail@example.com")
    res = await client.put("/energy/me/connection", json=SE, headers=headers)
    assert res.status_code == 400
    assert res.json()["success"] is False and res.json()["error"]["code"] == "connection_test_failed"
    assert "Could not connect" in res.json()["error"]["message"] and SECRET not in res.text
    assert (await db_session.execute(select(HomeDataConnection))).scalars().all() == []


@pytest.mark.parametrize("provider", ["huawei", "simulator", "made-up"])
async def test_unavailable_providers_are_400(client, provider):
    headers, _ = await home(client, f"un-{provider}@example.com")
    res = await client.put("/energy/me/connection", json={"provider": provider, "credentials": {}}, headers=headers)
    assert res.status_code == 400


async def test_other_users_home_is_denied(client, vendor_ok):
    _, victim_home = await home(client, "victim@example.com")
    attacker, _ = await home(client, "attacker@example.com")
    params = {"household_id": victim_home}
    assert (await client.get("/energy/me/connection", headers=attacker, params=params)).status_code == 404
    assert (await client.put("/energy/me/connection", json=SE, headers=attacker, params=params)).status_code == 404
    assert (await client.post("/energy/me/connection/test", json=SE, headers=attacker, params=params)).status_code == 404
    assert (await client.delete("/energy/me/connection", headers=attacker, params=params)).status_code == 404


async def test_delete_returns_home_to_simulator_and_profiles_follow(client, db_session, vendor_ok):
    headers, hid = await home(client, "del@example.com")
    _, other = await home(client, "del-other@example.com")
    profiles = lambda r: {p["household_id"] for p in r.json()["profiles"]}  # noqa: E731

    before = await client.get("/energy/onboarding-profiles", headers=INGEST_HEADERS)
    assert {hid, other} <= profiles(before)

    assert (await client.put("/energy/me/connection", json=SE, headers=headers)).status_code == 200
    during = await client.get("/energy/onboarding-profiles", headers=INGEST_HEADERS)
    assert hid not in profiles(during) and other in profiles(during)

    # A failing or paused connection still owns the home: simulated ticks would mix demo data into real history.
    row = (await db_session.execute(select(HomeDataConnection))).scalar_one()
    for status in ("auth_failed", "paused", "error"):
        row.status = status
        await db_session.flush()
        assert hid not in profiles(await client.get("/energy/onboarding-profiles", headers=INGEST_HEADERS)), status

    assert (await client.delete("/energy/me/connection", headers=headers)).status_code == 204
    assert (await client.get("/energy/me/connection", headers=headers)).json()["status"] == "not_connected"
    assert hid in profiles(await client.get("/energy/onboarding-profiles", headers=INGEST_HEADERS))


async def test_webhook_connect_shows_url_once_and_stores_only_the_digest(client, db_session, publisher):
    headers, hid = await home(client, "hook@example.com")
    res = await client.put("/energy/me/connection", json={"provider": "webhook", "credentials": {}}, headers=headers)
    assert res.status_code == 200, res.text
    url = res.json()["webhook_url"]
    token = url.rsplit("/", 1)[1]
    # Built from API_PUBLIC_URL, never from the request (which is the web app's host through its /api proxy).
    assert url.startswith(settings.API_PUBLIC_URL.rstrip("/") + "/energy/connectors/webhook/") and len(token) >= 40
    assert not url.startswith("http://test/")
    row = (await db_session.execute(select(HomeDataConnection))).scalar_one()
    assert row.webhook_token_hash == token_digest(token) and token not in json.dumps(row.capabilities or {})
    assert "webhook_url" not in (await client.get("/energy/me/connection", headers=headers)).json()

    t0 = datetime(2026, 12, 19, 4, 0, tzinfo=timezone.utc)
    push = [
        {"timestamp": t0.isoformat(), "solar_power_kw": 3.0, "home_load_power_kw": 1.0, "grid_export_power_kw": 1.5,
         "grid_import_power_kw": 0, "battery_soc_percent": 60, "inverter_temp_c": 44},
        {"timestamp": (t0 + timedelta(minutes=5)).isoformat(), "solar_power_kw": 3.2, "home_load_power_kw": 1.2,
         "battery_charge_power_kw": 0.5, "battery_discharge_power_kw": 0},
        {"timestamp": (t0 + timedelta(minutes=10)).isoformat(), "home_load_power_kw": 1.0},
    ]
    res = await client.post(f"/energy/connectors/webhook/{token}", json=push)
    assert res.status_code == 202, res.text
    assert res.json() == {"accepted": 2, "skipped": [{"index": 2, "reason": "insufficient_fields:solar"}]}
    assert [p["household_id"] for p in publisher.payloads] == [hid, hid]
    for payload in publisher.payloads:
        TelemetryRecord.model_validate(payload)
    assert publisher.payloads[0]["vendor_extra"] == {"inverter_temp_c": 44}
    assert publisher.payloads[1]["grid_export_power_kw"] == pytest.approx(1.5)  # derived from the balance
    await db_session.refresh(row)
    assert row.counter_state["last_timestamp"] and row.last_success_at is not None

    # The same push again: already seen, nothing republished.
    again = await client.post(f"/energy/connectors/webhook/{token}", json=push[:2])
    assert again.json()["accepted"] == 0 and len(publisher.payloads) == 2

    # Rotating (PUT again) invalidates the old token.
    res2 = await client.put("/energy/me/connection", json={"provider": "webhook", "credentials": {}}, headers=headers)
    assert res2.json()["webhook_url"] != url
    assert (await client.post(f"/energy/connectors/webhook/{token}", json=push[:1])).status_code == 404


async def test_webhook_wrong_token_and_bad_body(client, publisher):
    headers, _ = await home(client, "hook2@example.com")
    url = (await client.put("/energy/me/connection", json={"provider": "webhook"}, headers=headers)).json()["webhook_url"]
    token = url.rsplit("/", 1)[1]
    assert (await client.post("/energy/connectors/webhook/" + "x" * 43, json={})).status_code == 404
    assert (await client.post("/energy/connectors/webhook/short", json={})).status_code == 404
    bad = await client.post(f"/energy/connectors/webhook/{token}", json={"solar_power_kw": 1})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "validation_error"
    notjson = await client.post(f"/energy/connectors/webhook/{token}", content=b"{nope", headers={"content-type": "application/json"})
    assert notjson.status_code == 400
    assert publisher.payloads == []


async def test_webhook_broker_down_is_503_and_keeps_state(client, db_session):
    pub = RecordingPublisher(fail=True)
    app.dependency_overrides[get_telemetry_publisher] = lambda: pub
    headers, _ = await home(client, "hook3@example.com")
    url = (await client.put("/energy/me/connection", json={"provider": "webhook"}, headers=headers)).json()["webhook_url"]
    reading = {"timestamp": "2026-12-19T04:00:00+00:00", "solar_power_kw": 1, "home_load_power_kw": 1,
               "grid_import_power_kw": 0, "grid_export_power_kw": 0}
    res = await client.post(url.replace("http://test", ""), json=reading)
    assert res.status_code == 503
    row = (await db_session.execute(select(HomeDataConnection))).scalar_one()
    assert row.counter_state is None


async def test_connection_test_is_rate_limited(client, vendor_ok):
    headers, _ = await home(client, "rl@example.com")
    codes = [(await client.post("/energy/me/connection/test", json=SE, headers=headers)).status_code for _ in range(11)]
    assert codes[:10] == [200] * 10 and codes[10] == 429
