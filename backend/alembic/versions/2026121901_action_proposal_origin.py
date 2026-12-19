"""action_proposals.origin / origin_client / provenance_json: who asked for a device action (app or an MCP client)

Revision ID: 2026121901
Revises: 2026121201
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "2026121901"
down_revision: Union[str, None] = "2026121201"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Existing rows were all made in the app, so the server default labels them correctly.
    op.add_column("action_proposals", sa.Column("origin", sa.String(length=16), server_default="app", nullable=False))
    op.add_column("action_proposals", sa.Column("origin_client", sa.String(length=64), nullable=True))
    op.add_column("action_proposals", sa.Column("provenance_json", sa.Text(), nullable=True))
    op.create_index("ix_action_proposals_pending", "action_proposals", ["user_id", "household_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_action_proposals_pending", table_name="action_proposals")
    op.drop_column("action_proposals", "provenance_json")
    op.drop_column("action_proposals", "origin_client")
    op.drop_column("action_proposals", "origin")
