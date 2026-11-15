"""The `assistant_messages` table: one row per answered turn, masked, with a retention clock."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.types import GUID


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AssistantMessage(Base):
    """
    One question and the answer it got.

    `question` and `answer_json` hold **masked** text only: the guard's tokens turned into `[hidden ...]` placeholders and
    anything personal that slipped into a reply redacted. The PII vault is never read or written here, so a stored
    value can never be restored later.

    `user_id` and `household_id` are copied from the conversation so every query can scope by owner without a join, and
    so an erasure by user is one statement. The foreign key cascades (a pruned conversation takes its messages with
    it); the maintenance sweep also removes orphans, for databases that do not enforce foreign keys.
    """

    __tablename__ = "assistant_messages"
    __table_args__ = (
        Index("ix_assistant_messages_conv_created", "conversation_id", "created_at"),
        Index("ix_assistant_messages_user_created", "user_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: uuid.uuid4().hex)
    conversation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("assistant_conversations.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    household_id: Mapped[str] = mapped_column(String(64), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    # The five answer fields (observation, explanation, recommendation, estimated_impact, data_time) as JSON.
    answer_json: Mapped[str] = mapped_column(Text, nullable=False)
    route: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[str] = mapped_column(String(8), nullable=False)
    fallback_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=utcnow, nullable=False
    )
