"""Energy data truth: coverage from tick intervals, 15-min demand, grid availability, stale snapshots,
empty homes, the daily range, battery profile maths and forward-only live publishing."""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from httpx import AsyncClient

from app.core.exceptions import AppError, EnergyNotFoundError
from app.modules.energy.daily_aggregate import (
    aggregate_records,
    covered_minutes_of,
    peak_demand_kw,
    tick_interval_hours,
)
from app.modules.energy.hourly_aggregate import aggregate_hours_records
from app.modules.energy.profile import battery_power_limit_kw, battery_usable_kwh
from app.modules.energy.schemas import TelemetryRecord
from app.modules.energy.service import (
    EnergyService,
    grid_available,
    stamp_onboarding_place,
    to_live,
)
from app.modules.energy.store import EnergyStore
from app.modules.energy.ws import SNAPSHOT_STALE_AFTER, telemetry_frame
from tests.onboarding_helpers import complete_hybrid_onboarding
from tests.test_energy import INGEST_HEADERS, _auth_headers, _tick

IST = ZoneInfo("Asia/Kolkata")
HOME = "home_truth"


def _record(ts: datetime, *, every_minutes: float = 1.0, **kw: Any) -> TelemetryRecord:
    """A tick whose interval energies describe `every_minutes` of operation (a logger's cadence)."""
    raw = _tick(ts, household_id=HOME, **kw)
    hours = every_minutes / 60.0
    raw["solar_energy_interval_kwh"] = raw["solar_power_kw"] * hours
    raw["home_consumption_interval_kwh"] = raw["home_load_power_kw"] * hours
    return TelemetryRecord.model_validate(raw)


async def _service(records: list[TelemetryRecord]) -> EnergyService:
    store = EnergyStore()
    for record in records:
        await store.put(record)
    return EnergyService(store)


# --- coverage from summed tick intervals ------------------------------------------------------------


def test_tick_interval_prefers_solar_then_load_then_one_minute():
    noon = datetime(2026, 11, 29, 12, 0, tzinfo=IST)
    assert tick_interval_hours(_record(noon, every_minutes=5)) == pytest.approx(5 / 60)
    night = _record(noon, every_minutes=5, solar_kw=0.0, charge_kw=0.0)
    assert tick_interval_hours(night) == pytest.approx(5 / 60)
    idle = night.model_copy(update={"home_load_power_kw": 0.0, "home_consumption_interval_kwh": 0.0})
    assert tick_interval_hours(idle) == pytest.approx(1 / 60)


def test_five_minute_logger_covers_the_whole_hour():
    start = datetime(2026, 11, 29, 9, 0, tzinfo=IST)
    rows = [_record(start + timedelta(minutes=5 * i), every_minutes=5) for i in range(12)]
    assert covered_minutes_of(rows) == 60
    hour = aggregate_hours_records(rows, datetime(2026, 11, 29, tzinfo=IST), datetime(2026, 11, 30, tzinfo=IST))[9]
    assert hour.covered_minutes == 60  # was 12 when distinct minutes were counted
    assert hour.totals.solar_generation_kwh == pytest.approx(3.0)  # 3 kW for one hour


def test_one_hertz_ticks_cover_their_seconds():
    start = datetime(2026, 11, 29, 9, 0, tzinfo=IST)
    rows = [_record(start + timedelta(seconds=i), every_minutes=1 / 60) for i in range(600)]
    assert covered_minutes_of(rows) == 10


async def test_daily_coverage_for_a_five_minute_logger_is_complete():
    midnight = datetime(2026, 11, 27, tzinfo=IST)
    rows = [_record(midnight + timedelta(minutes=5 * i), every_minutes=5) for i in range(288)]
    out = await (await _service(rows)).get_daily(HOME, day=date(2026, 11, 27), now=midnight + timedelta(days=2))
    assert out.covered_minutes == 1440
    assert out.coverage_ratio == 1.0 and out.is_partial is False


# --- peak demand ----------------------------------------------------------------------------------------


def test_peak_demand_is_the_highest_15_minute_average_not_a_spike():
    start = datetime(2026, 11, 29, 18, 0, tzinfo=IST)
    rows = [_record(start + timedelta(minutes=i), load_kw=1.0) for i in range(15)]
    rows[7] = _record(start + timedelta(minutes=7), load_kw=7.0)  # a one-minute kettle
    assert peak_demand_kw(rows) == pytest.approx((14 * 1.0 + 7.0) / 15)
    assert aggregate_records(rows).peak_load_kw == pytest.approx(1.4)


