"""mcp oauth: mcp_oauth_clients, mcp_oauth_grants, mcp_oauth_refresh_tokens (app/mcp_server/oauth)

* mcp_oauth_clients: dynamically registered OAuth clients (RFC 7591). No client secret is stored.
* mcp_oauth_grants: one connection = (user, home, client) and the scopes the user approved; revoked_at ends it.
* mcp_oauth_refresh_tokens: rotating refresh tokens, SHA-256 only; used_at marks an exchanged token (reuse detection).

Revision ID: 2026121902
Revises: 2026121901
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "2026121902"
down_revision: Union[str, None] = "2026121901"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "mcp_oauth_clients",
        sa.Column("client_id", sa.String(length=64), primary_key=True),
        sa.Column("client_name", sa.String(length=100), nullable=True),
        sa.Column("client_uri", sa.String(length=2000), nullable=True),
        sa.Column("redirect_uris", sa.JSON(), nullable=False),
        sa.Column("grant_types", sa.JSON(), nullable=False),
        sa.Column("scope", sa.String(length=255), nullable=False),
        sa.Column("token_endpoint_auth_method", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("registered_ip_hash", sa.String(length=64), nullable=True),
    )
    op.create_table(
        "mcp_oauth_grants",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("household_id", sa.String(length=64), nullable=False),
        sa.Column(
            "client_id",
            sa.String(length=64),
            sa.ForeignKey("mcp_oauth_clients.client_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("scopes", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_reason", sa.String(length=16), nullable=True),
    )
    op.create_index("ix_mcp_oauth_grants_user_active", "mcp_oauth_grants", ["user_id", "revoked_at"])
    op.create_index("ix_mcp_oauth_grants_client_id", "mcp_oauth_grants", ["client_id"])
    op.create_table(
        "mcp_oauth_refresh_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "grant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("mcp_oauth_grants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column(
            "parent_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("mcp_oauth_refresh_tokens.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_mcp_oauth_refresh_tokens_grant_id", "mcp_oauth_refresh_tokens", ["grant_id"])
    op.create_index("ix_mcp_oauth_refresh_tokens_expires_at", "mcp_oauth_refresh_tokens", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_mcp_oauth_refresh_tokens_expires_at", table_name="mcp_oauth_refresh_tokens")
    op.drop_index("ix_mcp_oauth_refresh_tokens_grant_id", table_name="mcp_oauth_refresh_tokens")
    op.drop_table("mcp_oauth_refresh_tokens")
    op.drop_index("ix_mcp_oauth_grants_client_id", table_name="mcp_oauth_grants")
    op.drop_index("ix_mcp_oauth_grants_user_active", table_name="mcp_oauth_grants")
    op.drop_table("mcp_oauth_grants")
    op.drop_table("mcp_oauth_clients")
