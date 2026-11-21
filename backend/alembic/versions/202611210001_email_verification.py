"""email: users.email_verified_at, users.email_reports_enabled, email_verification_tokens (docs/multi-agent/22-email.md)

Existing users that signed in with Google are marked verified (the provider vouched for the address); password users are not,
and can verify from the emailed link. Everyone starts with report emails on (each report email can switch them off).

Revision ID: 202611210001
Revises: 202611150003
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "202611210001"
down_revision: Union[str, None] = "202611150003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("email_reports_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.execute(
        "UPDATE users SET email_verified_at = created_at "
        "WHERE id IN (SELECT user_id FROM auth_providers WHERE provider = 'google')"
    )
    op.create_table(
        "email_verification_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_email_verification_tokens_user_id", "email_verification_tokens", ["user_id"])
    op.create_index("ix_email_verification_tokens_token_hash", "email_verification_tokens", ["token_hash"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_email_verification_tokens_token_hash", table_name="email_verification_tokens")
    op.drop_index("ix_email_verification_tokens_user_id", table_name="email_verification_tokens")
    op.drop_table("email_verification_tokens")
    op.drop_column("users", "email_reports_enabled")
    op.drop_column("users", "email_verified_at")