def test_peak_demand_picks_the_busiest_window():
    start = datetime(2026, 11, 29, 18, 0, tzinfo=IST)
    calm = [_record(start + timedelta(minutes=i), load_kw=1.0) for i in range(15)]
    busy = [_record(start + timedelta(minutes=15 + i), load_kw=2.5) for i in range(15)]
    assert peak_demand_kw(calm + busy) == pytest.approx(2.5)
    assert peak_demand_kw([]) == 0.0


# --- grid availability ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "available"),
    [
        ("available", True),
        ("importing", True),
        ("outage", False),
        ("OFF", False),
        ("disconnected", False),
        ("islanded", False),
        ("off_grid", False),
    ],
)
def test_grid_available(status: str, available: bool):
    assert grid_available(status) is available


def test_live_payload_carries_grid_available():
    tick = _record(datetime(2026, 11, 29, 12, 0, tzinfo=IST), grid_status="outage")
    assert to_live(tick).grid.available is False
    assert to_live(_record(datetime(2026, 11, 29, 12, 0, tzinfo=IST))).grid.available is True


# --- onboarding place keeps the zone ------------------------------------------------------------------


def test_stamp_onboarding_place_keeps_the_timezone():
    raw = _tick(datetime(2026, 11, 29, 12, 0, tzinfo=IST), household_id=HOME)
    raw["location"] = {"name": "Current location", "source": "browser-gps", "timezone": "Asia/Kolkata"}
    stamped = stamp_onboarding_place(TelemetryRecord.model_validate(raw), "Pune, India")
    location = (stamped.model_extra or {})["location"]
    assert location["name"] == "Pune, India" and location["source"] == "onboarding"
    assert location["timezone"] == "Asia/Kolkata"


# --- WebSocket snapshot staleness ---------------------------------------------------------------------


def test_snapshot_older_than_two_minutes_is_stale():
    at = datetime(2026, 11, 29, 12, 0, tzinfo=IST)
    tick = _record(at)
    fresh = telemetry_frame(tick, snapshot=True, now=at + timedelta(seconds=30))
    old = telemetry_frame(tick, snapshot=True, now=at + SNAPSHOT_STALE_AFTER + timedelta(seconds=1))
    pushed = telemetry_frame(tick, now=at + timedelta(hours=3))
    assert (fresh["snapshot"], fresh["stale"]) == (True, False)
    assert (old["snapshot"], old["stale"]) == (True, True)
    assert (pushed["snapshot"], pushed["stale"]) == (False, False)
    assert old["live"]["grid"]["available"] is True


# --- homes without telemetry --------------------------------------------------------------------------


async def test_empty_home_gets_zero_summaries_only_when_asked():
    service = EnergyService(EnergyStore())
    now = datetime(2026, 11, 29, 6, 30, tzinfo=timezone.utc)  # 12:00 IST
    with pytest.raises(EnergyNotFoundError):
        await service.get_daily(HOME, now=now)  # internal callers (assistant) keep "no data" as None
    daily = await service.get_daily(HOME, now=now, empty_if_no_data=True)
    assert daily.has_data is False and daily.reading_count == 0
    assert daily.timezone == "Asia/Kolkata" and daily.date == date(2026, 11, 29)
    assert daily.solar_generation_kwh == 0.0 and daily.estimated_savings is None
    hourly = await service.get_hourly(HOME, now=now, empty_if_no_data=True)
    assert hourly.has_data is False and len(hourly.buckets) == 24
    assert all(bucket.reading_count == 0 for bucket in hourly.buckets)


async def test_empty_home_uses_the_onboarding_zone_when_present():
    service = EnergyService(EnergyStore())
    system = SimpleNamespace(timezone="Asia/Dubai", system_type="Hybrid", grid_config=None)
    out = await service.get_daily(HOME, system=system, empty_if_no_data=True)  # type: ignore[arg-type]
    assert out.timezone == "Asia/Dubai"


async def test_api_returns_waiting_state_for_a_new_home(client: AsyncClient):
    headers = await _auth_headers(client, email="truth-empty@example.com")
    await complete_hybrid_onboarding(client, headers)
    daily = await client.get("/energy/me/daily", headers=headers)
    assert daily.status_code == 200
    assert daily.json()["has_data"] is False and daily.json()["timezone"] == "Asia/Kolkata"
    hourly = await client.get("/energy/me/hourly", headers=headers)
    assert hourly.status_code == 200 and hourly.json()["has_data"] is False
    week = await client.get(
        "/energy/me/daily-range", params={"from": "2026-11-23", "to": "2026-11-29"}, headers=headers
    )
    assert week.status_code == 200
    assert week.json()["has_data"] is False and len(week.json()["days"]) == 7


# --- daily range --------------------------------------------------------------------------------------


