"""mcp_tool_calls: one audit row per MCP tool call (outcome, duration, argument keys and digest; never raw arguments)

Revision ID: 2026121903
Revises: 2026121902
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "2026121903"
down_revision: Union[str, None] = "2026121902"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "mcp_tool_calls"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("household_id", sa.String(length=64), nullable=False),
        sa.Column("client_id", sa.String(length=64), nullable=False),
        sa.Column("client_name", sa.String(length=64), nullable=True),
        sa.Column("token_id", sa.String(length=64), nullable=False),
        sa.Column("tool", sa.String(length=64), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("arg_keys_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("args_digest", sa.String(length=64), nullable=False),
    )
    op.create_index("ix_mcp_tool_calls_user_created", TABLE, ["user_id", sa.text("created_at DESC")])
    op.create_index("ix_mcp_tool_calls_household_created", TABLE, ["household_id", sa.text("created_at DESC")])
    op.create_index("ix_mcp_tool_calls_created_at", TABLE, ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_mcp_tool_calls_created_at", table_name=TABLE)
    op.drop_index("ix_mcp_tool_calls_household_created", table_name=TABLE)
    op.drop_index("ix_mcp_tool_calls_user_created", table_name=TABLE)
    op.drop_table(TABLE)
