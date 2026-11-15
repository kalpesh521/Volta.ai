"""The `reports` table."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, Index, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.types import GUID


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ReportRow(Base):
    __tablename__ = "reports"
    __table_args__ = (
        # One report per home and period: what makes a run idempotent, and closes the race between two runs.
        UniqueConstraint("household_id", "period_kind", "period_start", name="uq_report_home_period"),
        Index("ix_reports_scope_period", "user_id", "household_id", "period_end"),
        Index("ix_reports_created", "created_at"),  # the retention sweep
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    household_id: Mapped[str] = mapped_column(String(64), nullable=False)
    period_kind: Mapped[str] = mapped_column(String(8), nullable=False)  # weekly | monthly
    period_key: Mapped[str] = mapped_column(String(10), nullable=False)  # 2026-W46 | 2026-10
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(String(40), nullable=False)
    body_json: Mapped[str] = mapped_column(Text, nullable=False)
    html: Mapped[str] = mapped_column(Text, nullable=False)
    plain_text: Mapped[str] = mapped_column(Text, nullable=False)
    narration: Mapped[str] = mapped_column(String(16), nullable=False, default="deterministic", server_default="deterministic")
    unverified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=_utcnow, nullable=False
    )
