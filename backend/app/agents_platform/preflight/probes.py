"""
The preflight's I/O: look at the database, Redis, RabbitMQ and TimescaleDB, each with a short timeout, never raising.

A probe that cannot connect returns `Probe.unreachable(<exception class name>)`: the message of a connection error can hold a
host or a credential, so it is dropped. Nothing here writes anywhere or calls a model.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TypeVar

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.agents_platform.agents.bill_tariff.tables import default_registry
from app.agents_platform.infra.redis import KEY_PREFIX
from app.agents_platform.preflight.checks import Probe, Probes, TariffInfo
from app.ai.config import AISettings

logger = logging.getLogger("volta.preflight")

T = TypeVar("T")
BACKEND_ROOT = Path(__file__).resolve().parents[3]


async def _guarded(call: Callable[[], Awaitable[T]], timeout: float) -> Probe[T]:
    try:
        return Probe.ok(await asyncio.wait_for(call(), timeout=timeout))
    except asyncio.TimeoutError:
        return Probe.unreachable("TimeoutError")
    except Exception as exc:  # noqa: BLE001 - a probe reports, it never raises
        return Probe.unreachable(type(exc).__name__)


async def probe_postgres(timeout: float) -> tuple[Probe[str], Probe[int], Probe[int]]:
    """The database's alembic revision, the width of the vector column, and how many documents use another embedder."""
    from app.core.database import AsyncSessionLocal
    from app.modules.knowledge.vector_width import current_width

    async def revision() -> str:
        async with AsyncSessionLocal() as db:
            try:
                value = (await db.execute(text("SELECT version_num FROM alembic_version"))).scalar_one_or_none()
            except Exception as exc:  # noqa: BLE001 - a missing alembic_version table is "no revision", not "no database"
                await db.rollback()
                if "alembic_version" in str(exc):
                    return ""
                raise
            return str(value or "")

    postgres = await _guarded(revision, timeout)
    if not postgres.reached:
        unreachable = Probe.unreachable(postgres.error)
        return postgres, unreachable, unreachable

    async def width() -> int | None:
        async with AsyncSessionLocal() as db:
            return await current_width(db)

    return postgres, await _guarded(width, timeout), Probe.not_run()


async def probe_stale_documents(ai: AISettings, timeout: float) -> Probe[int]:
    from app.core.database import AsyncSessionLocal
    from app.modules.knowledge.embeddings import build_embedder

    async def count() -> int:
        model = build_embedder(ai).model_name  # the embedder the API would use; building it sends nothing
        async with AsyncSessionLocal() as db:
            return int((await db.execute(text("SELECT count(*) FROM knowledge_documents WHERE embedding_model <> :m"), {"m": model})).scalar_one())

    return await _guarded(count, timeout)


async def probe_redis(url: str, timeout: float) -> Probe[dict]:
    from redis.asyncio import from_url

    async def read() -> dict:
        client = from_url(url, socket_connect_timeout=timeout, socket_timeout=timeout, decode_responses=True)
        try:
            await client.ping()
            raw = await client.hgetall(f"{KEY_PREFIX}flags")
            return {flag: value == "1" for flag, value in raw.items()}
        finally:
            await client.aclose()

    return await _guarded(read, timeout + 1)


async def probe_rabbitmq(url: str, timeout: float) -> Probe[bool]:
    import aio_pika

    async def connect() -> bool:
        connection = await aio_pika.connect(url, timeout=timeout)
        await connection.close()
        return True

    return await _guarded(connect, timeout + 1)


async def probe_timescale(url: str, ssl_required: bool, timeout: float) -> Probe[bool]:
    async def select_one() -> bool:
        engine = create_async_engine(url, connect_args={"ssl": "require"} if ssl_required else {}, pool_pre_ping=False)
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        finally:
            await engine.dispose()

    return await _guarded(select_one, timeout + 1)


async def probe_ocr(core) -> Probe[str]:
    """What OCR is missing ("" when ready). Runs `tesseract --list-langs` in a thread; not run when OCR is off."""
    if not core.KNOWLEDGE_OCR_ENABLED:
        return Probe.not_run()
    from app.modules.knowledge.extraction import build_ocr_engine

    engine = build_ocr_engine(core)
    problem = getattr(engine, "problem", None)
    if problem is None:  # a provider without a local probe: assume ready, its own errors surface on upload
        return Probe.ok("")
    try:
        return Probe.ok(await asyncio.to_thread(problem) or "")
    except Exception as exc:  # noqa: BLE001 - a probe reports, it never raises
        return Probe.unreachable(type(exc).__name__)


async def probe_all(ai: AISettings, core, *, timeout: float = 3.0) -> Probes:
    """All probes at once. They are independent, so one slow service costs `timeout`, not the sum."""
    redis_url = ai.AI_REDIS_URL.strip() or core.REDIS_URL
    pg, redis, rabbit, timescale, ocr = await asyncio.gather(
        probe_postgres(timeout),
        probe_redis(redis_url, timeout),
        probe_rabbitmq(core.RABBITMQ_URL, timeout),
        probe_timescale(core.TIMESCALE_DATABASE_URL, core.TIMESCALE_SSL_REQUIRED, timeout),
        probe_ocr(core),
    )
    postgres, width, _ = pg
    stale: Probe[int] = await probe_stale_documents(ai, timeout) if postgres.reached and width.reached and width.value is not None else Probe.not_run()
    return Probes(postgres=postgres, vector_width=width, stale_documents=stale, redis=redis, rabbitmq=rabbit, timescale=timescale, ocr=ocr)


def alembic_head() -> str | None:
    """The single migration head in `alembic/versions`, or None if it cannot be read or there are several heads."""
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        config = Config(str(BACKEND_ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
        heads = ScriptDirectory.from_config(config).get_heads()
    except Exception:  # noqa: BLE001
        logger.warning("could not read the alembic head", exc_info=True)
        return None
    return heads[0] if len(heads) == 1 else None


def tariff_infos() -> list[TariffInfo]:
    try:
        return [TariffInfo(id=f"{t.id}@{t.version}", verified=bool(t.verified)) for t in default_registry().tables]
    except Exception:  # noqa: BLE001 - a broken tariff set is itself reported by the tariff check as "none loaded"
        logger.warning("tariff tables could not be loaded", exc_info=True)
        return []
