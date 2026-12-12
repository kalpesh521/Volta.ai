"""
Conversation history: the chat screen's list of earlier conversations, owner-scoped.

  GET    /v2/assistant/conversations                       the caller's conversations that have stored turns (?household_id=)
  GET    /v2/assistant/conversations/export                everything stored for the caller, as a JSON download
  GET    /v2/assistant/conversations/{id}/messages         the turns of one conversation, oldest first
  DELETE /v2/assistant/conversations/{id}                  hard delete one conversation: turns, row and checkpoints
  DELETE /v2/assistant/conversations                       hard delete all of the caller's conversations
  GET    /v2/assistant/conversations/settings              the caller's "Save my Suryaa chats" switch
  PUT    /v2/assistant/conversations/settings              turn it on or off (off stops new saves only)

ON by default (decision Y10, 2026-12-12: saved like ChatGPT/Gemini/Claude, masked, 30 days, with a per-user off switch,
delete and export). With the server switch `AI_HISTORY_STORE_ANSWERS=false` every endpoint except `/settings` answers
404 `history_disabled` and nothing is stored. A conversation id that does not exist or belongs to another user is a 404,
never a 403, so ids cannot be probed.

The export and both deletes are rate limited like the other writes (`RATE_LIMIT_ASSISTANT`): they are the expensive and the
destructive calls. Plain reads are not, as with the memory endpoints.

Do not add `from __future__ import annotations` in this file (the other routers here avoid it for slowapi).
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents_platform.history.schemas import (
    ConversationListOut,
    HistoryDeleteOut,
    HistoryExportOut,
    HistorySettingsIn,
    HistorySettingsOut,
    MessagesOut,
)
from app.agents_platform.history.service import HistoryStore
from app.ai.checkpointer import checkpointer_provider
from app.ai.config import AISettings, ai_settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.rate_limit import limiter
from app.models.user import User
from app.modules.assistant.deps import get_assistant_settings

router = APIRouter(prefix="/v2/assistant/conversations", tags=["assistant-history"])

ConversationId = Path(min_length=1, max_length=64, description="Conversation id")


def get_history_store(
    db: AsyncSession = Depends(get_db), settings: AISettings = Depends(get_assistant_settings)
) -> HistoryStore:
    return HistoryStore(db, settings, delete_threads=checkpointer_provider.delete_threads)


@router.get("", response_model=ConversationListOut, summary="The caller's earlier conversations")
async def list_conversations(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    household_id: str | None = Query(
        default=None,
        max_length=64,
        description="Only this home's conversations. Omit for all of them. Another user's home simply matches nothing.",
    ),
    user: User = Depends(get_current_user),
    store: HistoryStore = Depends(get_history_store),
) -> ConversationListOut:
    conversations = await store.list_conversations(
        user.id, limit=limit, offset=offset, household_id=(household_id or "").strip() or None
    )
    return ConversationListOut(
        conversations=conversations,
        count=len(conversations),
        retention_days=store.retention_days,
        save_chats=user.assistant_history_enabled,
    )


def _settings_out(user: User, store: HistoryStore) -> HistorySettingsOut:
    return HistorySettingsOut(
        save_chats=user.assistant_history_enabled, available=store.enabled, retention_days=store.retention_days
    )


@router.get("/settings", response_model=HistorySettingsOut, summary="Whether Suryaa saves the caller's chats")
async def get_history_settings(
    user: User = Depends(get_current_user), store: HistoryStore = Depends(get_history_store)
) -> HistorySettingsOut:
    return _settings_out(user, store)


@router.put("/settings", response_model=HistorySettingsOut, summary="Turn saving of the caller's chats on or off")
@limiter.limit(ai_settings.RATE_LIMIT_ASSISTANT)
async def put_history_settings(
    request: Request,
    response: Response,
    data: HistorySettingsIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    store: HistoryStore = Depends(get_history_store),
) -> HistorySettingsOut:
    # Off stops new saves only: what is saved stays until it expires or the user deletes it (the list says so).
    user.assistant_history_enabled = data.save_chats
    await db.commit()
    await db.refresh(user)
    return _settings_out(user, store)


@router.get("/export", response_model=HistoryExportOut, summary="Download everything stored for the caller")
@limiter.limit(ai_settings.RATE_LIMIT_ASSISTANT)
async def export_history(
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    store: HistoryStore = Depends(get_history_store),
) -> HistoryExportOut:
    conversations = await store.export(user.id)
    response.headers["Content-Disposition"] = 'attachment; filename="suryaa-history.json"'
    response.headers["Cache-Control"] = "no-store"
    return HistoryExportOut(
        exported_at=datetime.now(timezone.utc), retention_days=store.retention_days, conversations=conversations
    )


@router.get("/{conversation_id}/messages", response_model=MessagesOut, summary="One conversation's stored turns")
async def conversation_messages(
    conversation_id: str = ConversationId,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    store: HistoryStore = Depends(get_history_store),
) -> MessagesOut:
    return await store.messages(user.id, conversation_id, limit=limit, offset=offset)


@router.delete("/{conversation_id}", response_model=HistoryDeleteOut, summary="Delete one conversation for good")
@limiter.limit(ai_settings.RATE_LIMIT_ASSISTANT)
async def delete_conversation(
    request: Request,
    response: Response,
    conversation_id: str = ConversationId,
    user: User = Depends(get_current_user),
    store: HistoryStore = Depends(get_history_store),
) -> HistoryDeleteOut:
    return await store.delete_conversation(user.id, conversation_id)


@router.delete("", response_model=HistoryDeleteOut, summary="Delete all of the caller's conversations for good")
@limiter.limit(ai_settings.RATE_LIMIT_ASSISTANT)
async def delete_all_conversations(
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    store: HistoryStore = Depends(get_history_store),
) -> HistoryDeleteOut:
    return await store.delete_all(user.id)
