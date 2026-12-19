"""Connector worker, one cycle at a time: claim due rows, poll a fake adapter, publish to a fake broker, record
the outcome (counter state, capabilities, backoff, auth_failed). SQLite, so the lease (not SKIP LOCKED) is exercised."""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import pytest

from app.connectors.contracts import AdapterError, PartialReading
from app.connectors.models import HomeDataConnection
from app.connectors.secrets import encrypt_credentials
from app.modules.energy.schemas import TelemetryRecord
from app.workers.connectors import MAX_BACKOFF_S, backoff_seconds, run_cycle
from tests.assistant_helpers import auth_headers
from tests.onboarding_helpers import complete_hybrid_onboarding

NOW = datetime(2026, 12, 19, 5, 0, tzinfo=timezone.utc)
CREDS = {"host": "192.168.1.50"}


class FakeAdapter:
    provider = "fronius"
    min_poll_interval_s = 60

    def __init__(self, *, readings=None, error: AdapterError | None = None) -> None:
        self.readings = readings or []
        self.error = error
        self.calls: list[dict] = []

    async def fetch_latest(self, credentials):
        self.calls.append(credentials)
        if self.error is not None:
            raise self.error
        return self.readings


class FakePublisher:
    def __init__(self, fail: bool = False) -> None:
        self.payloads: list[dict] = []
        self.fail = fail

    async def publish(self, payload):
        if self.fail:
            raise ConnectionError("down")
        self.payloads.append(payload)


def reading(ts: datetime, solar=2.0, load=1.0) -> PartialReading:
    return PartialReading(
        timestamp=ts, solar_power_kw=solar, home_load_power_kw=load, grid_import_power_kw=0.0,
        grid_export_power_kw=max(0.0, solar - load - 0.5), battery_charge_power_kw=0.5, battery_discharge_power_kw=0.0,
        battery_soc_percent=60, solar_energy_total_kwh=1000.0,
    )


@pytest.fixture
def factory(db_session):
    @asynccontextmanager
    async def scope():
        yield db_session

    return scope


async def connected_home(client, db_session, email: str, **row) -> HomeDataConnection:
    headers = await auth_headers(client, email)
    hid = await complete_hybrid_onboarding(client, headers)
    conn = HomeDataConnection(
        household_id=hid, provider="fronius", status=row.pop("status", "active"),
        encrypted_credentials=encrypt_credentials(CREDS, household_id=hid),
        poll_interval_s=60, next_attempt_at=row.pop("next_attempt_at", NOW - timedelta(seconds=1)), **row,
    )
    db_session.add(conn)
    await db_session.flush()
    return conn


async def test_success_publishes_and_saves_counter_state(client, db_session, factory):
    conn = await connected_home(client, db_session, "w-ok@example.com")
    adapter = FakeAdapter(readings=[reading(NOW - timedelta(minutes=1))])
    pub = FakePublisher()
    result = await run_cycle(session_factory=factory, adapters=lambda p: adapter, publisher=pub, now=NOW)
    assert (result.claimed, result.succeeded, result.published) == (1, 1, 1)
    assert adapter.calls == [CREDS], "credentials decrypted for the adapter"
    record = TelemetryRecord.model_validate(pub.payloads[0])
    assert record.household_id == conn.household_id and record.data_source == "fronius"
    await db_session.refresh(conn)
    assert conn.status == "active" and conn.consecutive_failures == 0
    assert conn.counter_state["last_counters"]["solar"] == 1000.0
    assert conn.capabilities["battery_soc"] is True
    assert conn.last_success_at is not None and conn.last_attempt_at is not None
    assert conn.next_attempt_at.replace(tzinfo=timezone.utc) == NOW + timedelta(seconds=60)

    # Not due yet: nothing claimed. Due again: the next reading uses the saved state (counter diff).
    assert (await run_cycle(session_factory=factory, adapters=lambda p: adapter, publisher=pub, now=NOW)).claimed == 0
    later = NOW + timedelta(seconds=61)
    nxt = reading(NOW)
    nxt.solar_energy_total_kwh = 1000.03
    adapter.readings = [nxt]
    await run_cycle(session_factory=factory, adapters=lambda p: adapter, publisher=pub, now=later)
    assert pub.payloads[1]["solar_energy_interval_kwh"] == pytest.approx(0.03)


