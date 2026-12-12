"""auth: refresh_tokens.replaced_by_id (rotation link for the reuse grace window)

Revision ID: 2026120801
Revises: 2026120409
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "2026120801"
down_revision: Union[str, None] = "2026120409"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("refresh_tokens", sa.Column("replaced_by_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_refresh_tokens_replaced_by_id", "refresh_tokens", "refresh_tokens", ["replaced_by_id"], ["id"], ondelete="SET NULL"
    )


def downgrade() -> None:
    op.drop_constraint("fk_refresh_tokens_replaced_by_id", "refresh_tokens", type_="foreignkey")
    op.drop_column("refresh_tokens", "replaced_by_id")
