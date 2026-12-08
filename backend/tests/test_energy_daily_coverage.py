"""Daily summary: IST day boundaries, coverage / partial flags, honest savings state."""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from app.modules.energy.daily_aggregate import (
    aggregate_records,
    aggregate_timescale,
    coverage_ratio,
    expected_minutes,
    is_partial,
)
from app.modules.energy.schemas import TelemetryRecord
from app.modules.energy.service import EnergyService
from app.modules.energy.store import EnergyStore
from tests.test_energy import _tick

IST = ZoneInfo("Asia/Kolkata")
HOME = "home_cov"


def _record(ts: datetime, solar_kw: float = 3.0, **kw: Any) -> TelemetryRecord:
    return TelemetryRecord.model_validate(_tick(ts, household_id=HOME, solar_kw=solar_kw, **kw))


async def _service(records: list[TelemetryRecord]) -> EnergyService:
    store = EnergyStore()
    for record in records:
        await store.put(record)
    return EnergyService(store)


def _minutes(start: datetime, count: int, step: int = 1) -> list[datetime]:
    return [start + timedelta(minutes=i * step) for i in range(count)]


# --- pure helpers ---------------------------------------------------------


def test_expected_minutes_past_today_future():
    start = datetime(2026, 11, 29, tzinfo=IST)
    end = start + timedelta(days=1)
    assert expected_minutes(start, end, end + timedelta(hours=5)) == 1440
    assert expected_minutes(start, end, start + timedelta(hours=12, minutes=30)) == 750
    assert expected_minutes(start, end, start - timedelta(minutes=1)) == 0


def test_coverage_and_partial():
    assert coverage_ratio(720, 1440) == 0.5
    assert coverage_ratio(2000, 1440) == 1.0
    assert coverage_ratio(0, 0) is None
    assert is_partial(10, 0.5) is True
    assert is_partial(10, 0.95) is False
    assert is_partial(0, 0.0) is False  # no data is "no data", not partial
    assert is_partial(10, None) is False


def test_aggregate_records_sums_tick_intervals_and_energy():
    base = datetime(2026, 11, 29, 10, 0, tzinfo=IST)
    # Four ticks, each reporting one minute of energy: coverage is what the ticks account for.
    stamps = [base, base + timedelta(seconds=20), base + timedelta(seconds=40), base + timedelta(minutes=1)]
    agg = aggregate_records([_record(ts, solar_kw=6.0, load_kw=2.5) for ts in stamps])
    assert agg.reading_count == 4
    assert agg.covered_minutes == 4
    assert agg.first_at == base and agg.last_at == stamps[-1]
    assert agg.peak_load_kw == 2.5
    assert agg.totals.solar_generation_kwh == pytest.approx(4 * 6.0 / 60.0)


def test_aggregate_records_empty():
    agg = aggregate_records([])
    assert (agg.reading_count, agg.covered_minutes, agg.first_at, agg.peak_load_kw) == (0, 0, None, 0.0)
    assert agg.totals.solar_generation_kwh == 0.0


async def test_aggregate_timescale_maps_sql_row_into_household_zone():
    first = datetime(2026, 11, 28, 6, 5, tzinfo=timezone.utc)
    row = {
        "reading_count": 30011,
        "covered_minutes": 539,
        "first_at": first,
        "last_at": first + timedelta(hours=12),
        "peak_load_kw": 3.5,
        "solar": 4.745339,
        "home": 3.608596,
        "imported": 0,
        "exported": 0,
        "charge": 1.2,
        "discharge": 0.4,
    }
    seen: dict[str, Any] = {}

    class _Session:
        async def execute(self, stmt, params):
            seen.update(params)
            return SimpleNamespace(mappings=lambda: SimpleNamespace(one=lambda: row))

    @asynccontextmanager
    async def sessions():
        yield _Session()

    start = datetime(2026, 11, 28, tzinfo=IST)
    agg = await aggregate_timescale(sessions, HOME, start, start + timedelta(days=1))  # type: ignore[arg-type]
    assert seen == {"household_id": HOME, "start": start, "end": start + timedelta(days=1)}
    assert agg.reading_count == 30011 and agg.covered_minutes == 539
    assert agg.first_at is not None and agg.first_at.utcoffset() == timedelta(hours=5, minutes=30)
    assert agg.first_at.hour == 11 and agg.first_at.minute == 35
    assert agg.totals.solar_generation_kwh == 4.745339
    assert agg.totals.battery_discharge_kwh == 0.4


