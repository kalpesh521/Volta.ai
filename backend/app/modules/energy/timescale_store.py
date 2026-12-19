"""
TimescaleDB telemetry history.

Separate engine from Neon (`DATABASE_URL`). Worker ACKs a RabbitMQ message
only after upsert succeeds. Unique (household_id, time) makes retries idempotent.

No transaction may outlive its write: an abandoned transaction keeps row locks on the batch's keys, the
requeued batch then blocks on them forever, and boot-time DDL queues every reader behind it. Writes run in
`_write_transaction` (commit or discard the connection) and every connection carries server-side timeouts.
"""
from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings
from app.modules.energy.schemas import TelemetryRecord

logger = logging.getLogger("volta.timescale")

_HYPERTABLE_SQL = """
SELECT create_hypertable(
    'telemetry_ticks',
    by_range('time'),
    if_not_exists => TRUE
);
"""

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS telemetry_ticks (
    time TIMESTAMPTZ NOT NULL,
    household_id TEXT NOT NULL,
    payload JSONB NOT NULL,
    solar_power_kw DOUBLE PRECISION NOT NULL,
    home_load_power_kw DOUBLE PRECISION NOT NULL,
    battery_soc_percent DOUBLE PRECISION,
    grid_import_power_kw DOUBLE PRECISION NOT NULL,
    grid_export_power_kw DOUBLE PRECISION NOT NULL,
    solar_energy_interval_kwh DOUBLE PRECISION NOT NULL,
    home_consumption_interval_kwh DOUBLE PRECISION NOT NULL,
    grid_import_interval_kwh DOUBLE PRECISION NOT NULL,
    grid_export_interval_kwh DOUBLE PRECISION NOT NULL,
    battery_charge_interval_kwh DOUBLE PRECISION NOT NULL,
    battery_discharge_interval_kwh DOUBLE PRECISION NOT NULL,
    energy_balance_valid BOOLEAN NOT NULL,
    PRIMARY KEY (household_id, time)
)
"""

_UPSERT_SQL = """
INSERT INTO telemetry_ticks (
    time, household_id, payload,
    solar_power_kw, home_load_power_kw, battery_soc_percent,
    grid_import_power_kw, grid_export_power_kw,
    solar_energy_interval_kwh, home_consumption_interval_kwh,
    grid_import_interval_kwh, grid_export_interval_kwh,
    battery_charge_interval_kwh, battery_discharge_interval_kwh,
    energy_balance_valid
) VALUES (
    :time, :household_id, CAST(:payload AS jsonb),
    :solar_power_kw, :home_load_power_kw, :battery_soc_percent,
    :grid_import_power_kw, :grid_export_power_kw,
    :solar_energy_interval_kwh, :home_consumption_interval_kwh,
    :grid_import_interval_kwh, :grid_export_interval_kwh,
    :battery_charge_interval_kwh, :battery_discharge_interval_kwh,
    :energy_balance_valid
)
ON CONFLICT (household_id, time) DO UPDATE SET
    payload = EXCLUDED.payload,
    solar_power_kw = EXCLUDED.solar_power_kw,
    home_load_power_kw = EXCLUDED.home_load_power_kw,
    battery_soc_percent = EXCLUDED.battery_soc_percent,
    grid_import_power_kw = EXCLUDED.grid_import_power_kw,
    grid_export_power_kw = EXCLUDED.grid_export_power_kw,
    solar_energy_interval_kwh = EXCLUDED.solar_energy_interval_kwh,
    home_consumption_interval_kwh = EXCLUDED.home_consumption_interval_kwh,
    grid_import_interval_kwh = EXCLUDED.grid_import_interval_kwh,
    grid_export_interval_kwh = EXCLUDED.grid_export_interval_kwh,
    battery_charge_interval_kwh = EXCLUDED.battery_charge_interval_kwh,
    battery_discharge_interval_kwh = EXCLUDED.battery_discharge_interval_kwh,
    energy_balance_valid = EXCLUDED.energy_balance_valid
