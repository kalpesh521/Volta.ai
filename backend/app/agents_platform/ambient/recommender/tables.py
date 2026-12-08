"""The `recommendations` and `recommender_runs` tables."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.types import GUID


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RecommendationRow(Base):
    __tablename__ = "recommendations"
    __table_args__ = (
        # A run can never store the same advice twice (also closes the race between two workers on one home).
        UniqueConstraint("household_id", "run_key", "dedupe_key", name="uq_recommendation_run_advice"),
        Index("ix_recommendations_scope_created", "user_id", "household_id", "created_at"),
        Index("ix_recommendations_dedupe", "household_id", "dedupe_key", "created_at"),
        Index("ix_recommendations_created", "created_at"),  # the retention sweep
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    household_id: Mapped[str] = mapped_column(String(64), nullable=False)
    run_key: Mapped[str] = mapped_column(String(24), nullable=False)  # "2026-11-14" or "2026-11-14:event"
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)  # optimizer | forecast | history
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    body: Mapped[str] = mapped_column(String(600), nullable=False)
    narration: Mapped[str] = mapped_column(String(16), nullable=False, default="deterministic", server_default="deterministic")
    impact_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}", server_default="{}")
    unverified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    facts_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}", server_default="{}")
    dedupe_key: Mapped[str] = mapped_column(String(32), nullable=False)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="new", server_default="new")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=_utcnow, nullable=False
    )
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # "Remind me later": hidden from the open list until this moment (it is still `seen`, never dismissed).
    snooze_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RecommenderRun(Base):
    """One finished run for a home and a run key. Its existence is what makes a run idempotent."""

    __tablename__ = "recommender_runs"
    __table_args__ = (UniqueConstraint("household_id", "run_key", name="uq_recommender_run"),)

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    household_id: Mapped[str] = mapped_column(String(64), nullable=False)
    run_key: Mapped[str] = mapped_column(String(24), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)  # generated | empty | no_data
    produced: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=_utcnow, nullable=False
    )