# --- service --------------------------------------------------------------


async def test_full_past_day_is_complete():
    day_start = datetime(2026, 11, 27, tzinfo=IST)
    records = [_record(ts) for ts in _minutes(day_start, 1440)]
    service = await _service(records)
    out = await service.get_daily(HOME, day=date(2026, 11, 27), now=day_start + timedelta(days=2))
    assert out.timezone == "Asia/Kolkata"
    assert out.reading_count == 1440
    assert out.covered_minutes == 1440 and out.expected_minutes == 1440
    assert out.coverage_ratio == 1.0 and out.is_partial is False
    assert out.solar_generation_kwh == pytest.approx(1440 * 3.0 / 60.0)


async def test_home_created_mid_day_is_partial():
    """Home created at 11:35 IST: ~12.4 h of data on a 24 h day."""
    start = datetime(2026, 11, 28, 11, 35, tzinfo=IST)
    records = [_record(ts) for ts in _minutes(start, 745)]
    service = await _service(records)
    out = await service.get_daily(HOME, day=date(2026, 11, 28), now=datetime(2026, 11, 29, 19, 0, tzinfo=IST))
    assert out.reading_count == 745
    assert out.expected_minutes == 1440
    assert out.coverage_ratio == pytest.approx(745 / 1440, abs=1e-4)
    assert out.is_partial is True
    assert out.period_start == start


