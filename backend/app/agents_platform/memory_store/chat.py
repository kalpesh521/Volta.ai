"""
The chat's door into long-term memory: one object per request, bound to that request's database session.

    facts        read the items the answer model may see (never raises: memory is a help, not a dependency)
    mark_used    record that items were shown to the model (never raises)
    remember     the "remember that ..." command, for the Memory agent

Reads and bookkeeping run inside a savepoint, so a failing statement cannot poison the request's transaction (on
Postgres a failed statement aborts it, and the conversation row and the device proposals share that transaction).
`remember` is not wrapped: a save that fails must be reported as a failure, never as success.
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.memory_store.facts import MEMORY_KEY, memory_facts
from app.agents_platform.memory_store.service import MemoryService, RememberOutcome, mark_used
from app.ai.config import AISettings

logger = logging.getLogger("volta.agents.memory")


def memory_item_ids(memory: Mapping[str, Any]) -> list[str]:
    """The row ids inside a `memory_facts` block."""
    block = memory.get(MEMORY_KEY)
    items = block.get("items") if isinstance(block, Mapping) else None
    return [str(item["id"]) for item in items or () if "id" in item]


class ChatMemory:
    def __init__(self, db: AsyncSession, settings: AISettings) -> None:
        self._db = db
        self._settings = settings

    async def facts(self, user_id: uuid.UUID, household_id: str) -> dict[str, Any]:
        """The compact memory block for this user and home, or `{}` (also when memory cannot be read)."""
        try:
            async with self._db.begin_nested():
                return await memory_facts(self._db, user_id, household_id, settings=self._settings)
        except Exception:
            logger.warning("memory read failed; answering without it", exc_info=True)
            return {}

    async def mark_used(self, ids: Sequence[str], *, user_id: uuid.UUID, household_id: str) -> None:
        if not ids:
            return
        try:
            async with self._db.begin_nested():
                await mark_used(self._db, ids, user_id=user_id, household_id=household_id)
        except Exception:
            logger.warning("memory mark_used failed", exc_info=True)

    async def remember(self, user_id: uuid.UUID, household_id: str, question: str) -> RememberOutcome | None:
        return await MemoryService(self._db, self._settings).handle_remember_command(user_id, household_id, question)
