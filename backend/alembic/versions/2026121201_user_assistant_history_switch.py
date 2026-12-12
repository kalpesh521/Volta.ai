"""users.assistant_history_enabled: the per-user "Save my Suryaa chats" switch (on by default)

Revision ID: 2026121201
Revises: 2026120801
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "2026121201"
down_revision: Union[str, None] = "2026120801"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("assistant_history_enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("users", "assistant_history_enabled")
