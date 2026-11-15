"""API shapes for the history endpoints."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class AnswerFieldsOut(BaseModel):
    observation: str
    explanation: str
    recommendation: str
    estimated_impact: str
    data_time: str


class MessageOut(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    content: str  # plain text: the masked question, or the answer's four fields joined
    created_at: datetime
    answer: AnswerFieldsOut | None = None  # assistant messages only
    route: str | None = None
    confidence: str | None = None
    fallback_reason: str | None = None


class ConversationSummaryOut(BaseModel):
    id: str
    household_id: str
    title: str  # the first question, shortened
    turns: int
    created_at: datetime
    last_active_at: datetime


class ConversationListOut(BaseModel):
    conversations: list[ConversationSummaryOut]
    count: int
    retention_days: int


class MessagesOut(BaseModel):
    conversation_id: str
    household_id: str
    messages: list[MessageOut]
    turns: int
    retention_days: int


class HistoryExportOut(BaseModel):
    exported_at: datetime
    retention_days: int
    conversations: list[MessagesOut]


class HistoryDeleteOut(BaseModel):
    deleted_conversations: int
    deleted_messages: int
