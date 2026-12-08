"""
Hourly summary: SQL / record hour-bucket aggregation, parity with the old payload-walking path.

The Timescale SQL parity test is opt-in, like the other database tests:

    TEST_TIMESCALE_URL=postgresql+asyncpg://volta:volta@127.0.0.1:5433/<scratch db> pytest tests/test_energy_hourly_aggregate.py
"""
from __future__ import annotations

import os
import random
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from app.modules.energy.hourly_aggregate import (
    aggregate_hours_records,
    aggregate_hours_timescale,
    bucket_count,
)
from app.modules.energy.schemas import TelemetryRecord
from app.modules.energy.service import EnergyService
from app.modules.energy.store import EnergyStore
from tests.test_energy import _tick

IST = ZoneInfo("Asia/Kolkata")
HOME = "home_hourly"
TIMESCALE_URL = os.environ.get("TEST_TIMESCALE_URL", "")


def _record(ts: datetime, household_id: str = HOME, **kw: Any) -> TelemetryRecord:
    return TelemetryRecord.model_validate(_tick(ts, household_id=household_id, **kw))


async def _service(records: list[TelemetryRecord]) -> EnergyService:
    store = EnergyStore(maxlen=100_000)  # the default ring buffer would trim the fixture
    for record in records:
        await store.put(record)
    return EnergyService(store)


def _legacy_hourly(records: list[TelemetryRecord], target: date, tz) -> list[dict[str, Any]]:
    """Verbatim bucketing + summing of the pre-SQL `get_hourly` (payload walk)."""
    start = datetime(target.year, target.month, target.day, tzinfo=tz)
    end = start + timedelta(days=1)
    rows = [row for row in records if start <= row.timestamp < end]
    buckets: dict[datetime, list[TelemetryRecord]] = {}
    for row in rows:
        local = row.timestamp.astimezone(tz)
        buckets.setdefault(local.replace(minute=0, second=0, microsecond=0), []).append(row)
    out: list[dict[str, Any]] = []
    cursor = start
    for _ in range(24):
        group = buckets.get(cursor, [])
        solar = home = imported = exported = charge = discharge = 0.0
        for row in group:
            solar += row.solar_energy_interval_kwh
            home += row.home_consumption_interval_kwh
            imported += row.grid_import_interval_kwh
            exported += row.grid_export_interval_kwh
            charge += row.battery_charge_interval_kwh
            discharge += row.battery_discharge_interval_kwh
        out.append(
            {
                "hour_start": cursor,
                "reading_count": len(group),
                "solar_generation_kwh": round(solar, 6),
                "home_consumption_kwh": round(home, 6),
                "grid_import_kwh": round(imported, 6),
                "grid_export_kwh": round(exported, 6),
                "battery_charge_kwh": round(charge, 6),
                "battery_discharge_kwh": round(discharge, 6),
            }
        )
        cursor += timedelta(hours=1)
    return out


def _fixture_day(seed: int = 7) -> list[TelemetryRecord]:
    """Irregular ticks over 28th-30th IST: jitter, gaps, empty hours, edge-of-hour stamps, varied flows."""
    rng = random.Random(seed)
    records: list[TelemetryRecord] = []
    cursor = datetime(2026, 11, 28, 22, 0, tzinfo=IST)
    stop = datetime(2026, 11, 30, 2, 0, tzinfo=IST)
    while cursor < stop:
        hour = cursor.hour
        if not (3 <= hour < 5):  # an ingest outage leaves two empty hours
            importing = rng.random() < 0.5
            charging = rng.random() < 0.5
            records.append(
                _record(
                    cursor,
                    solar_kw=round(rng.uniform(0, 5.5), 3) if 6 <= hour < 18 else 0.0,
                    load_kw=round(rng.uniform(0.3, 3.2), 3),
                    charge_kw=round(rng.uniform(0, 1.8), 3) if charging else 0.0,
                    discharge_kw=0.0 if charging else round(rng.uniform(0, 1.2), 3),
                    import_kw=round(rng.uniform(0, 2.0), 3) if importing else 0.0,
                    export_kw=0.0 if importing else round(rng.uniform(0, 1.0), 3),
                )
            )
        cursor += timedelta(seconds=rng.choice([7, 13, 29, 60, 61]))
    # Exactly on the boundaries: first instant of the day, last bucket edge, next midnight (excluded).
    for ts in (
        datetime(2026, 11, 29, 0, 0, tzinfo=IST),
        datetime(2026, 11, 29, 13, 0, tzinfo=IST),
        datetime(2026, 11, 29, 23, 59, 59, 999999, tzinfo=IST),
        datetime(2026, 11, 30, 0, 0, tzinfo=IST),
    ):
        records.append(_record(ts, solar_kw=1.234, load_kw=0.777))
    return records


