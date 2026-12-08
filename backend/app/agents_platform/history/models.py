"""The `assistant_messages` table: one row per answered turn, masked, with a retention clock."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint, func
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
    # The answer as JSON: format, summary, observation, explanation, recommendation, estimated_impact, data_time.
    # Rows stored before `format` and `summary` existed hold only the last five; readers default the others.
    answer_json: Mapped[str] = mapped_column(Text, nullable=False)
    route: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[str] = mapped_column(String(8), nullable=False)
    fallback_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=utcnow, nullable=False
    )


class AssistantFeedback(Base):
    """
    A thumbs up or down on one answer, from the user who got it. One row per answer: rating again replaces it.

    Keyed by the answer's request id (`meta.request_id` in the response, `request_id` on a stored message), so feedback
    works whether or not history is stored. `comment` is sanitised like stored history (no personal data kept). The
    conversation foreign key cascades, and erasure and the history sweep remove rows too, for databases that do not
    enforce foreign keys.
    """

    __tablename__ = "assistant_feedback"
    __table_args__ = (
        UniqueConstraint("conversation_id", "message_id", name="uq_assistant_feedback_message"),
        Index("ix_assistant_feedback_user_created", "user_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: uuid.uuid4().hex)
    conversation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("assistant_conversations.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    message_id: Mapped[str] = mapped_column(String(64), nullable=False)
    rating: Mapped[str] = mapped_column(String(8), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=utcnow, onupdate=utcnow, nullable=False
    )