async def test_auth_failure_stops_polling(client, db_session, factory):
    conn = await connected_home(client, db_session, "w-auth@example.com")
    adapter = FakeAdapter(error=AdapterError("Fronius rejected the credentials", retryable=False, auth=True))
    await run_cycle(session_factory=factory, adapters=lambda p: adapter, publisher=FakePublisher(), now=NOW)
    await db_session.refresh(conn)
    assert conn.status == "auth_failed" and conn.next_attempt_at is None and conn.consecutive_failures == 1
    assert conn.last_error == "Fronius rejected the credentials"
    result = await run_cycle(
        session_factory=factory, adapters=lambda p: adapter, publisher=FakePublisher(), now=NOW + timedelta(days=1)
    )
    assert result.claimed == 0 and len(adapter.calls) == 1


async def test_retryable_failure_backs_off_exponentially(client, db_session, factory):
    conn = await connected_home(client, db_session, "w-retry@example.com")
    adapter = FakeAdapter(error=AdapterError("Fronius did not answer in time", retryable=True))
    now = NOW
    delays = []
    for _ in range(3):
        await run_cycle(session_factory=factory, adapters=lambda p: adapter, publisher=FakePublisher(), now=now)
        await db_session.refresh(conn)
        nxt = conn.next_attempt_at.replace(tzinfo=timezone.utc)
        delays.append((nxt - now).total_seconds())
        now = nxt
    assert delays == [120, 240, 480]
    assert conn.status == "error" and conn.consecutive_failures == 3

    adapter.error = None
    adapter.readings = [reading(now)]
    await run_cycle(session_factory=factory, adapters=lambda p: adapter, publisher=FakePublisher(), now=now)
    await db_session.refresh(conn)
    assert conn.status == "active" and conn.consecutive_failures == 0 and conn.last_error is None


async def test_publish_failure_keeps_old_state(client, db_session, factory):
    conn = await connected_home(client, db_session, "w-pub@example.com")
    adapter = FakeAdapter(readings=[reading(NOW)])
    result = await run_cycle(session_factory=factory, adapters=lambda p: adapter, publisher=FakePublisher(fail=True), now=NOW)
    assert result.failed == 1
    await db_session.refresh(conn)
    assert conn.counter_state is None and conn.status == "error"


async def test_undecryptable_credentials_become_auth_failed(client, db_session, factory):
    conn = await connected_home(client, db_session, "w-key@example.com")
    conn.encrypted_credentials = encrypt_credentials(CREDS, household_id="home_someone_else")
    await db_session.flush()
    adapter = FakeAdapter(readings=[reading(NOW)])
    await run_cycle(session_factory=factory, adapters=lambda p: adapter, publisher=FakePublisher(), now=NOW)
    await db_session.refresh(conn)
    assert conn.status == "auth_failed" and adapter.calls == []


async def test_only_due_polled_live_rows_are_claimed(client, db_session, factory):
    await connected_home(client, db_session, "w-paused@example.com", status="paused")
    await connected_home(client, db_session, "w-future@example.com", next_attempt_at=NOW + timedelta(minutes=5))
    headers = await auth_headers(client, "w-hook@example.com")
    hid = await complete_hybrid_onboarding(client, headers)
    db_session.add(HomeDataConnection(household_id=hid, provider="webhook", webhook_token_hash="a" * 64, next_attempt_at=NOW))
    await db_session.flush()
    adapter = FakeAdapter(readings=[reading(NOW)])
    result = await run_cycle(session_factory=factory, adapters=lambda p: adapter, publisher=FakePublisher(), now=NOW)
    assert result.claimed == 0 and adapter.calls == []


async def test_concurrency_is_bounded(client, db_session, factory):
    for i in range(3):
        await connected_home(client, db_session, f"w-many{i}@example.com")
    in_flight = 0
    peak = 0

    class Slow(FakeAdapter):
        async def fetch_latest(self, credentials):
            nonlocal in_flight, peak
            import asyncio

            in_flight += 1
            peak = max(peak, in_flight)
            await asyncio.sleep(0.01)
            in_flight -= 1
            return [reading(NOW)]

    result = await run_cycle(session_factory=factory, adapters=lambda p: Slow(), publisher=FakePublisher(), now=NOW, max_concurrency=1)
    assert result.succeeded == 3 and peak == 1


def test_backoff_caps():
    assert backoff_seconds(600, 1) == 1200
    assert backoff_seconds(600, 10) == MAX_BACKOFF_S
    assert backoff_seconds(60, 1, retryable=False) == MAX_BACKOFF_S
