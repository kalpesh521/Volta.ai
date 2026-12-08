"""assistant: assistant_feedback (thumbs up/down on one answer, app/agents_platform/history)

Revision ID: 2026120407
Revises: 2026120406
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "2026120407"
down_revision: Union[str, None] = "2026120406"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "assistant_feedback",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.String(length=64),
            sa.ForeignKey("assistant_conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("message_id", sa.String(length=64), nullable=False),
        sa.Column("rating", sa.String(length=8), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("conversation_id", "message_id", name="uq_assistant_feedback_message"),
    )
    op.create_index("ix_assistant_feedback_user_created", "assistant_feedback", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_assistant_feedback_user_created", table_name="assistant_feedback")
    op.drop_table("assistant_feedback")
