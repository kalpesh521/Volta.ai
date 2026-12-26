"""
`home_data_connections`: where one home's live data comes from.

No row means the home runs on the simulator ("Demo data"). A row with a real provider makes the connector worker
(`app.workers.connectors`) poll that vendor, or makes the webhook endpoint accept pushes for the home, and takes the
home off the simulator's list (`GET /energy/onboarding-profiles`) so two producers never write the same household.

Secrets: `encrypted_credentials` is AES-GCM sealed (`app.connectors.secrets`) and is never returned by an API or
logged. `webhook_token_hash` is the SHA-256 hex digest of the push token; the token itself is shown once.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.types import GUID

STATUS_ACTIVE = "active"
STATUS_ERROR = "error"
STATUS_AUTH_FAILED = "auth_failed"
STATUS_PAUSED = "paused"
STATUSES = (STATUS_ACTIVE, STATUS_ERROR, STATUS_AUTH_FAILED, STATUS_PAUSED)

# A real connection in one of these states owns the household: the simulator leaves it alone.
LIVE_STATUSES = (STATUS_ACTIVE, STATUS_ERROR)
# The worker polls connections in these states (an `error` one with backoff). auth_failed waits for the user.
POLLED_STATUSES = (STATUS_ACTIVE, STATUS_ERROR)

LAST_ERROR_MAX = 200


class HomeDataConnection(Base):
    __tablename__ = "home_data_connections"
    __table_args__ = (Index("ix_home_data_connections_due", "status", "next_attempt_at"),)

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    # One connection per home. Deleting the home (or the account) deletes it.
    household_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("solar_systems.household_id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    provider: Mapped[str] = mapped_column(String(20), nullable=False)  # simulator | solaredge | fronius | webhook
    # base64(nonce || AES-GCM ciphertext) of the credentials JSON; NULL for providers without credentials (webhook).
    encrypted_credentials: Mapped[str | None] = mapped_column(Text, nullable=True)
    # SHA-256 hex of the webhook push token. The token itself is never stored.
    webhook_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=STATUS_ACTIVE)
    capabilities: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    counter_state: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    poll_interval_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # When the worker may poll next: last attempt + interval, or + backoff after a failure. NULL = not polled.
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Short, user-safe text. Never a secret, never a raw vendor body.
    last_error: Mapped[str | None] = mapped_column(String(LAST_ERROR_MAX), nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # IANA zone looked up from the home's onboarding location when the connection was saved ("today" sums reset at
    # its midnight). NULL (rows saved before the lookup existed, or the lookup failed): CONNECTOR_DEFAULT_TIMEZONE.
    timezone: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