def _bucket_view(bucket) -> dict[str, Any]:
    return {key: getattr(bucket, key) for key in _legacy_hourly([], date(2026, 1, 1), IST)[0]}


# --- parity ---------------------------------------------------------------


async def test_new_hourly_matches_legacy_payload_walk_exactly():
    records = _fixture_day()
    service = await _service(records)
    out = await service.get_hourly(HOME, day=date(2026, 11, 29))
    legacy = _legacy_hourly(records, date(2026, 11, 29), IST)
    assert [_bucket_view(b) for b in out.buckets] == legacy
    assert out.timezone == "Asia/Kolkata" and len(out.buckets) == 24
    assert out.buckets[3].reading_count == 0 and out.buckets[4].reading_count == 0
    assert out.reading_count == sum(row["reading_count"] for row in legacy)
    assert out.reading_count > 2000


async def test_parity_holds_for_utc_serialised_ticks():
    """Producers may send "Z" stamps; buckets still follow IST hours (half-hour offset)."""
    records = [
        _record(ts.astimezone(timezone.utc), solar_kw=2.0)
        for ts in (datetime(2026, 11, 29, h, m, tzinfo=IST) for h in range(24) for m in (0, 29, 31, 59))
    ]
    service = await _service(records)
    out = await service.get_hourly(HOME, day=date(2026, 11, 29))
    assert [_bucket_view(b) for b in out.buckets] == _legacy_hourly(records, date(2026, 11, 29), IST)
    assert all(b.reading_count == 4 for b in out.buckets)
    assert out.buckets[0].hour_start == datetime(2026, 11, 29, tzinfo=IST)


# --- coverage + shape -------------------------------------------------------


async def test_coverage_fields_per_bucket_and_day():
    midnight = datetime(2026, 11, 29, tzinfo=IST)
    # 10:00-10:29 every 20 s, each tick reporting 20 s of energy (30 minutes covered, 90 ticks); nothing else.
    stamps = [midnight + timedelta(hours=10, seconds=20 * i) for i in range(90)]
    twenty_s = 20 / 3600

    def _twenty_second_tick(ts: datetime) -> TelemetryRecord:
        tick = _record(ts)
        return tick.model_copy(
            update={
                "solar_energy_interval_kwh": tick.solar_power_kw * twenty_s,
                "home_consumption_interval_kwh": tick.home_load_power_kw * twenty_s,
            }
        )

    service = await _service([_twenty_second_tick(ts) for ts in stamps])
    now = midnight + timedelta(hours=10, minutes=45)
    out = await service.get_hourly(HOME, day=date(2026, 11, 29), now=now)
    ten = out.buckets[10]
    assert (ten.reading_count, ten.covered_minutes, ten.expected_minutes) == (90, 30, 45)
    assert ten.coverage_ratio == pytest.approx(30 / 45, abs=1e-4)
    nine = out.buckets[9]
    assert (nine.reading_count, nine.covered_minutes, nine.expected_minutes, nine.coverage_ratio) == (0, 0, 60, 0.0)
    eleven = out.buckets[11]
    assert eleven.expected_minutes == 0 and eleven.coverage_ratio is None
    assert out.reading_count == 90 and out.covered_minutes == 30


async def test_default_day_is_latest_tick_in_household_zone():
    late = datetime(2026, 11, 28, 20, 0, tzinfo=timezone.utc)  # 01:30 IST on the 29th
    service = await _service([_record(late)])
    out = await service.get_hourly(HOME)
    assert out.date == date(2026, 11, 29)
    assert out.buckets[1].reading_count == 1


async def test_timescale_without_session_factory_uses_fetch_range():
    rows = [_record(datetime(2026, 11, 29, 8, 0, tzinfo=IST) + timedelta(minutes=i)) for i in range(90)]
    calls: list[tuple[datetime, datetime]] = []

    class _FakeTimescale:
        async def get_latest(self, household_id: str):
            return rows[-1]

        async def fetch_range(self, household_id: str, start: datetime, end: datetime):
            calls.append((start, end))
            return [row for row in rows if start <= row.timestamp < end]

    service = EnergyService(EnergyStore(), timescale=_FakeTimescale())  # type: ignore[arg-type]
    out = await service.get_hourly(HOME, day=date(2026, 11, 29))
    assert (out.buckets[8].reading_count, out.buckets[9].reading_count) == (60, 30)
    assert calls == [(datetime(2026, 11, 29, tzinfo=IST), datetime(2026, 11, 30, tzinfo=IST))]


# --- SQL row mapping --------------------------------------------------------


def _fake_sessions(rows: list[dict[str, Any]], seen: dict[str, Any]):
    class _Session:
        async def execute(self, stmt, params):
            seen.update(params)
            seen["sql"] = str(stmt)
            return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: rows))

    @asynccontextmanager
    async def sessions():
        yield _Session()

    return sessions


