"""Add alert_channels to emergency_contacts

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-06 23:10:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("emergency_contacts", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "alert_channels",
                sa.JSON(),
                nullable=False,
                server_default=sa.text('\'["sms", "email"]\''),
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("emergency_contacts", schema=None) as batch_op:
        batch_op.drop_column("alert_channels")