async def test_today_coverage_uses_elapsed_minutes_and_flags_outage_gap():
    midnight = datetime(2026, 11, 29, tzinfo=IST)
    now = midnight + timedelta(hours=10)
    # Data for the whole morning: complete so far.
    full = await _service([_record(ts) for ts in _minutes(midnight, 600)])
    out = await full.get_daily(HOME, day=date(2026, 11, 29), now=now)
    assert out.expected_minutes == 600 and out.is_partial is False
    # Same morning with a 4 h ingest outage: partial.
    gap = [ts for ts in _minutes(midnight, 600) if not (120 <= (ts - midnight).seconds // 60 < 360)]
    outage = await _service([_record(ts) for ts in gap])
    out = await outage.get_daily(HOME, day=date(2026, 11, 29), now=now)
    assert out.covered_minutes == 360
    assert out.coverage_ratio == 0.6 and out.is_partial is True


async def test_day_before_home_existed_has_no_data_and_no_savings():
    records = [_record(ts) for ts in _minutes(datetime(2026, 11, 28, 12, 0, tzinfo=IST), 10)]
    service = await _service(records)
    system = SimpleNamespace(system_type="Hybrid", grid_config=None)
    out = await service.get_daily(HOME, day=date(2026, 11, 25), system=system)  # type: ignore[arg-type]
    assert out.reading_count == 0 and out.covered_minutes == 0
    assert out.is_partial is False
    assert out.solar_generation_kwh == 0.0
    assert out.estimated_savings is None
    assert out.savings_unavailable_reason == "no_data"


async def test_future_day_has_no_expected_minutes():
    records = [_record(datetime(2026, 11, 29, 9, 0, tzinfo=IST))]
    service = await _service(records)
    out = await service.get_daily(
        HOME, day=date(2026, 11, 30), now=datetime(2026, 11, 29, 19, 0, tzinfo=IST)
    )
    assert out.expected_minutes == 0 and out.coverage_ratio is None and out.is_partial is False


async def test_utc_serialised_ticks_are_bucketed_by_ist_calendar_day():
    """A tick at 2026-11-28T20:00Z is 01:30 IST on the 29th, not the 28th."""
    utc_late = datetime(2026, 11, 28, 20, 0, tzinfo=timezone.utc)
    utc_day = datetime(2026, 11, 28, 6, 0, tzinfo=timezone.utc)  # 11:30 IST on the 28th
    service = await _service([_record(utc_day), _record(utc_late, solar_kw=0.6)])
    day28 = await service.get_daily(HOME, day=date(2026, 11, 28))
    day29 = await service.get_daily(HOME, day=date(2026, 11, 29))
    assert day28.reading_count == 1 and day29.reading_count == 1
    assert day29.solar_generation_kwh == pytest.approx(0.6 / 60.0)
    assert day29.timezone == "Asia/Kolkata"
    # Default day is the latest tick's IST date.
    assert (await service.get_daily(HOME)).date == date(2026, 11, 29)


async def test_off_grid_home_reports_reason_instead_of_savings():
    service = await _service([_record(datetime(2026, 11, 29, 9, 0, tzinfo=IST))])
    system = SimpleNamespace(system_type="Off-grid", grid_config=None)
    out = await service.get_daily(HOME, day=date(2026, 11, 29), system=system)  # type: ignore[arg-type]
    assert out.estimated_savings is None
    assert out.savings_unavailable_reason == "off_grid"


async def test_grid_home_without_rates_reports_no_tariff():
    service = await _service([_record(datetime(2026, 11, 29, 9, 0, tzinfo=IST))])
    out = await service.get_daily(HOME, day=date(2026, 11, 29), system=None)
    assert out.savings_unavailable_reason == "no_tariff"


async def test_timescale_without_session_factory_falls_back_to_fetch_range():
    rows = [_record(ts) for ts in _minutes(datetime(2026, 11, 29, 8, 0, tzinfo=IST), 30)]
    calls: list[tuple[datetime, datetime]] = []

    class _FakeTimescale:
        async def get_latest(self, household_id: str):
            return rows[-1]

        async def fetch_range(self, household_id: str, start: datetime, end: datetime):
            calls.append((start, end))
            return [row for row in rows if start <= row.timestamp < end]

    service = EnergyService(EnergyStore(), timescale=_FakeTimescale())  # type: ignore[arg-type]
    out = await service.get_daily(HOME, day=date(2026, 11, 29))
    assert out.reading_count == 30 and out.covered_minutes == 30
    assert calls == [(datetime(2026, 11, 29, tzinfo=IST), datetime(2026, 11, 30, tzinfo=IST))]


# --- opt-in: the daily SQL (interval coverage, 15-min peak demand) against TimescaleDB -------------------------


@pytest.mark.skipif(not __import__("os").environ.get("TEST_TIMESCALE_URL"), reason="TEST_TIMESCALE_URL is not set")
async def test_daily_sql_matches_record_aggregation_on_timescale():
    import os
    import uuid

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.energy.daily_aggregate import aggregate_records, aggregate_timescale
    from app.modules.energy.timescale_store import TimescaleTelemetryStore
    from tests.test_energy_hourly_aggregate import _fixture_day

    ist = ZoneInfo("Asia/Kolkata")
    household = f"dy-{uuid.uuid4().hex[:10]}"
    records = [r.model_copy(update={"household_id": household}) for r in _fixture_day()]
    engine = create_async_engine(os.environ["TEST_TIMESCALE_URL"], pool_pre_ping=True)
    store = TimescaleTelemetryStore(engine=engine)
    await store.connect()
    await store.ensure_schema()
    try:
        for record in records:
            await store.upsert(record)
        start = datetime(2026, 11, 29, tzinfo=ist)
        end = start + timedelta(days=1)
        sql = await aggregate_timescale(store._sessions, household, start, end)  # type: ignore[arg-type]
        py = aggregate_records([r for r in records if start <= r.timestamp < end])
        assert sql.reading_count == py.reading_count
        assert sql.covered_minutes == py.covered_minutes
        assert sql.peak_load_kw == pytest.approx(py.peak_load_kw, abs=1e-6)
        assert sql.totals == py.totals
        assert sql.first_at == py.first_at and sql.last_at == py.last_at
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM telemetry_ticks WHERE household_id = :h"), {"h": household})
        await store.close()
