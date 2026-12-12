"""
User model.

`hashed_password` is nullable because OAuth-only users (e.g. signed up via
Google) never set a password - password login stays disabled for them until
they explicitly set one via a "set password" flow.
"""
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, String, func, true
from app.core.types import GUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.auth_provider import AuthProvider
    from app.models.email_verification_token import EmailVerificationToken
    from app.models.password_reset_token import PasswordResetToken
    from app.models.refresh_token import RefreshToken


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    # Required on password signup; for OAuth we store Google's name (or email local-part fallback).
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    hashed_password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Which daily AI token budget applies: "free" or "plus" (see app/agents_platform/budgets/tiers.py).
    plan_tier: Mapped[str] = mapped_column(String(16), default="free", server_default="free", nullable=False)
    # Set when the user proves they own the address (the emailed link) or when Google vouched for it at sign-in.
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Whether the weekly and monthly report is emailed. Every report email carries a one-click way to turn this off.
    email_reports_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true(), nullable=False)
    # Whether Suryaa saves this user's chats in the conversation history (masked, AI_HISTORY_RETENTION_DAYS). On by
    # default; off stops new saves only. Settings > Privacy & data, `PUT /v2/assistant/conversations/settings`.
    assistant_history_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    @property
    def email_verified(self) -> bool:
        return self.email_verified_at is not None

    auth_providers: Mapped[list["AuthProvider"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    password_reset_tokens: Mapped[list["PasswordResetToken"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    email_verification_tokens: Mapped[list["EmailVerificationToken"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
