"""onboarding: detailed tariff on grid_configs (slabs, fixed charge, duty, FAC, ToD windows, settlement, cycle)

All columns are nullable: an existing home keeps pricing on its flat energy charge until the owner adds detail.

Revision ID: 2026120405
Revises: 2026120403
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "2026120405"
down_revision: Union[str, None] = "2026120403"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUMNS = (
    ("slabs", sa.JSON()),
    ("fixed_charge_inr", sa.Numeric(8, 2)),
    ("fixed_charge_basis", sa.String(length=16)),
    ("electricity_duty_pct", sa.Numeric(5, 2)),
    ("duty_on", sa.String(length=20)),
    ("fac_inr_per_kwh", sa.Numeric(6, 2)),
    ("tod_windows", sa.JSON()),
    ("settlement_mode", sa.String(length=20)),
    ("surplus_settlement_inr_per_kwh", sa.Numeric(6, 2)),
    ("billing_cycle", sa.String(length=10)),
    ("tariff_preset", sa.String(length=64)),
)


def upgrade() -> None:
    for name, type_ in _COLUMNS:
        op.add_column("grid_configs", sa.Column(name, type_, nullable=True))


def downgrade() -> None:
    for name, _ in reversed(_COLUMNS):
        op.drop_column("grid_configs", name)
