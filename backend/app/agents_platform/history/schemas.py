"""API shapes for the history endpoints."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.modules.assistant.domain.answer_format import LEGACY_FORMAT, AnswerFormat

FeedbackRating = Literal["up", "down"]
FeedbackReason = Literal["wrong_numbers", "didnt_answer", "too_long", "other"]
FEEDBACK_COMMENT_CHARS = 500


class AnswerFieldsOut(BaseModel):
    # A row stored before formats existed has no `format` or `summary`: it reads as the four-section answer it was.
    format: AnswerFormat = LEGACY_FORMAT
    summary: str = ""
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
    request_id: str | None = None  # assistant messages: the id to send feedback for
    feedback: FeedbackRating | None = None  # assistant messages: the caller's own rating, if any


class FeedbackIn(BaseModel):
    message_id: str = Field(
        pattern=r"^[A-Za-z0-9._\-]{1,64}$",
        description="The answer's request id: `meta.request_id` of the response, or `request_id` of a stored message.",
    )
    rating: FeedbackRating
    reason: FeedbackReason | None = Field(default=None, description="Why an answer was not helpful (thumbs down).")
    comment: str | None = Field(default=None, max_length=FEEDBACK_COMMENT_CHARS)

    @field_validator("comment", mode="before")
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        if isinstance(value, str):
            value = " ".join(value.split())
            return value or None
        return value


class FeedbackOut(BaseModel):
    conversation_id: str
    message_id: str
    rating: FeedbackRating
    reason: FeedbackReason | None = None
    comment: str | None = None
    updated_at: datetime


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
    save_chats: bool = True  # the caller's own switch; False = new chats are not added


class HistorySettingsIn(BaseModel):
    save_chats: bool


class HistorySettingsOut(HistorySettingsIn):
    available: bool  # False when the server does not store history at all (AI_HISTORY_STORE_ANSWERS=false)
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
