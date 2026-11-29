"""
Transaction and lock hygiene of the Timescale store, without a database.

Incident (2026-11-29): a telemetry write abandoned by its timeout left a transaction open on the server for 8 hours.
Its row locks blocked every retry of the same batch, and the API's boot-time `ALTER TABLE ... SET (timescaledb.compress)`
queued behind it, so startup never finished. These tests pin the guards: writes commit or discard their connection,
every connection carries server-side timeouts, the boot-time schema check is a catalog read that never waits for a
lock, and API startup is bounded. The same behaviour against a real TimescaleDB is in test_ingest_batch_timescale.py.
"""
from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager

import pytest

from app import main as app_main
from app.core.config import settings
from app.modules.energy import timescale_store
from app.modules.energy.timescale_store import TimescaleTelemetryStore
from app.workers.timescale_batch import BatchingTimescaleStore
from tests.test_ingest_batch_timescale import _record


class _LockTimeout(Exception):
    sqlstate = "55P03"


class _Result:
    def __init__(self, value: object) -> None:
        self._value = value

    def scalar(self) -> object:
        return self._value

    def __iter__(self):
        return iter([(name,) for name in (self._value or [])])


class FakeConnection:
    def __init__(self, engine: "FakeEngine") -> None:
        self._engine = engine

    async def execute(self, statement, params=None):
        sql = " ".join(str(statement).split())
        self._engine.log.append(sql)
        for needle, reply in self._engine.replies.items():
            if needle in sql:
                if isinstance(reply, BaseException):
                    raise reply
                if callable(reply):
                    return _Result(await reply())
                return _Result(reply)
        return _Result(None)

    async def begin(self) -> None:
        self._engine.log.append("BEGIN")

    async def commit(self) -> None:
        self._engine.log.append("COMMIT")

    async def invalidate(self) -> None:
        self._engine.log.append("INVALIDATE")

    async def close(self) -> None:
        self._engine.log.append("CLOSE")

    @asynccontextmanager
    async def begin_nested(self):
        yield self


class FakeEngine:
    """Records every statement; `replies` maps a SQL substring to a value, an exception or an async callable."""

    def __init__(self, replies: dict[str, object] | None = None) -> None:
        self.log: list[str] = []
        self.replies = replies or {}

    async def connect(self) -> FakeConnection:
        self.log.append("CONNECT")
        return FakeConnection(self)

    @asynccontextmanager
    async def begin(self):
        self.log.append("BEGIN")
        try:
            yield FakeConnection(self)
        except BaseException:
            self.log.append("ROLLBACK")
            raise
        self.log.append("COMMIT")

    async def dispose(self) -> None:
        pass


def _store(engine: FakeEngine, cls=BatchingTimescaleStore):
    store = cls(engine=engine)  # type: ignore[arg-type]
    store._engine = engine  # connect() would build an async_sessionmaker on it; writes do not need one
    return store


# --- server-side timeouts on every connection -------------------------------------------------------------------


def test_every_connection_asks_the_server_to_end_idle_transactions(monkeypatch):
    monkeypatch.setattr(settings, "TIMESCALE_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS", 60)
    monkeypatch.setattr(settings, "TIMESCALE_CLIENT_CONNECTION_CHECK_SECONDS", 10)
    captured: dict = {}

    def fake_create_async_engine(url, **kwargs):
        captured.update(kwargs)
        return FakeEngine()

    monkeypatch.setattr(timescale_store, "create_async_engine", fake_create_async_engine)
    store = TimescaleTelemetryStore(application_name="volta-ingest-worker")
    asyncio.run(store.connect())

    server_settings = captured["connect_args"]["server_settings"]
    assert server_settings["idle_in_transaction_session_timeout"] == "60000"
    assert server_settings["client_connection_check_interval"] == "10000"
    assert server_settings["application_name"] == "volta-ingest-worker"


def test_a_zero_timeout_leaves_the_server_default(monkeypatch):
    monkeypatch.setattr(settings, "TIMESCALE_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS", 0)
    monkeypatch.setattr(settings, "TIMESCALE_CLIENT_CONNECTION_CHECK_SECONDS", 0)
    assert TimescaleTelemetryStore()._server_settings() == {"application_name": "volta"}


# --- writes commit, or discard the connection --------------------------------------------------------------------


def test_a_batch_write_commits_inside_one_bounded_transaction(monkeypatch):
    monkeypatch.setattr(settings, "TIMESCALE_WRITE_STATEMENT_TIMEOUT_SECONDS", 20.0)
    engine = FakeEngine()
    asyncio.run(_store(engine).upsert_many([_record("hh", 0), _record("hh", 1)]))

    assert engine.log[:3] == ["CONNECT", "BEGIN", "SET LOCAL statement_timeout = '20000ms'"]
    assert engine.log[3].startswith("INSERT INTO telemetry_ticks")
    assert engine.log[4:] == ["COMMIT", "CLOSE"]


def test_a_single_write_commits_too():
    engine = FakeEngine()
    asyncio.run(_store(engine, TimescaleTelemetryStore).upsert(_record("hh", 0)))
    assert engine.log[-2:] == ["COMMIT", "CLOSE"]
    assert "INVALIDATE" not in engine.log


