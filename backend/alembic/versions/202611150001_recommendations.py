"""recommendations and recommender_runs: the Recommender's output and its idempotency markers (tracker 4.4)

Revision ID: 202611150001
Revises: 202611140004
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "202611150001"
down_revision: Union[str, None] = "202611140004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "recommendations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("household_id", sa.String(length=64), nullable=False),
        sa.Column("run_key", sa.String(length=24), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("body", sa.String(length=600), nullable=False),
        sa.Column("narration", sa.String(length=16), server_default="deterministic", nullable=False),
        sa.Column("impact_json", sa.Text(), server_default="{}", nullable=False),
        sa.Column("unverified", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("facts_json", sa.Text(), server_default="{}", nullable=False),
        sa.Column("dedupe_key", sa.String(length=32), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=12), server_default="new", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acted_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("household_id", "run_key", "dedupe_key", name="uq_recommendation_run_advice"),
    )
    op.create_index("ix_recommendations_scope_created", "recommendations", ["user_id", "household_id", "created_at"])
    op.create_index("ix_recommendations_dedupe", "recommendations", ["household_id", "dedupe_key", "created_at"])
    op.create_index("ix_recommendations_created", "recommendations", ["created_at"])

    op.create_table(
        "recommender_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("household_id", sa.String(length=64), nullable=False),
        sa.Column("run_key", sa.String(length=24), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("produced", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("household_id", "run_key", name="uq_recommender_run"),
    )


def downgrade() -> None:
    op.drop_table("recommender_runs")
    op.drop_index("ix_recommendations_created", table_name="recommendations")
    op.drop_index("ix_recommendations_dedupe", table_name="recommendations")
    op.drop_index("ix_recommendations_scope_created", table_name="recommendations")
    op.drop_table("recommendations")
