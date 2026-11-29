"""
Batched upsert against a real TimescaleDB. Opt-in, like the other database tests:

    TEST_TIMESCALE_URL=postgresql+asyncpg://volta:volta@127.0.0.1:5433/<scratch db> pytest tests/test_ingest_batch_timescale.py

Use a scratch database (the test creates `telemetry_ticks` there and removes only its own rows: each test's household is unique,
so several runs may share one database at the same time).
"""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
import os
import uuid
from datetime import timedelta

import pytest
from sqlalchemy.exc import DBAPIError

from app.modules.energy.schemas import TelemetryRecord
from app.workers import timescale_batch
from app.workers.ingest_batch import BatchSettings, IngestBatcher, is_transient_db_error
from app.workers.timescale_batch import BatchingTimescaleStore
from tests.test_ingest_batch import BASE, FakeMessage, _settled
from tests.test_ingest_worker import _tick

TIMESCALE_URL = os.environ.get("TEST_TIMESCALE_URL", "")
pytestmark = pytest.mark.skipif(not TIMESCALE_URL, reason="TEST_TIMESCALE_URL is not set")


def _record(household: str, minute: int, solar: float = 3.0) -> TelemetryRecord:
    stamp = (BASE + timedelta(minutes=minute)).isoformat()
    return TelemetryRecord.model_validate(
        _tick(
            timestamp=stamp,
            household_id=household,
            solar_power_kw=solar,
            solar_energy_interval_kwh=solar / 60.0,
            solar_to_home_kw=1.5,
            solar_to_battery_kw=solar - 1.5,
            battery_charge_power_kw=solar - 1.5,
        )
    )


@asynccontextmanager
async def scratch_store():
    """Created inside the test, never in a fixture: an async engine must be used on the loop that opened it."""
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(TIMESCALE_URL, pool_pre_ping=True)
    backend = BatchingTimescaleStore(engine=engine)
    await backend.connect()
    await backend.ensure_schema()
    household = f"p5-{uuid.uuid4().hex[:10]}"
    try:
        yield backend, household
    finally:
        from sqlalchemy import text

        async with engine.begin() as conn:
            # Only this test's own household. A prefix match (`LIKE 'p5-%'`) also deleted the rows of any other run using
            # the same database at the same moment (CI jobs, two terminals), which failed that run with "0 rows" (5.1c).
            await conn.execute(text("DELETE FROM telemetry_ticks WHERE household_id = :household"), {"household": household})
        await backend.close()


async def _count(backend: BatchingTimescaleStore, household: str) -> int:
    rows = await backend.fetch_range(household, BASE - timedelta(days=1), BASE + timedelta(days=1))
    return len(rows)


async def test_a_batch_commits_every_row_and_replaying_it_changes_nothing():
    async with scratch_store() as (backend, household):
        records = [_record(household, i) for i in range(30)]

        await backend.upsert_many(records)
        assert await _count(backend, household) == 30

        await backend.upsert_many(records)  # redelivery after a crash between commit and ack
        assert await _count(backend, household) == 30


async def test_one_runs_cleanup_never_deletes_the_rows_of_a_run_in_progress():
    """
    The 5.1c flake: cleanup used to delete every `p5-%` household, so a second run finishing while this one was
    mid-test removed its rows ("0 rows where 40 were written"). Two stores stand in for two simultaneous runs.
    """
    async with scratch_store() as (backend, household):
        await backend.upsert_many([_record(household, i) for i in range(5)])
        async with scratch_store() as (other_backend, other_household):
            await other_backend.upsert_many([_record(other_household, 0)])
        # the other run has now cleaned up
        assert await _count(backend, household) == 5


async def test_an_upsert_overwrites_the_same_tick_with_the_newer_values():
    async with scratch_store() as (backend, household):
        await backend.upsert_many([_record(household, 0, solar=3.0)])
        await backend.upsert_many([_record(household, 0, solar=4.0)])
        (row,) = await backend.fetch_range(household, BASE - timedelta(hours=1), BASE + timedelta(hours=1))
        assert row.solar_power_kw == 4.0


async def test_a_failing_row_rolls_back_the_whole_batch_and_is_not_a_transient_error(monkeypatch):
    async with scratch_store() as (backend, household):
        real = timescale_batch.record_to_params

        def poisoned(record):
            params = real(record)
            if record.timestamp == BASE + timedelta(minutes=2):
                params["solar_power_kw"] = None  # NOT NULL column
            return params

        monkeypatch.setattr(timescale_batch, "record_to_params", poisoned)

        with pytest.raises(DBAPIError) as caught:
            await backend.upsert_many([_record(household, i) for i in range(4)])

        assert await _count(backend, household) == 0  # all or nothing
        assert not is_transient_db_error(caught.value)  # a data error: the worker retries tick by tick


async def test_two_competing_batchers_with_redelivered_duplicates_store_each_tick_exactly_once():
    async with scratch_store() as (backend, household):
        log: list = []
        replicas = [
            IngestBatcher(
                write_many=backend.upsert_many,
                tolerance_kw=0.05,
                batch=BatchSettings(batch_size=7, max_age_seconds=0.05, max_buffer=14, backoff_base_seconds=0.0),
            )
            for _ in range(2)
        ]
        for replica in replicas:
            replica.start()

        def body(minute: int) -> bytes:
            stamp = (BASE + timedelta(minutes=minute)).isoformat()
            return json.dumps(_tick(timestamp=stamp, household_id=household)).encode()

        messages = []
        for minute in range(40):
            # Every tick is delivered twice, to alternating replicas (publisher retry / redelivery).
            for copy in range(2):
                message = FakeMessage(body(minute), log, f"{minute}-{copy}")
                messages.append(message)
        await asyncio.gather(*(replicas[i % 2].submit(message) for i, message in enumerate(messages)))
        await _settled(*messages, timeout=10)
        for replica in replicas:
            await replica.drain(5)

        assert {m.outcome for m in messages} == {"ack"}
        assert await _count(backend, household) == 40


