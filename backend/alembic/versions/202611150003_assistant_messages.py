"""assistant_messages: stored, masked conversation history (tracker 3.7, off until AI_HISTORY_STORE_ANSWERS)

The table is created whether or not the feature is on; with the flag off nothing is ever written to it.

Revision ID: 202611150003
Revises: 202611150002
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "202611150003"
down_revision: Union[str, None] = "202611150002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "assistant_messages",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.String(length=64),
            sa.ForeignKey("assistant_conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("household_id", sa.String(length=64), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer_json", sa.Text(), nullable=False),
        sa.Column("route", sa.String(length=16), nullable=False),
        sa.Column("confidence", sa.String(length=8), nullable=False),
        sa.Column("fallback_reason", sa.String(length=64), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_assistant_messages_conv_created", "assistant_messages", ["conversation_id", "created_at"])
    op.create_index("ix_assistant_messages_user_created", "assistant_messages", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_assistant_messages_user_created", table_name="assistant_messages")
    op.drop_index("ix_assistant_messages_conv_created", table_name="assistant_messages")
    op.drop_table("assistant_messages")
