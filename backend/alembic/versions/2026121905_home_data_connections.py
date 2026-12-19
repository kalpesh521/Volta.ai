"""home_data_connections: where a home's live data comes from (simulator, SolarEdge, Fronius, webhook), with encrypted
credentials, the webhook token digest, health and the normalizer's per-connection counter state

Revision ID: 2026121905
Revises: 2026121904
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "2026121905"
down_revision: Union[str, None] = "2026121904"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "home_data_connections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("household_id", sa.String(length=64), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("encrypted_credentials", sa.Text(), nullable=True),
        sa.Column("webhook_token_hash", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("capabilities", sa.JSON(), nullable=True),
        sa.Column("counter_state", sa.JSON(), nullable=True),
        sa.Column("poll_interval_s", sa.Integer(), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=200), nullable=True),
        sa.Column("consecutive_failures", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["household_id"], ["solar_systems.household_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_home_data_connections_household_id", "home_data_connections", ["household_id"], unique=True
    )
    op.create_index(
        "ix_home_data_connections_webhook_token_hash", "home_data_connections", ["webhook_token_hash"], unique=True
    )
    op.create_index("ix_home_data_connections_due", "home_data_connections", ["status", "next_attempt_at"])


def downgrade() -> None:
    op.drop_index("ix_home_data_connections_due", table_name="home_data_connections")
    op.drop_index("ix_home_data_connections_webhook_token_hash", table_name="home_data_connections")
    op.drop_index("ix_home_data_connections_household_id", table_name="home_data_connections")
    op.drop_table("home_data_connections")