# --- incident 2026-11-29: no transaction may outlive its write ------------------------------------------------------
# A write abandoned by its timeout left a transaction open for 8 hours; its row locks blocked every retry of the same
# (requeued) batch, and the API's boot-time ALTER TABLE queued behind it. These run against the store's OWN engine
# (built by connect() from settings), because the guards live in its connection settings.


@asynccontextmanager
async def configured_store(monkeypatch, **overrides):
    """A store whose engine `connect()` builds from settings, with a unique application_name to find its sessions."""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    from app.core.config import settings

    monkeypatch.setattr(settings, "TIMESCALE_DATABASE_URL", TIMESCALE_URL)
    for name, value in overrides.items():
        monkeypatch.setattr(settings, name, value)
    app_name = f"volta-test-{uuid.uuid4().hex[:8]}"
    backend = BatchingTimescaleStore(application_name=app_name)
    await backend.connect()
    await backend.ensure_schema()
    # The observer and the "other session" use a plain engine: no idle timeout, so only the store's guards act.
    admin = create_async_engine(TIMESCALE_URL, poolclass=NullPool)
    household = f"p5-{uuid.uuid4().hex[:10]}"
    try:
        yield backend, household, app_name, admin
    finally:
        async with admin.begin() as conn:
            await conn.execute(text("DELETE FROM telemetry_ticks WHERE household_id = :household"), {"household": household})
        await admin.dispose()
        await backend.close()


async def _sessions(admin, app_name: str) -> list[tuple[str, str | None]]:
    from sqlalchemy import text

    async with admin.connect() as conn:
        rows = await conn.execute(
            text("SELECT state, wait_event_type FROM pg_stat_activity WHERE application_name = :name"), {"name": app_name}
        )
        return [(row[0], row[1]) for row in rows]


async def test_writes_leave_no_session_in_a_transaction_and_carry_the_idle_timeout(monkeypatch):
    from sqlalchemy import text

    async with configured_store(monkeypatch, TIMESCALE_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS=60) as (backend, household, app_name, admin):
        await backend.upsert_many([_record(household, i) for i in range(5)])
        await backend.upsert(_record(household, 9))

        assert all(not state.startswith("idle in transaction") for state, _ in await _sessions(admin, app_name))
        async with backend._engine.connect() as conn:
            assert (await conn.execute(text("SHOW idle_in_transaction_session_timeout"))).scalar() == "1min"


async def test_an_abandoned_transaction_is_ended_by_the_server_and_the_retry_goes_through(monkeypatch):
    """
    The incident: a connection left inside a transaction holding the batch's row locks. Before the fix nothing ended
    it and the retry of the same batch blocked until killed by hand; now the server ends it after the idle timeout.
    """
    async with configured_store(monkeypatch, TIMESCALE_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS=1) as (backend, household, app_name, admin):
        records = [_record(household, i) for i in range(5)]
        abandoned = await backend._engine.connect()
        try:
            await abandoned.begin()
            await abandoned.execute(text_upsert(), [timescale_batch.record_to_params(r) for r in records])
            # ...and never commits: its client is gone as far as the server can tell.

            started = asyncio.get_running_loop().time()
            await asyncio.wait_for(backend.upsert_many(records), timeout=15)
            assert asyncio.get_running_loop().time() - started < 10
            assert await _count(backend, household) == 5
        finally:
            # Closing the socket ends the transaction even when the guard under test failed (or later tests would
            # queue behind its row locks, which is exactly the incident).
            await abandoned.invalidate()
            await abandoned.close()


async def test_a_write_stuck_on_a_row_lock_is_aborted_by_the_server_as_a_transient_error(monkeypatch):
    """Another session holds the rows (and is not subject to our idle timeout): the server ends our write, not us."""

    async with configured_store(monkeypatch, TIMESCALE_WRITE_STATEMENT_TIMEOUT_SECONDS=1.0) as (backend, household, app_name, admin):
        records = [_record(household, i) for i in range(3)]
        holder = await admin.connect()
        await holder.begin()
        await holder.execute(text_upsert(), [timescale_batch.record_to_params(r) for r in records])
        try:
            with pytest.raises(DBAPIError) as caught:
                await asyncio.wait_for(backend.upsert_many(records), timeout=10)
            assert is_transient_db_error(caught.value)
            assert all(state != "active" for state, _ in await _sessions(admin, app_name))
        finally:
            await holder.rollback()
            await holder.close()
        await backend.upsert_many(records)
        assert await _count(backend, household) == 3


async def test_ensure_schema_on_a_ready_table_does_not_wait_behind_an_open_write(monkeypatch):
    """The startup hang: ALTER TABLE ... SET (timescaledb.compress) on every boot queued behind an open transaction."""
    async with configured_store(monkeypatch, TIMESCALE_DDL_LOCK_TIMEOUT_SECONDS=1.0) as (backend, household, app_name, admin):
        holder = await admin.connect()
        await holder.begin()
        await holder.execute(text_upsert(), [timescale_batch.record_to_params(_record(household, 0))])
        try:
            await asyncio.wait_for(backend.ensure_schema(), timeout=5)
        finally:
            await holder.rollback()
            await holder.close()


def text_upsert():
    from sqlalchemy import text

    return text(timescale_batch._UPSERT_SQL)
