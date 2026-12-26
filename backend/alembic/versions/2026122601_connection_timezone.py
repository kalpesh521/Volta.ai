"""home_data_connections.timezone: the home's IANA zone, looked up from its onboarding location when a connection is
saved (NULL means the default zone)

Revision ID: 2026122601
Revises: 2026121905
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "2026122601"
down_revision: Union[str, None] = "2026121905"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("home_data_connections", sa.Column("timezone", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("home_data_connections", "timezone")
