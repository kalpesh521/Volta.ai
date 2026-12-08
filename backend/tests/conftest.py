"""
Test fixtures.

Uses an in-memory SQLite database (async, via aiosqlite) instead of a real
Postgres instance so the suite is fast and has zero external dependencies.
This works because all models use the portable `GUID` type
(`app/core/types.py`) rather than a Postgres-only column type.

Each test runs inside a SAVEPOINT that's rolled back afterwards, so tests
never leak state into one another (the "transactional rollback per test"
strategy called out in the spec).
"""
import os

os.environ.setdefault("TELEMETRY_IO_ENABLED", "false")

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.agents_platform.api.deps import get_db_scope
from app.core.config import settings as app_settings
from app.core.database import Base, get_db
from app.core.deps import get_google_oauth_client
from app.core.rate_limit import limiter
from app.models import AuthProvider, PasswordResetToken, RefreshToken, User  # noqa: F401
from main import app

TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"

test_engine = create_async_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,  # keeps the same in-memory DB alive across connections
)


# pysqlite (under aiosqlite) does not emit BEGIN itself, so the per-test outer transaction was not a real SQLite
# transaction: a SAVEPOINT opened inside it (`session.begin_nested()`, e.g. the alert de-duplication) started one of its
# own, and RELEASE then committed it for good, leaking rows into later tests. Take transaction control from the driver
# and emit BEGIN ourselves, as the SQLAlchemy docs prescribe, so savepoints nest inside the rolled-back test transaction.
@event.listens_for(test_engine.sync_engine, "connect")
def _sqlite_driver_leaves_transactions_to_sqlalchemy(dbapi_connection, _record):
    dbapi_connection.isolation_level = None


@event.listens_for(test_engine.sync_engine, "begin")
def _sqlite_emit_begin(connection):
    connection.exec_driver_sql("BEGIN")


TestSessionLocal = async_sessionmaker(bind=test_engine, expire_on_commit=False)


@pytest.fixture(autouse=True)
def _publish_inline_unless_a_test_opts_into_the_outbox(monkeypatch):
    """
    Production sends a confirmed device command through the transactional outbox. Tests written before the outbox
    assert on the publisher directly, so they keep the inline path; the outbox tests (`test_device_outbox.py`) switch
    it on for themselves.
    """
    monkeypatch.setattr(app_settings, "DEVICE_COMMAND_OUTBOX_ENABLED", False)


@pytest_asyncio.fixture(scope="session", autouse=True)
async def _create_schema():
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    connection = await test_engine.connect()
    transaction = await connection.begin()
    session = AsyncSession(bind=connection, expire_on_commit=False)

    try:
        yield session
    finally:
        await session.close()
        await transaction.rollback()
        await connection.close()


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    # Rate-limit state is process-global in slowapi; reset it per test so one
    # test's requests never trip the login/reset rate limit for another test.
    limiter.reset()

    from app.modules.energy.store import energy_store

    await energy_store.clear()

    async def _get_test_db():
        yield db_session

    app.dependency_overrides[get_db] = _get_test_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest.fixture
def db_scope(db_session: AsyncSession):
    """Streaming opens its own database scope; in tests that scope is the test transaction, never the real database."""

    @asynccontextmanager
    async def scope():
        yield db_session
        await db_session.flush()

    app.dependency_overrides[get_db_scope] = lambda: scope