async def test_sql_rows_fill_buckets_and_empty_hours_are_zero():
    row = {
        "bucket": 13,
        "reading_count": 3600,
        "covered_minutes": 60,
        "solar": 4.1234564,
        "home": 1.5,
        "imported": 0,
        "exported": 0.25,
        "charge": 1.0,
        "discharge": None,
    }
    stray = dict(row, bucket=24)  # outside the day: ignored
    seen: dict[str, Any] = {}
    start = datetime(2026, 11, 29, tzinfo=IST)
    end = start + timedelta(days=1)
    hours = await aggregate_hours_timescale(_fake_sessions([row, stray], seen), HOME, start, end)  # type: ignore[arg-type]
    assert {k: seen[k] for k in ("household_id", "start", "end")} == {"household_id": HOME, "start": start, "end": end}
    assert "GROUP BY" in seen["sql"] and "payload" not in seen["sql"]
    assert len(hours) == 24
    assert hours[13].hour_start == datetime(2026, 11, 29, 13, tzinfo=IST)
    assert (hours[13].reading_count, hours[13].covered_minutes) == (3600, 60)
    assert hours[13].totals.solar_generation_kwh == 4.123456
    assert hours[13].totals.battery_discharge_kwh == 0.0
    assert all(h.reading_count == 0 and h.totals.solar_generation_kwh == 0.0 for i, h in enumerate(hours) if i != 13)


async def test_service_prefers_sql_when_a_session_factory_exists():
    seen: dict[str, Any] = {}
    latest = _record(datetime(2026, 11, 29, 9, 0, tzinfo=IST))
    sessions = _fake_sessions(
        [{"bucket": 9, "reading_count": 2, "covered_minutes": 1, "solar": 0.1, "home": 0.05,
          "imported": 0, "exported": 0, "charge": 0, "discharge": 0}],
        seen,
    )

    class _SqlTimescale:
        def __init__(self) -> None:
            self._sessions = sessions

        async def get_latest(self, household_id: str):
            return latest

        async def fetch_range(self, *args):  # pragma: no cover - must not be called
            raise AssertionError("hourly must not load payloads")

    service = EnergyService(EnergyStore(), timescale=_SqlTimescale())  # type: ignore[arg-type]
    out = await service.get_hourly(HOME, day=date(2026, 11, 29))
    assert out.buckets[9].reading_count == 2 and out.buckets[9].solar_generation_kwh == 0.1
    assert out.reading_count == 2


# --- zone-generic bucketing ---------------------------------------------------


def test_dst_days_have_23_and_25_real_hours():
    ny = ZoneInfo("America/New_York")
    spring = datetime(2026, 3, 8, tzinfo=ny)
    autumn = datetime(2026, 11, 1, tzinfo=ny)
    assert bucket_count(spring, datetime(2026, 3, 9, tzinfo=ny)) == 23
    assert bucket_count(autumn, datetime(2026, 11, 2, tzinfo=ny)) == 25
    # 03:30 local on the spring day is 2 real hours after midnight (02:00-03:00 does not exist).
    tick = _record(datetime(2026, 3, 8, 3, 30, tzinfo=ny))
    hours = aggregate_hours_records([tick], spring, datetime(2026, 3, 9, tzinfo=ny))
    assert hours[2].reading_count == 1
    assert hours[2].hour_start.hour == 3
    assert hours[-1].hour_start.hour == 23


# --- opt-in: real SQL against TimescaleDB -------------------------------------


@pytest.mark.skipif(not TIMESCALE_URL, reason="TEST_TIMESCALE_URL is not set")
async def test_sql_matches_record_aggregation_on_timescale():
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.energy.timescale_store import TimescaleTelemetryStore

    household = f"hr-{uuid.uuid4().hex[:10]}"
    records = [r.model_copy(update={"household_id": household}) for r in _fixture_day()]
    engine = create_async_engine(TIMESCALE_URL, pool_pre_ping=True)
    store = TimescaleTelemetryStore(engine=engine)
    await store.connect()
    await store.ensure_schema()
    try:
        for record in records:
            await store.upsert(record)
        start = datetime(2026, 11, 29, tzinfo=IST)
        end = start + timedelta(days=1)
        sql = await aggregate_hours_timescale(store._sessions, household, start, end)  # type: ignore[arg-type]
        py = aggregate_hours_records(records, start, end)
        assert [(h.hour_start, h.reading_count, h.covered_minutes) for h in sql] == [
            (h.hour_start, h.reading_count, h.covered_minutes) for h in py
        ]
        assert [h.totals for h in sql] == [h.totals for h in py]
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM telemetry_ticks WHERE household_id = :h"), {"h": household})
        await store.close()
