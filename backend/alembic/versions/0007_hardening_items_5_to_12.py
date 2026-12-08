"""Hardening items 5-12 schema: idempotent alerts constraint and session metadata.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-09 01:45:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("alerts", schema=None) as batch_op:
        batch_op.create_unique_constraint(
            "uq_alerts_scan_contact_channel",
            ["scan_event_id", "contact_id", "channel"],
        )

    with op.batch_alter_table("sessions", schema=None) as batch_op:
        batch_op.add_column(sa.Column("rough_location", sa.String(length=120), nullable=True))
        batch_op.add_column(
            sa.Column(
                "last_active_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("sessions", schema=None) as batch_op:
        batch_op.drop_column("last_active_at")
        batch_op.drop_column("rough_location")

    with op.batch_alter_table("alerts", schema=None) as batch_op:
        batch_op.drop_constraint("uq_alerts_scan_contact_channel", type_="unique")
