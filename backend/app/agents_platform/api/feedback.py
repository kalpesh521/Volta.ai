"""
Answer feedback: the thumbs on each Suryaa answer.

  POST /v2/assistant/conversations/{id}/feedback    rate one answer (up or down, with an optional reason and comment)

Owner-scoped like history: a conversation that does not exist or belongs to another user is a 404. Idempotent per answer:
posting again replaces the earlier rating. Works whether or not history is stored (it is keyed by the answer's request id).
Rate limited like the other assistant writes.

Do not add `from __future__ import annotations` in this file (slowapi cannot resolve postponed annotations).
"""
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.history.feedback import FeedbackStore
from app.agents_platform.history.schemas import FeedbackIn, FeedbackOut
from app.ai.config import ai_settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.rate_limit import limiter
from app.models.user import User

router = APIRouter(prefix="/v2/assistant/conversations", tags=["assistant-feedback"])


def get_feedback_store(db: AsyncSession = Depends(get_db)) -> FeedbackStore:
    return FeedbackStore(db)


@router.post("/{conversation_id}/feedback", response_model=FeedbackOut, summary="Rate one of Suryaa's answers")
@limiter.limit(ai_settings.RATE_LIMIT_ASSISTANT)
async def rate_answer(
    request: Request,
    payload: Annotated[FeedbackIn, Body()],
    conversation_id: str = Path(min_length=1, max_length=64, description="Conversation id"),
    user: User = Depends(get_current_user),
    store: FeedbackStore = Depends(get_feedback_store),
) -> FeedbackOut:
    return await store.rate(user.id, conversation_id, payload)
