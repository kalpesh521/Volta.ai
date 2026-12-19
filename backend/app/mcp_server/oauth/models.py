"""
Tables of the MCP OAuth authorization server (migration 2026121902).

* `mcp_oauth_clients`: one row per dynamically registered client (RFC 7591). No client secret is stored: a confidential
  client's secret is derived from its id with a server key (see `credentials.ClientSecretDeriver`).
* `mcp_oauth_grants`: one row per connection = (user, home, client) with the scopes the user approved. Revoking a grant
  ends the connection: its refresh tokens stop working and its live access tokens are refused at once.
* `mcp_oauth_refresh_tokens`: rotating refresh tokens. Only the SHA-256 of a token is stored. `used_at` marks a token
  that was exchanged; presenting it again is treated as theft and revokes the whole grant.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.types import GUID

CLIENT_ID_MAX = 64
CLIENT_NAME_MAX = 100
URI_MAX = 2000
SCOPE_MAX = 255
HASH_HEX_LEN = 64
REVOKE_REASON_MAX = 16


class McpOAuthClient(Base):
    __tablename__ = "mcp_oauth_clients"

    client_id: Mapped[str] = mapped_column(String(CLIENT_ID_MAX), primary_key=True)
    client_name: Mapped[str | None] = mapped_column(String(CLIENT_NAME_MAX), nullable=True)
    client_uri: Mapped[str | None] = mapped_column(String(URI_MAX), nullable=True)
    redirect_uris: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    grant_types: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    scope: Mapped[str] = mapped_column(String(SCOPE_MAX), nullable=False)
    token_endpoint_auth_method: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Keyed hash of the registering IP: lets an operator spot a registration flood without storing addresses.
    registered_ip_hash: Mapped[str | None] = mapped_column(String(HASH_HEX_LEN), nullable=True)


class McpOAuthGrant(Base):
    __tablename__ = "mcp_oauth_grants"
    __table_args__ = (Index("ix_mcp_oauth_grants_user_active", "user_id", "revoked_at"),)

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    household_id: Mapped[str] = mapped_column(String(64), nullable=False)
    client_id: Mapped[str] = mapped_column(
        String(CLIENT_ID_MAX), ForeignKey("mcp_oauth_clients.client_id", ondelete="CASCADE"), nullable=False, index=True
    )
    scopes: Mapped[str] = mapped_column(String(SCOPE_MAX), nullable=False)  # space-separated, sorted
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(String(REVOKE_REASON_MAX), nullable=True)

    @property
    def scope_list(self) -> list[str]:
        return self.scopes.split()

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None


class McpOAuthRefreshToken(Base):
    __tablename__ = "mcp_oauth_refresh_tokens"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    grant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("mcp_oauth_grants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(HASH_HEX_LEN), unique=True, nullable=False)
    # The token this one was rotated from (None for the first token of a grant).
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("mcp_oauth_refresh_tokens.id", ondelete="SET NULL"), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
