"""
Conversation history against a real Postgres (opt-in): the foreign key cascade, the retention SQL on timestamptz, and the
window-function query behind the conversation list.

    TEST_POSTGRES_URL=postgresql+asyncpg://volta:volta@localhost:5434/<scratch db> pytest tests/test_history_postgres.py

The database must be migrated to head (`alembic upgrade head`). These tests commit and delete what they inserted: use a
scratch database, never a development one.
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.agents_platform.conversations import AssistantConversation, ConversationRef
from app.agents_platform.history.models import AssistantMessage
from app.agents_platform.history.service import HistoryStore, purge_history
from app.ai.config import AISettings

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL", "")
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="TEST_POSTGRES_URL is not set")
ANSWER = {"observation": "o", "explanation": "e", "recommendation": "r", "estimated_impact": "i", "data_time": "t"}


def settings(**overrides) -> AISettings:
    return AISettings(_env_file=None, **{"AI_HISTORY_STORE_ANSWERS": True, **overrides})


async def test_the_cascade_the_list_the_retention_and_the_export_work_on_postgres():
    engine = create_async_engine(POSTGRES_URL)
    user = uuid.uuid4()
    now = datetime.now(timezone.utc)
    ids = [uuid.uuid4().hex, uuid.uuid4().hex]
    try:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            store = HistoryStore(db, settings())
            for conversation_id in ids:
                db.add(AssistantConversation(id=conversation_id, user_id=user, household_id="home_pg"))
            await db.flush()
            refs = [ConversationRef(i, user, "home_pg") for i in ids]
            for ref in refs:
                for question in ("first question", "second question"):
                    assert await store.record_turn(
                        ref, question=question, answer=ANSWER, route="single", confidence="high",
                        fallback_reason=None, request_id="r", guard_decision="allow",
                    )
            await db.commit()

        async with AsyncSession(engine, expire_on_commit=False) as db:
            store = HistoryStore(db, settings())
            listing = await store.list_conversations(user)
            assert sorted(c.id for c in listing) == sorted(ids)
            assert all(c.turns == 2 and c.title == "first question" for c in listing)
            exported = await store.export(user)
            assert len(exported) == 2 and all(len(c.messages) == 4 for c in exported)
            assert [m.role for m in exported[0].messages] == ["user", "assistant", "user", "assistant"]

            # Retention: age one conversation's rows past the cutoff and sweep.
            await db.execute(
                text("UPDATE assistant_messages SET created_at = :old WHERE conversation_id = :c"),
                {"old": now - timedelta(days=45), "c": ids[0]},
            )
            assert await purge_history(db, settings(), now=now) == 2
            remaining = (await db.execute(select(func.count()).select_from(AssistantMessage).where(AssistantMessage.user_id == user))).scalar_one()
            assert remaining == 2

            # The foreign key: deleting a conversation row takes its messages with it (no ORM cascade involved).
            await db.execute(delete(AssistantConversation).where(AssistantConversation.id == ids[1]))
            left = (await db.execute(select(func.count()).select_from(AssistantMessage).where(AssistantMessage.conversation_id == ids[1]))).scalar_one()
            assert left == 0, "ON DELETE CASCADE did not remove the messages"
            await db.commit()
    finally:
        async with AsyncSession(engine) as db:
            await db.execute(delete(AssistantMessage).where(AssistantMessage.user_id == user))
            await db.execute(delete(AssistantConversation).where(AssistantConversation.user_id == user))
            await db.commit()
        await engine.dispose()


async def test_the_flag_off_sweep_clears_everything_on_postgres():
    engine = create_async_engine(POSTGRES_URL)
    user = uuid.uuid4()
    conversation = uuid.uuid4().hex
    try:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            db.add(AssistantConversation(id=conversation, user_id=user, household_id="home_pg"))
            await db.flush()
            await HistoryStore(db, settings()).record_turn(
                ConversationRef(conversation, user, "home_pg"), question="q", answer=ANSWER, route="single",
                confidence="high", fallback_reason=None, request_id="r", guard_decision="allow",
            )
            await db.commit()
        async with AsyncSession(engine) as db:
            assert json.loads((await db.execute(select(AssistantMessage.answer_json).where(AssistantMessage.user_id == user))).scalar_one())
            await purge_history(db, settings(AI_HISTORY_STORE_ANSWERS=False))
            await db.commit()
            gone = (await db.execute(select(func.count()).select_from(AssistantMessage).where(AssistantMessage.user_id == user))).scalar_one()
            assert gone == 0
    finally:
        async with AsyncSession(engine) as db:
            await db.execute(delete(AssistantConversation).where(AssistantConversation.user_id == user))
            await db.commit()
        await engine.dispose()
