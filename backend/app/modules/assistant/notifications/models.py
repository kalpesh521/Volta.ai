"""In-app notifications (the table behind the bell and the WebSocket feed). Moved here from the Device Action package in Phase 4 (tracker 4.6); the table is unchanged."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.types import GUID
from app.modules.assistant.domain.alerts import DEDUPED_ALERT_KINDS

# One open (unread) alert per home and kind, enforced by the database so two writers (the alert worker and a manual
# "Check now") cannot both insert one. Only the built-in alert kinds without a ref_id: a user rule's notification (ref_id
# = the rule) may share a kind and may have several unread rows.
_OPEN_ALERT_WHERE = text(
    "read_at IS NULL AND ref_id IS NULL AND kind IN (" + ", ".join(f"'{kind}'" for kind in DEDUPED_ALERT_KINDS) + ")"
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class HomeNotification(Base):
    __tablename__ = "home_notifications"
    __table_args__ = (
        Index(
            "uq_home_notifications_open_alert",
            "household_id",
            "kind",
            unique=True,
            postgresql_where=_OPEN_ALERT_WHERE,
            sqlite_where=_OPEN_ALERT_WHERE,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False, index=True)
    household_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="info")
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    body: Mapped[str] = mapped_column(String(500), nullable=False)
    ref_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    email_status: Mapped[str] = mapped_column(String(16), nullable=False, default="skipped")
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=_utcnow, nullable=False
    )


class HomeAlertState(Base):
    """The alert evaluator's memory for one home (`domain/alerts.AlertState` as JSON): pending timers, latches, cooldowns."""

    __tablename__ = "home_alert_states"

    household_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    state: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class NotificationPreference(Base):
    """
    One user's notification choices: per category in-app / email, and quiet hours (HH:MM, Asia/Kolkata).
    Critical alerts ignore all of it. A user without a row has the defaults of `notifications/preferences.py`.
    """

    __tablename__ = "notification_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    categories: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    quiet_start: Mapped[str | None] = mapped_column(String(5), nullable=True)
    quiet_end: Mapped[str | None] = mapped_column(String(5), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=_utcnow, onupdate=_utcnow, nullable=False
    )
