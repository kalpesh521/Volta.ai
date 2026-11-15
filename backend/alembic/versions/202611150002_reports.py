"""reports: weekly and monthly household reports, one per home and period (tracker 4.4)

Revision ID: 202611150002
Revises: 202611150001
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "202611150002"
down_revision: Union[str, None] = "202611150001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "reports",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("household_id", sa.String(length=64), nullable=False),
        sa.Column("period_kind", sa.String(length=8), nullable=False),
        sa.Column("period_key", sa.String(length=10), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("timezone", sa.String(length=40), nullable=False),
        sa.Column("body_json", sa.Text(), nullable=False),
        sa.Column("html", sa.Text(), nullable=False),
        sa.Column("plain_text", sa.Text(), nullable=False),
        sa.Column("narration", sa.String(length=16), server_default="deterministic", nullable=False),
        sa.Column("unverified", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("household_id", "period_kind", "period_start", name="uq_report_home_period"),
    )
    op.create_index("ix_reports_scope_period", "reports", ["user_id", "household_id", "period_end"])
    op.create_index("ix_reports_created", "reports", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_reports_created", table_name="reports")
    op.drop_index("ix_reports_scope_period", table_name="reports")
    op.drop_table("reports")