async def test_daily_range_returns_one_summary_per_day_oldest_first():
    rows = [
        _record(datetime(2026, 11, 27, 12, 0, tzinfo=IST), solar_kw=2.0),
        _record(datetime(2026, 11, 29, 12, 0, tzinfo=IST), solar_kw=4.0),
    ]
    service = await _service(rows)
    out = await service.get_daily_range(
        HOME, date(2026, 11, 27), date(2026, 11, 29), now=datetime(2026, 11, 30, tzinfo=IST)
    )
    assert [day.date for day in out.days] == [date(2026, 11, 27), date(2026, 11, 28), date(2026, 11, 29)]
    assert [day.reading_count for day in out.days] == [1, 0, 1]
    assert out.days[2].solar_generation_kwh == pytest.approx(4.0 / 60, abs=1e-6)
    assert out.has_data is True and out.timezone == "Asia/Kolkata"
    single = await service.get_daily(HOME, day=date(2026, 11, 27), now=datetime(2026, 11, 30, tzinfo=IST))
    assert out.days[0].model_dump() == single.model_dump()


async def test_daily_range_rejects_reversed_and_long_ranges():
    service = EnergyService(EnergyStore())
    with pytest.raises(AppError):
        await service.get_daily_range(HOME, date(2026, 11, 29), date(2026, 11, 28))
    with pytest.raises(AppError):
        await service.get_daily_range(HOME, date(2026, 10, 1), date(2026, 11, 1))  # 32 days


async def test_daily_range_api_is_scoped_to_the_callers_home(client: AsyncClient):
    headers = await _auth_headers(client, email="truth-range@example.com")
    home = await complete_hybrid_onboarding(client, headers)
    tick = _tick(datetime(2026, 11, 28, 12, 0, tzinfo=IST), household_id=home)
    assert (await client.post("/energy/ingest", json=tick, headers=INGEST_HEADERS)).status_code == 202
    ok = await client.get(
        "/energy/me/daily-range", params={"from": "2026-11-27", "to": "2026-11-29"}, headers=headers
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["household_id"] == home and body["has_data"] is True
    assert [day["reading_count"] for day in body["days"]] == [0, 1, 0]
    bad = await client.get(
        "/energy/me/daily-range", params={"from": "2026-11-29", "to": "2026-11-27"}, headers=headers
    )
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "invalid_date_range"
    stranger = await _auth_headers(client, email="truth-stranger@example.com")
    leaked = await client.get(
        "/energy/me/daily-range",
        params={"from": "2026-11-27", "to": "2026-11-29", "household_id": home},
        headers=stranger,
    )
    assert leaked.status_code == 404


# --- battery profile maths ------------------------------------------------------------------------------


def test_battery_usable_is_dod_not_minus_reserve():
    assert battery_usable_kwh(10.0) == 9.5
    assert battery_usable_kwh(10.0, 9.0) == 9.0  # onboarding figure wins when plausible
    assert battery_usable_kwh(10.0, 12.0) == 9.5  # more than nameplate is ignored
    assert battery_usable_kwh(0.0, 5.0) == 0.0


def test_battery_power_limit_is_inverter_or_one_c():
    assert battery_power_limit_kw(5.0, 10.0) == 5.0
    assert battery_power_limit_kw(8.0, 5.0) == 5.0
    assert battery_power_limit_kw(5.0, 0.0) == 0.0


# --- live publishing only moves forward -------------------------------------------------------------


REDIS_URL = os.environ.get("TEST_REDIS_URL", "")


@pytest.mark.skipif(not REDIS_URL, reason="TEST_REDIS_URL is not set")
async def test_older_tick_is_not_published_live():
    from redis.asyncio import from_url

    from app.modules.energy.redis_live import RedisLiveStore

    client = from_url(REDIS_URL, encoding="utf-8", decode_responses=True)
    await client.flushdb()
    store = RedisLiveStore(client)
    try:
        noon = datetime(2026, 11, 29, 12, 0, tzinfo=IST)
        pubsub = client.pubsub()
        await pubsub.subscribe(store.channel(HOME))
        await pubsub.get_message(timeout=1.0)  # subscribe confirmation
        assert await store.set_and_publish(_record(noon, soc=60.0)) is True
        assert await store.set_and_publish(_record(noon - timedelta(hours=2), soc=10.0)) is False
        latest = await store.get_latest(HOME)
        assert latest is not None and latest.battery_soc_percent == 60.0
        messages = []
        for _ in range(3):
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.5)
            if message:
                messages.append(message)
        assert len(messages) == 1
        assert await store.set_and_publish(_record(noon + timedelta(seconds=1), soc=61.0)) is True
        latest = await store.get_latest(HOME)
        assert latest is not None and latest.battery_soc_percent == 61.0
        await pubsub.aclose()
    finally:
        await client.flushdb()
        await client.aclose()
