"""alerts: home_alert_states, notification_preferences, one open alert per home and kind

* home_alert_states: the alert worker's per-home memory (sustain timers, latches, cooldowns) as JSON.
* notification_preferences: per user, per category in-app / email, quiet hours (HH:MM, Asia/Kolkata).
* uq_home_notifications_open_alert: a partial unique index so two writers cannot both create an open (unread) alert of the
  same kind for a home. Existing duplicates are marked read first (the newest one stays open).

Revision ID: 2026120403
Revises: 202611290001
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "2026120403"
down_revision: Union[str, None] = "202611290001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Frozen copy of domain/alerts.DEDUPED_ALERT_KINDS at this revision (a migration must not change when the code does).
_KINDS = (
    "low_battery",
    "battery_below_reserve",
    "grid_outage",
    "grid_restored",
    "inverter_fault",
    "inverter_offline",
    "sensor_offline",
    "high_grid_import",
    "solar_generation_low",
    "underperformance",
    "grid_voltage_out_of_band",
    "grid_frequency_out_of_band",
)
_IN = ", ".join(f"'{kind}'" for kind in _KINDS)
_WHERE = f"read_at IS NULL AND ref_id IS NULL AND kind IN ({_IN})"


def upgrade() -> None:
    op.create_table(
        "home_alert_states",
        sa.Column("household_id", sa.String(length=64), primary_key=True),
        sa.Column("state", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "notification_preferences",
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("categories", sa.JSON(), nullable=False),
        sa.Column("quiet_start", sa.String(length=5), nullable=True),
        sa.Column("quiet_end", sa.String(length=5), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    # Close older duplicates so the unique index can be built: keep the newest open alert per (home, kind).
    op.execute(
        f"""
        UPDATE home_notifications SET read_at = CURRENT_TIMESTAMP
        WHERE id IN (
            SELECT id FROM (
                SELECT id, ROW_NUMBER() OVER (PARTITION BY household_id, kind ORDER BY created_at DESC) AS rn
                FROM home_notifications WHERE {_WHERE}
            ) ranked WHERE rn > 1
        )
        """
    )
    op.create_index(
        "uq_home_notifications_open_alert",
        "home_notifications",
        ["household_id", "kind"],
        unique=True,
        postgresql_where=sa.text(_WHERE),
        sqlite_where=sa.text(_WHERE),
    )


def downgrade() -> None:
    op.drop_index("uq_home_notifications_open_alert", table_name="home_notifications")
    op.drop_table("notification_preferences")
    op.drop_table("home_alert_states")
