"""Connector operations: Prometheus metrics (worker polls, webhook pushes, connections gauge), the per-token webhook
rate limit, and the home's timezone looked up from its onboarding location. HTTP to the geocoder is always mocked."""
from __future__ import annotations

import asyncio
import types
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from prometheus_client import REGISTRY
from sqlalchemy import select

import app.connectors.service as service_module
import app.workers.connectors as worker_module
from app.connectors.contracts import AdapterError, PartialReading
from app.connectors.models import HomeDataConnection
from app.connectors.router import get_telemetry_publisher, get_timezone_resolver, webhook_token_key
from app.connectors.secrets import encrypt_credentials
from app.connectors.service import home_facts, skip_reason_label
from app.connectors.timezones import resolve_timezone, valid_timezone
from app.core.config import settings
from app.core.rate_limit import limiter, rate_limit_key
from app.workers.connectors import refresh_connection_gauge, run_cycle
from main import app
from tests.assistant_helpers import auth_headers
from tests.onboarding_helpers import complete_hybrid_onboarding

NOW = datetime(2026, 12, 26, 5, 0, tzinfo=timezone.utc)
CREDS = {"host": "192.168.1.50"}
GEO_URL = "https://geo.test/v1/search"


def metric(name: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


class FakeAdapter:
    provider = "fronius"
    min_poll_interval_s = 60

    def __init__(self, *, readings=None, error: AdapterError | None = None) -> None:
        self.readings = readings or []
        self.error = error

    async def fetch_latest(self, credentials):
        if self.error is not None:
            raise self.error
        return self.readings


class Publisher:
    def __init__(self) -> None:
        self.payloads: list[dict] = []

    async def publish(self, payload):
        self.payloads.append(payload)


def reading(ts: datetime, solar: float | None = 2.0) -> PartialReading:
    return PartialReading(
        timestamp=ts, solar_power_kw=solar, home_load_power_kw=1.0, grid_import_power_kw=0.0,
        grid_export_power_kw=0.5, battery_charge_power_kw=0.5, battery_discharge_power_kw=0.0, battery_soc_percent=60,
    )


@pytest.fixture
def factory(db_session):
    @asynccontextmanager
    async def scope():
        yield db_session

    return scope


@pytest.fixture
def publisher():
    pub = Publisher()
    app.dependency_overrides[get_telemetry_publisher] = lambda: pub
    return pub


@pytest.fixture
def geocoder():
    """Records the locations the save asked about; answers with `zone` (or raises when it is an exception)."""
    calls: list[str | None] = []
    state = {"zone": None}

    async def resolver(location):
        calls.append(location)
        if isinstance(state["zone"], Exception):
            raise state["zone"]
        return state["zone"]

    app.dependency_overrides[get_timezone_resolver] = lambda: resolver
    return types.SimpleNamespace(calls=calls, state=state)


async def onboarded(client, email: str) -> tuple[dict, str]:
    headers = await auth_headers(client, email)
    return headers, await complete_hybrid_onboarding(client, headers)


async def polled_home(client, db_session, email: str, **row) -> HomeDataConnection:
    _, hid = await onboarded(client, email)
    conn = HomeDataConnection(
        household_id=hid, provider="fronius", status="active",
        encrypted_credentials=row.pop("encrypted_credentials", None) or encrypt_credentials(CREDS, household_id=hid),
        poll_interval_s=60, next_attempt_at=NOW - timedelta(seconds=1), **row,
    )
    db_session.add(conn)
    await db_session.flush()
    return conn


async def webhook_token(client, headers: dict) -> str:
    res = await client.put("/energy/me/connection", json={"provider": "webhook"}, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["webhook_url"].rsplit("/", 1)[1]


# --- timezone lookup ------------------------------------------------------------------------------------------------

def geo_transport(answers: dict[str, object], seen: list[str] | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        name = request.url.params["name"]
        if seen is not None:
            seen.append(name)
        answer = answers.get(name, {"results": []})
        if isinstance(answer, int):
            return httpx.Response(answer)
        return httpx.Response(200, json=answer)

    return httpx.MockTransport(handler)


async def test_resolve_timezone_tries_whole_text_then_the_place_name():
    seen: list[str] = []
    transport = geo_transport({"Pune": {"results": [{"name": "Pune", "timezone": "Asia/Kolkata"}]}}, seen)
    zone = await resolve_timezone("Pune,  India", base_url=GEO_URL, timeout_s=2, transport=transport)
    assert zone == "Asia/Kolkata" and seen == ["Pune, India", "Pune"]

    berlin = geo_transport({"Berlin, Germany": {"results": [{"timezone": "Europe/Berlin"}]}})
    assert await resolve_timezone("Berlin, Germany", base_url=GEO_URL, timeout_s=2, transport=berlin) == "Europe/Berlin"


@pytest.mark.parametrize(
    "answer",
    [500, {"results": []}, {"results": [{"timezone": "Mars/Olympus_Mons"}]}, {"nothing": 1}, ["not", "a", "dict"]],
)
async def test_resolve_timezone_returns_none_on_any_failure(answer):
    transport = geo_transport({"Atlantis": answer})
    assert await resolve_timezone("Atlantis", base_url=GEO_URL, timeout_s=2, transport=transport) is None


async def test_resolve_timezone_is_bounded_by_its_timeout():
    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200, json={"results": [{"timezone": "Europe/Paris"}]})

    loop = asyncio.get_running_loop()
    started = loop.time()
    zone = await resolve_timezone("Paris", base_url=GEO_URL, timeout_s=0.2, transport=httpx.MockTransport(slow))
    assert zone is None and loop.time() - started < 2


async def test_resolve_timezone_skips_empty_location_or_url():
    seen: list[str] = []
    transport = geo_transport({}, seen)
    assert await resolve_timezone("", base_url=GEO_URL, timeout_s=1, transport=transport) is None
    assert await resolve_timezone(None, base_url=GEO_URL, timeout_s=1, transport=transport) is None
    assert await resolve_timezone("Pune", base_url="", timeout_s=1, transport=transport) is None
    assert seen == []


def test_valid_timezone_and_home_facts_fallback():
    assert valid_timezone("Europe/Berlin") == "Europe/Berlin"
    assert valid_timezone("Not/AZone") is None and valid_timezone("") is None and valid_timezone(None) is None
    system = types.SimpleNamespace(household_id="h1", system_type="on_grid", battery_config=None)
    assert home_facts(system, "fronius", "America/New_York").timezone == "America/New_York"
    assert home_facts(system, "fronius", None).timezone == settings.CONNECTOR_DEFAULT_TIMEZONE == "Asia/Kolkata"
    assert home_facts(system, "fronius", "garbage").timezone == "Asia/Kolkata"


async def test_put_stores_the_zone_from_the_onboarding_location(client, db_session, geocoder):
    geocoder.state["zone"] = "Europe/Berlin"
    headers, hid = await onboarded(client, "tz-put@example.com")
    await webhook_token(client, headers)
    assert geocoder.calls == ["Pune, India"]
    row = (await db_session.execute(select(HomeDataConnection).where(HomeDataConnection.household_id == hid))).scalar_one()
    assert row.timezone == "Europe/Berlin"


@pytest.mark.parametrize("zone", [None, "Not/AZone", RuntimeError("geocoder exploded")])
async def test_put_still_saves_when_the_lookup_fails(client, db_session, geocoder, zone):
    geocoder.state["zone"] = zone
    headers, hid = await onboarded(client, f"tz-fail-{type(zone).__name__}@example.com")
    await webhook_token(client, headers)
    row = (await db_session.execute(select(HomeDataConnection).where(HomeDataConnection.household_id == hid))).scalar_one()
    assert row.timezone is None and row.status == "active"


async def test_worker_and_webhook_use_the_stored_zone(client, db_session, factory, geocoder, publisher, monkeypatch):
    seen: list[str] = []
    real = service_module.normalize_checked

    def spy(reading, facts, state):
        seen.append(facts.timezone)
        return real(reading, facts, state)

    monkeypatch.setattr(worker_module, "normalize_checked", spy)
    monkeypatch.setattr(service_module, "normalize_checked", spy)

    await polled_home(client, db_session, "tz-worker@example.com", timezone="America/New_York")
    adapter = FakeAdapter(readings=[reading(NOW - timedelta(minutes=1))])
    await run_cycle(session_factory=factory, adapters=lambda p: adapter, publisher=Publisher(), now=NOW)
    assert seen == ["America/New_York"]

    geocoder.state["zone"] = "Australia/Sydney"
    headers, _ = await onboarded(client, "tz-hook@example.com")
    token = await webhook_token(client, headers)
    push = {"timestamp": NOW.isoformat(), "solar_power_kw": 1, "home_load_power_kw": 1, "grid_import_power_kw": 0,
            "grid_export_power_kw": 0}
    assert (await client.post(f"/energy/connectors/webhook/{token}", json=push)).status_code == 202
    assert seen[-1] == "Australia/Sydney"


# --- metrics --------------------------------------------------------------------------------------------------------

def test_skip_reason_label_is_bounded():
    assert skip_reason_label("insufficient_fields:solar") == "insufficient_fields"
    assert skip_reason_label("insufficient_fields:grid,battery") == "insufficient_fields"
    assert skip_reason_label("stale_or_duplicate") == "stale_or_duplicate"
    assert skip_reason_label("invalid_record") == "invalid_record"
    assert skip_reason_label("something new from a vendor") == "other"


async def test_worker_counts_polls_readings_skips_and_duration(client, db_session, factory):
    await polled_home(client, db_session, "m-ok@example.com")
    ok0 = metric("volta_connector_polls_total", provider="fronius", outcome="ok")
    pub0 = metric("volta_connector_readings_published_total", provider="fronius")
    skip0 = metric("volta_connector_samples_skipped_total", provider="fronius", reason="insufficient_fields")
    dur0 = metric("volta_connector_poll_seconds_count", provider="fronius")

    adapter = FakeAdapter(readings=[reading(NOW - timedelta(minutes=2)), reading(NOW - timedelta(minutes=1), solar=None)])
    result = await run_cycle(session_factory=factory, adapters=lambda p: adapter, publisher=Publisher(), now=NOW)
    assert (result.succeeded, result.published) == (1, 1)

    assert metric("volta_connector_polls_total", provider="fronius", outcome="ok") == ok0 + 1
    assert metric("volta_connector_readings_published_total", provider="fronius") == pub0 + 1
    assert metric("volta_connector_samples_skipped_total", provider="fronius", reason="insufficient_fields") == skip0 + 1
    assert metric("volta_connector_poll_seconds_count", provider="fronius") == dur0 + 1


@pytest.mark.parametrize(
    ("error", "outcome"),
    [
        (AdapterError("rejected", retryable=False, auth=True), "auth_failed"),
        (AdapterError("timed out", retryable=True), "retryable_error"),
        (AdapterError("bad request", retryable=False), "error"),
    ],
)
async def test_worker_counts_failures_by_outcome(client, db_session, factory, error, outcome):
    await polled_home(client, db_session, f"m-{outcome}@example.com")
    before = metric("volta_connector_polls_total", provider="fronius", outcome=outcome)
    await run_cycle(session_factory=factory, adapters=lambda p: FakeAdapter(error=error), publisher=Publisher(), now=NOW)
    assert metric("volta_connector_polls_total", provider="fronius", outcome=outcome) == before + 1


async def test_worker_counts_undecryptable_credentials(client, db_session, factory):
    await polled_home(client, db_session, "m-decrypt@example.com", encrypted_credentials="bm90LXJlYWwtY2lwaGVydGV4dA==")
    before = metric("volta_connector_polls_total", provider="fronius", outcome="decrypt_failed")
    await run_cycle(session_factory=factory, adapters=lambda p: FakeAdapter(), publisher=Publisher(), now=NOW)
    assert metric("volta_connector_polls_total", provider="fronius", outcome="decrypt_failed") == before + 1


async def test_webhook_counts_outcomes_readings_and_skips(client, geocoder, publisher):
    headers, _ = await onboarded(client, "m-hook@example.com")
    token = await webhook_token(client, headers)
    names = ("accepted", "unknown_token", "invalid_body")
    before = {n: metric("volta_connector_webhook_requests_total", outcome=n) for n in names}
    pub0 = metric("volta_connector_readings_published_total", provider="webhook")
    skip0 = metric("volta_connector_samples_skipped_total", provider="webhook", reason="insufficient_fields")

    push = [
        {"timestamp": NOW.isoformat(), "solar_power_kw": 1, "home_load_power_kw": 1, "grid_import_power_kw": 0,
         "grid_export_power_kw": 0},
        {"timestamp": (NOW + timedelta(minutes=5)).isoformat(), "home_load_power_kw": 1.0},
    ]
    assert (await client.post(f"/energy/connectors/webhook/{token}", json=push)).status_code == 202
    assert (await client.post("/energy/connectors/webhook/" + "x" * 43, json=push)).status_code == 404
    assert (await client.post(f"/energy/connectors/webhook/{token}", json={"solar_power_kw": 1})).status_code == 400

    for name in names:
        assert metric("volta_connector_webhook_requests_total", outcome=name) == before[name] + 1, name
    assert metric("volta_connector_readings_published_total", provider="webhook") == pub0 + 1
    assert metric("volta_connector_samples_skipped_total", provider="webhook", reason="insufficient_fields") == skip0 + 1


async def test_connection_gauge_counts_by_provider_and_status_and_zeroes_gone_pairs(client, db_session, factory):
    a = await polled_home(client, db_session, "g-a@example.com")
    await polled_home(client, db_session, "g-b@example.com")
    counts = await refresh_connection_gauge(factory)
    assert counts[("fronius", "active")] == 2
    assert metric("volta_connector_connections", provider="fronius", status="active") == 2

    a.status = "auth_failed"
    await db_session.flush()
    await refresh_connection_gauge(factory)
    assert metric("volta_connector_connections", provider="fronius", status="active") == 1
    assert metric("volta_connector_connections", provider="fronius", status="auth_failed") == 1

    await db_session.delete(a)
    await db_session.flush()
    await refresh_connection_gauge(factory)
    assert metric("volta_connector_connections", provider="fronius", status="auth_failed") == 0


def test_metric_labels_never_carry_ids_or_secrets():
    for name in (
        "volta_connector_polls", "volta_connector_poll_seconds", "volta_connector_readings_published",
        "volta_connector_samples_skipped", "volta_connector_webhook_requests", "volta_connector_connections",
    ):
        collector = REGISTRY._names_to_collectors[name]  # noqa: SLF001 - test-only introspection
        assert set(collector._labelnames) <= {"provider", "outcome", "reason", "status"}, name  # noqa: SLF001


# --- per-token webhook rate limit -----------------------------------------------------------------------------------

def test_webhook_rate_limit_key_is_a_short_hash_not_the_token():
    token = "T" * 43
    request = types.SimpleNamespace(path_params={"token": token})
    key = webhook_token_key(request)
    assert key.startswith("webhook:") and token not in key and len(key) == len("webhook:") + 16
    assert key != webhook_token_key(types.SimpleNamespace(path_params={"token": "U" * 43}))


def test_webhook_has_both_the_per_ip_and_the_per_token_limit():
    limits = limiter._route_limits["app.connectors.router.webhook_push"]  # noqa: SLF001 - test-only introspection
    assert {lim.key_func for lim in limits} == {rate_limit_key, webhook_token_key}


async def test_one_token_over_its_limit_is_429_while_another_from_the_same_ip_works(client, geocoder, publisher):
    assert settings.CONNECTOR_WEBHOOK_RATE_LIMIT == "60/minute"
    headers_a, _ = await onboarded(client, "rl-a@example.com")
    headers_b, _ = await onboarded(client, "rl-b@example.com")
    token_a = await webhook_token(client, headers_a)
    token_b = await webhook_token(client, headers_b)
    push = {"timestamp": NOW.isoformat(), "solar_power_kw": 1, "home_load_power_kw": 1, "grid_import_power_kw": 0,
            "grid_export_power_kw": 0}

    codes = [(await client.post(f"/energy/connectors/webhook/{token_a}", json=push)).status_code for _ in range(61)]
    assert codes[:60] == [202] * 60 and codes[60] == 429
    assert (await client.post(f"/energy/connectors/webhook/{token_b}", json=push)).status_code == 202