"""


def record_to_params(record: TelemetryRecord) -> dict:
    payload = record.model_dump(mode="json")
    return {
        "time": record.timestamp,
        "household_id": record.household_id,
        "payload": json.dumps(payload, default=str),
        "solar_power_kw": record.solar_power_kw,
        "home_load_power_kw": record.home_load_power_kw,
        "battery_soc_percent": record.battery_soc_percent,
        "grid_import_power_kw": record.grid_import_power_kw,
        "grid_export_power_kw": record.grid_export_power_kw,
        "solar_energy_interval_kwh": record.solar_energy_interval_kwh,
        "home_consumption_interval_kwh": record.home_consumption_interval_kwh,
        "grid_import_interval_kwh": record.grid_import_interval_kwh,
        "grid_export_interval_kwh": record.grid_export_interval_kwh,
        "battery_charge_interval_kwh": record.battery_charge_interval_kwh,
        "battery_discharge_interval_kwh": record.battery_discharge_interval_kwh,
        "energy_balance_valid": record.energy_balance_valid,
    }


def payload_to_record(payload: object) -> TelemetryRecord:
    if isinstance(payload, str):
        payload = json.loads(payload)
    return TelemetryRecord.model_validate(payload)


def _ms(seconds: float) -> str:
    """A Postgres duration setting in milliseconds (the unit asyncpg `server_settings` and `SET` accept)."""
    return str(max(0, int(round(seconds * 1000))))


def _is_lock_timeout(exc: BaseException) -> bool:
    """SQLSTATE 55P03 (lock_not_available): raised when `lock_timeout` expires while waiting for a lock."""
    for candidate in (exc, getattr(exc, "orig", None), getattr(getattr(exc, "orig", None), "__cause__", None)):
        if (getattr(candidate, "sqlstate", None) or getattr(candidate, "pgcode", None)) == "55P03":
            return True
    return False


class TimescaleTelemetryStore:
    def __init__(self, engine: AsyncEngine | None = None, *, application_name: str = "volta") -> None:
        self._engine = engine
        self._sessions: async_sessionmaker[AsyncSession] | None = None
        self._application_name = application_name

    def _server_settings(self) -> dict[str, str]:
        """
        Session settings sent with every new connection. `idle_in_transaction_session_timeout` makes the server
        end a session that sits inside a transaction with nothing to do (its client vanished or forgot to commit),
        which releases its row locks; `client_connection_check_interval` makes a backend notice a vanished client
        while it waits on a lock. `application_name` shows which process owns a session in `pg_stat_activity`.
        """
        server_settings = {"application_name": self._application_name[:63]}
        if settings.TIMESCALE_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS > 0:
            server_settings["idle_in_transaction_session_timeout"] = _ms(
                settings.TIMESCALE_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS
            )
        if settings.TIMESCALE_CLIENT_CONNECTION_CHECK_SECONDS > 0:
            server_settings["client_connection_check_interval"] = _ms(
                settings.TIMESCALE_CLIENT_CONNECTION_CHECK_SECONDS
            )
        return server_settings

    async def connect(self) -> None:
        if self._engine is None:
            connect_args: dict[str, object] = {"server_settings": self._server_settings()}
            if settings.TIMESCALE_SSL_REQUIRED:
                connect_args["ssl"] = "require"
            self._engine = create_async_engine(
                settings.TIMESCALE_DATABASE_URL,
                echo=False,
                pool_pre_ping=True,
                pool_size=5,
                max_overflow=5,
                pool_recycle=1800,
                connect_args=connect_args,
            )
        self._sessions = async_sessionmaker(
            bind=self._engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )

    async def close(self) -> None:
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
            self._sessions = None

    async def ping(self) -> bool:
        assert self._sessions is not None
        async with self._sessions() as session:
            await session.execute(text("SELECT 1"))
        return True

    @asynccontextmanager
    async def _ddl_step(self, name: str) -> AsyncIterator[AsyncConnection | None]:
        """
        One schema step in its own short transaction with `SET LOCAL lock_timeout`.

        ALTER TABLE and the policy functions need strong table locks. Waiting for one queues every later reader
        and writer of the table behind the DDL, so a single long transaction elsewhere turned a boot-time no-op
        into a startup that never finished. A step that cannot get its lock in time is skipped with a warning
        (the schema is already in place on every boot after the first); any other error propagates.
        """
        assert self._engine is not None
        try:
            async with self._engine.begin() as conn:
                await conn.execute(text(f"SET LOCAL lock_timeout = '{_ms(settings.TIMESCALE_DDL_LOCK_TIMEOUT_SECONDS)}ms'"))
                yield conn
        except Exception as exc:
            if not _is_lock_timeout(exc):
                raise
            logger.warning(
                "timescale schema step %r skipped: table busy for more than %.1fs (another transaction holds a lock)",
                name,
                settings.TIMESCALE_DDL_LOCK_TIMEOUT_SECONDS,
            )

    async def ensure_schema(self) -> None:
        """
        Create the hypertable, compression and policies once; later boots only read the catalog.

        Idempotent and bounded: every step first checks whether it is already done, and every step that would
        take a lock gives up after TIMESCALE_DDL_LOCK_TIMEOUT_SECONDS instead of waiting behind other sessions.
        """
        assert self._engine is not None
        async with self._engine.begin() as conn:
            await conn.execute(text(f"SET LOCAL lock_timeout = '{_ms(settings.TIMESCALE_DDL_LOCK_TIMEOUT_SECONDS)}ms'"))
            table_exists = (await conn.execute(text("SELECT to_regclass('public.telemetry_ticks') IS NOT NULL"))).scalar()
            if not table_exists:
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS timescaledb"))
                await conn.execute(text(_CREATE_TABLE_SQL))
            is_hypertable = (
                await conn.execute(
                    text(
                        "SELECT count(*) FROM timescaledb_information.hypertables "
                        "WHERE hypertable_schema = 'public' AND hypertable_name = 'telemetry_ticks'"
                    )
                )
            ).scalar()
            if not is_hypertable:
                try:
                    async with conn.begin_nested():
                        await conn.execute(text(_HYPERTABLE_SQL))
                except Exception:
                    # TimescaleDB < 2.13 has no by_range(); the savepoint keeps the transaction usable.
                    await conn.execute(
                        text("SELECT create_hypertable('telemetry_ticks', 'time', if_not_exists => TRUE)")
                    )

        # Real inverters may not report SoC (NULL = unknown, never 0). Tables created before that allowed it keep a
        # NOT NULL constraint; dropping it is a catalog-only change, so it is cheap on every size of table.
        soc_nullable = await self._scalar(
            "SELECT is_nullable FROM information_schema.columns WHERE table_schema = 'public' "
            "AND table_name = 'telemetry_ticks' AND column_name = 'battery_soc_percent'"
        )
        if soc_nullable == "NO":
            async with self._ddl_step("nullable battery_soc_percent") as conn:
                await conn.execute(text("ALTER TABLE telemetry_ticks ALTER COLUMN battery_soc_percent DROP NOT NULL"))

        compression_enabled = await self._scalar(
            "SELECT compression_enabled FROM timescaledb_information.hypertables "
            "WHERE hypertable_schema = 'public' AND hypertable_name = 'telemetry_ticks'"
        )
        if not compression_enabled:
            async with self._ddl_step("enable compression") as conn:
                await conn.execute(
                    text(
                        """
                        ALTER TABLE telemetry_ticks SET (
                            timescaledb.compress,
                            timescaledb.compress_segmentby = 'household_id'
                        )
                        """
                    )
                )
                compression_enabled = True

        compress_days = max(1, settings.TIMESCALE_COMPRESS_AFTER_DAYS)
        retain_days = max(compress_days + 1, settings.TIMESCALE_RETENTION_DAYS)
        existing = await self._policy_procs()
        if compression_enabled and "policy_compression" not in existing:
            async with self._ddl_step("compression policy") as conn:
                await conn.execute(
                    text(
                        "SELECT add_compression_policy('telemetry_ticks', "
                        f"INTERVAL '{int(compress_days)} days', if_not_exists => TRUE)"
                    )
                )
        if "policy_retention" not in existing:
            async with self._ddl_step("retention policy") as conn:
                await conn.execute(
                    text(
                        "SELECT add_retention_policy('telemetry_ticks', "
                        f"INTERVAL '{int(retain_days)} days', if_not_exists => TRUE)"
                    )
                )
        logger.info(
            "timescale telemetry_ticks ready (compress=%sd retain=%sd)",
            settings.TIMESCALE_COMPRESS_AFTER_DAYS,
            settings.TIMESCALE_RETENTION_DAYS,
        )

    async def _scalar(self, sql: str) -> object:
        """One catalog read in its own short transaction (plain SELECTs on catalog views take no table lock)."""
        assert self._engine is not None
        async with self._engine.begin() as conn:
            return (await conn.execute(text(sql))).scalar()

    async def _policy_procs(self) -> set[str]:
        assert self._engine is not None
        async with self._engine.begin() as conn:
            rows = await conn.execute(
                text(
                    "SELECT proc_name FROM timescaledb_information.jobs "
                    "WHERE hypertable_schema = 'public' AND hypertable_name = 'telemetry_ticks'"
                )
            )
            return {str(row[0]) for row in rows}

    @asynccontextmanager
    async def _write_transaction(self) -> AsyncIterator[AsyncConnection]:
        """
        One telemetry write: an explicit transaction that is committed, or else the connection is discarded.

        Why not `async with session`: a write is abandoned when its `asyncio.wait_for` expires, typically during a
        network or host stall. Rolling back then needs a round trip on a connection whose cancelled statement may
        still be in flight, so it can fail or hang, and a connection whose transaction state is unknown must never
        go back to the pool. Invalidating closes the socket instead, and the server rolls back on disconnect.
        `SET LOCAL statement_timeout` makes the server itself abort a write stuck on a row lock (a 57014 error the
        batcher retries), so a blocked write ends cleanly instead of depending on the client's cancel request.
        """
        assert self._engine is not None
        conn = await self._engine.connect()
        try:
            await conn.begin()
            if settings.TIMESCALE_WRITE_STATEMENT_TIMEOUT_SECONDS > 0:
                await conn.execute(
                    text(f"SET LOCAL statement_timeout = '{_ms(settings.TIMESCALE_WRITE_STATEMENT_TIMEOUT_SECONDS)}ms'")
                )
            yield conn
            await conn.commit()
        except BaseException:
            try:
                await conn.invalidate()
            except Exception:
                logger.warning("could not invalidate a failed timescale write connection", exc_info=True)
            raise
        finally:
            await conn.close()

    async def upsert(self, record: TelemetryRecord) -> None:
        async with self._write_transaction() as conn:
            await conn.execute(text(_UPSERT_SQL), record_to_params(record))

    async def get_latest(self, household_id: str) -> TelemetryRecord | None:
        assert self._sessions is not None
        async with self._sessions() as session:
            result = await session.execute(
                text(
                    """
                    SELECT payload FROM telemetry_ticks
                    WHERE household_id = :household_id
                    ORDER BY time DESC
                    LIMIT 1
                    """
                ),
                {"household_id": household_id},
            )
            row = result.first()
        if row is None:
            return None
        return payload_to_record(row[0])

    async def get_history(self, household_id: str, limit: int = 120) -> list[TelemetryRecord]:
        assert self._sessions is not None
        cap = max(1, min(limit, 2000))
        async with self._sessions() as session:
            result = await session.execute(
                text(
                    """
                    SELECT payload FROM telemetry_ticks
                    WHERE household_id = :household_id
                    ORDER BY time DESC
                    LIMIT :limit
                    """
                ),
                {"household_id": household_id, "limit": cap},
            )
            rows = result.all()
        records = [payload_to_record(row[0]) for row in reversed(rows)]
        return records

    async def fetch_range(
        self,
        household_id: str,
        start: datetime,
        end: datetime,
    ) -> list[TelemetryRecord]:
        assert self._sessions is not None
        async with self._sessions() as session:
            result = await session.execute(
                text(
                    """
                    SELECT payload FROM telemetry_ticks
                    WHERE household_id = :household_id
                      AND time >= :start
                      AND time < :end
                    ORDER BY time ASC
                    """
                ),
                {"household_id": household_id, "start": start, "end": end},
            )
            rows = result.all()
        return [payload_to_record(row[0]) for row in rows]
