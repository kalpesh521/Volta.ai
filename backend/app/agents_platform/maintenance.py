"""
Retention for chat conversations. Run it at least daily:

    python -m app.agents_platform.maintenance

Deletes conversations idle longer than `AI_CONVERSATION_RETENTION_DAYS`, together with their LangGraph
checkpoints, so the thread-memory tables stay bounded. Checkpoints go first: if the process stops between
the two steps, the conversation row survives and the next run retries, instead of leaving checkpoints that
nothing points to.

The same run also deletes long-term memory items whose expiry has passed (`purge_expired`). Expired items are already
invisible to every read; this removes the rows for good. It also applies the retention windows of recommendations and
reports (`AI_RECOMMENDER_RETENTION_DAYS`, `AI_REPORTS_RETENTION_DAYS`), so the sweep is the one place that bounds every
store, whether or not the ambient workers run.

Stored conversation history (`history/service.py`, on by default) is swept here too: messages older than
`AI_HISTORY_RETENTION_DAYS`, orphans of a deleted conversation, and every leftover message when the feature is off.

The MCP tool-call audit (`mcp_tool_calls`) is bounded here too: rows older than `MCP_AUDIT_RETENTION_DAYS` are deleted.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.ambient.common import utcnow
from app.agents_platform.ambient.recommender.service import RecommendationService
from app.agents_platform.ambient.reporter.service import ReportService
from app.agents_platform.conversations import ConversationRepository, thread_id_for
from app.agents_platform.history.service import purge_history
from app.agents_platform.memory_store.service import purge_expired
from app.ai.checkpointer import CheckpointerProvider
from app.ai.config import get_ai_settings
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.logging_config import configure_logging
from app.mcp_server.audit import purge_expired_tool_calls

logger = logging.getLogger("volta.agents.maintenance")

_BATCH = 500


async def prune_conversations(
    db: AsyncSession,
    provider: CheckpointerProvider,
    *,
    retention_days: int,
    now: datetime | None = None,
) -> int:
    """Delete idle conversations and their checkpoints. Returns how many were removed."""
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=retention_days)
    repo = ConversationRepository(db)
    removed = 0
    while True:
        batch = await repo.idle_since(cutoff, limit=_BATCH)
        if not batch:
            return removed
        await provider.delete_threads([thread_id_for(row) for row in batch])
        await repo.delete(batch)
        removed += len(batch)


async def purge_memory(db: AsyncSession, *, now: datetime | None = None) -> int:
    """Delete expired long-term memory items. Returns how many were removed; the caller commits."""
    purged = await purge_expired(db, now)
    logger.info("memory purge expired_items=%d", purged)
    return purged


async def purge_ambient(db: AsyncSession, settings_, *, now: datetime | None = None) -> tuple[int, int, int]:
    """Apply the retention windows of recommendations and reports. Returns (recommendations, run markers, reports); the caller commits."""
    clock = (lambda: now) if now is not None else utcnow
    recs, runs = await RecommendationService(db, clock=clock).purge(settings_.AI_RECOMMENDER_RETENTION_DAYS)
    reports = await ReportService(db, clock=clock).purge(settings_.AI_REPORTS_RETENTION_DAYS)
    logger.info("ambient purge recommendations=%d run_markers=%d reports=%d", recs, runs, reports)
    return recs, runs, reports


async def purge_mcp_audit(db: AsyncSession, *, retention_days: int, now: datetime | None = None) -> int:
    """Delete MCP tool-call audit rows past their retention window. Returns how many; the caller commits."""
    removed = await purge_expired_tool_calls(db, retention_days=retention_days, now=now or datetime.now(timezone.utc))
    logger.info("mcp audit purge removed=%d", removed)
    return removed


async def _run() -> tuple[int, int]:
    """(conversations removed, expired memory items removed)."""
    provider = CheckpointerProvider()
    await provider.start()
    try:
        async with AsyncSessionLocal() as session:
            removed = await prune_conversations(
                session, provider, retention_days=get_ai_settings().AI_CONVERSATION_RETENTION_DAYS
            )
            purged = await purge_memory(session)
            await purge_history(session, get_ai_settings())  # stored answers: retention, orphans, or all when the feature is off
            await purge_ambient(session, get_ai_settings())  # recommendations and reports past their retention window
            await purge_mcp_audit(session, retention_days=settings.MCP_AUDIT_RETENTION_DAYS)
            await session.commit()
            return removed, purged
    finally:
        await provider.stop()


def main() -> None:
    configure_logging(settings.LOG_LEVEL, json_logs=settings.LOG_JSON)
    removed, purged = asyncio.run(_run())
    logger.info("conversation maintenance removed=%d memory_items_purged=%d", removed, purged)


if __name__ == "__main__":
    main()
