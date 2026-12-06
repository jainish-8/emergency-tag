"""Add per-tag cooldown_seconds and daily_alert_cap

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-06 23:20:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("tags", schema=None) as batch_op:
        batch_op.add_column(sa.Column("cooldown_seconds", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("daily_alert_cap", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("tags", schema=None) as batch_op:
        batch_op.drop_column("daily_alert_cap")
        batch_op.drop_column("cooldown_seconds")
