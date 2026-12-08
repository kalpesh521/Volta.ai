"""recommendations: snooze_until ("Remind me later" hides an item until then)

Revision ID: 2026120406
Revises: 2026120405
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "2026120406"
down_revision: Union[str, None] = "2026120405"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("recommendations", sa.Column("snooze_until", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("recommendations", "snooze_until")
