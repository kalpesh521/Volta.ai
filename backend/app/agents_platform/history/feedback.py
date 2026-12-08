"""
Answer feedback: one thumbs up or down per answer, from the user who got it.

* **Owner only.** The conversation must belong to the caller; an unknown or foreign id is the same 404 as history.
* **Idempotent.** One row per (conversation, answer). Rating again replaces the rating, reason and comment.
* **Independent of stored history.** It is keyed by the answer's request id, which every response carries, so it works
  with `AI_HISTORY_STORE_ANSWERS` off. Only the rating, a fixed reason and a sanitised comment are kept, never the answer.
* **Feeds quality work, not the request.** Each rating is logged with its request id, so the online judge's samples and
  the request logs can be joined offline. There is no live hook into the judge sampler: it samples at answer time,
  before any feedback exists.
"""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.conversations import AssistantConversation, ConversationNotFoundError
from app.agents_platform.history.models import AssistantFeedback, utcnow
from app.agents_platform.history.schemas import FeedbackIn, FeedbackOut
from app.agents_platform.history.service import sanitize

logger = logging.getLogger("volta.agents.feedback")


class FeedbackStore:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def rate(self, user_id: uuid.UUID, conversation_id: str, payload: FeedbackIn) -> FeedbackOut:
        """Store (or replace) the caller's rating of one answer in a conversation they own."""
        owned = (
            await self._db.execute(
                select(AssistantConversation.id).where(
                    AssistantConversation.id == conversation_id, AssistantConversation.user_id == user_id
                )
            )
        ).scalar_one_or_none()
        if owned is None:
            raise ConversationNotFoundError()

        # A thumbs up has no "why not"; a reason sent with one is dropped rather than stored as a contradiction.
        reason = payload.reason if payload.rating == "down" else None
        comment = sanitize(payload.comment) if payload.comment else None
        row = (
            await self._db.execute(
                select(AssistantFeedback).where(
                    AssistantFeedback.conversation_id == conversation_id,
                    AssistantFeedback.message_id == payload.message_id,
                    AssistantFeedback.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            row = AssistantFeedback(
                conversation_id=conversation_id,
                user_id=user_id,
                message_id=payload.message_id,
                rating=payload.rating,
                reason=reason,
                comment=comment,
            )
            self._db.add(row)
        else:
            row.rating, row.reason, row.comment, row.updated_at = payload.rating, reason, comment, utcnow()
        await self._db.flush()
        logger.info(
            "assistant feedback request_id=%s conversation=%s rating=%s reason=%s",
            payload.message_id,
            conversation_id,
            payload.rating,
            reason or "-",
        )
        return FeedbackOut(
            conversation_id=conversation_id,
            message_id=row.message_id,
            rating=row.rating,  # type: ignore[arg-type]
            reason=row.reason,  # type: ignore[arg-type]
            comment=row.comment,
            updated_at=row.updated_at,
        )