def test_a_write_abandoned_by_its_timeout_discards_the_connection_instead_of_pooling_it():
    """
    The incident path: `asyncio.wait_for` cancels the write while the INSERT is in flight (here: blocked on a row
    lock). The connection must be invalidated (socket closed, the server rolls back), never committed and never
    handed back to the pool with a transaction open.
    """
    hang = asyncio.Event()

    async def blocked_on_a_row_lock():
        await hang.wait()

    engine = FakeEngine({"INSERT INTO telemetry_ticks": blocked_on_a_row_lock})

    async def scenario():
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(_store(engine).upsert_many([_record("hh", 0)]), timeout=0.05)

    asyncio.run(scenario())
    assert "COMMIT" not in engine.log
    assert engine.log[-2:] == ["INVALIDATE", "CLOSE"]


def test_a_failed_write_discards_the_connection_and_reraises():
    engine = FakeEngine({"INSERT INTO telemetry_ticks": RuntimeError("boom")})
    with pytest.raises(RuntimeError, match="boom"):
        asyncio.run(_store(engine).upsert_many([_record("hh", 0)]))
    assert "COMMIT" not in engine.log
    assert engine.log[-2:] == ["INVALIDATE", "CLOSE"]


def test_an_empty_batch_opens_no_connection():
    engine = FakeEngine()
    asyncio.run(_store(engine).upsert_many([]))
    assert engine.log == []


# --- ensure_schema: catalog read on every boot, bounded DDL on the first ------------------------------------------


_READY = {
    "to_regclass": True,
    "SELECT count(*) FROM timescaledb_information.hypertables": 1,
    "SELECT compression_enabled": True,
    "timescaledb_information.jobs": ["policy_compression", "policy_retention"],
}


def test_ensure_schema_on_a_ready_table_takes_no_lock():
    """Every boot after the first: no ALTER TABLE, no CREATE, no add_*_policy, nothing that could queue for a lock."""
    engine = FakeEngine(dict(_READY))
    asyncio.run(_store(engine).ensure_schema())
    statements = " | ".join(engine.log)
    for forbidden in ("ALTER TABLE", "CREATE TABLE", "CREATE EXTENSION", "create_hypertable", "add_compression_policy", "add_retention_policy"):
        assert forbidden not in statements


def test_ensure_schema_creates_what_is_missing_with_a_lock_timeout(monkeypatch):
    monkeypatch.setattr(settings, "TIMESCALE_DDL_LOCK_TIMEOUT_SECONDS", 5.0)
    engine = FakeEngine(
        {
            "to_regclass": False,
            "SELECT count(*) FROM timescaledb_information.hypertables": 0,
            "SELECT compression_enabled": False,
            "timescaledb_information.jobs": [],
        }
    )
    asyncio.run(_store(engine).ensure_schema())
    statements = engine.log
    for needed in ("CREATE TABLE IF NOT EXISTS telemetry_ticks", "create_hypertable", "ALTER TABLE telemetry_ticks SET", "add_compression_policy", "add_retention_policy"):
        assert any(needed in sql for sql in statements), needed
    alter = next(i for i, sql in enumerate(statements) if sql.startswith("ALTER TABLE"))
    assert statements[alter - 1] == "SET LOCAL lock_timeout = '5000ms'"


def test_a_busy_table_makes_ensure_schema_warn_and_continue(caplog):
    """The incident: ALTER TABLE queued behind a long transaction. Now it gives up after lock_timeout and boot goes on."""
    replies = dict(_READY)
    replies["SELECT compression_enabled"] = False
    replies["timescaledb_information.jobs"] = []
    replies["ALTER TABLE telemetry_ticks"] = _LockTimeout("canceling statement due to lock timeout")
    engine = FakeEngine(replies)

    with caplog.at_level(logging.WARNING, logger="volta.timescale"):
        asyncio.run(_store(engine).ensure_schema())

    assert "enable compression" in caplog.text and "skipped" in caplog.text
    # No compression, so no compression policy; the retention policy is independent and still added.
    assert not any("add_compression_policy" in sql for sql in engine.log)
    assert any("add_retention_policy" in sql for sql in engine.log)


def test_ensure_schema_still_raises_errors_that_are_not_a_busy_table():
    replies = dict(_READY)
    replies["SELECT compression_enabled"] = False
    replies["ALTER TABLE telemetry_ticks"] = RuntimeError("permission denied")
    with pytest.raises(RuntimeError, match="permission denied"):
        asyncio.run(_store(FakeEngine(replies)).ensure_schema())


# --- API startup is bounded --------------------------------------------------------------------------------------


class _HangingStore:
    def __init__(self) -> None:
        self.connected = False

    async def connect(self) -> None:
        self.connected = True

    async def ensure_schema(self) -> None:
        await asyncio.Event().wait()  # an ALTER TABLE queued behind someone else's lock


def test_api_startup_gives_up_on_timescale_after_the_configured_timeout(monkeypatch):
    monkeypatch.setattr(settings, "TIMESCALE_STARTUP_TIMEOUT_SECONDS", 1.0)
    store = _HangingStore()
    started = time.monotonic()
    with pytest.raises(TimeoutError):
        asyncio.run(app_main._start_timescale(store))
    assert store.connected
    assert time.monotonic() - started < 5.0
