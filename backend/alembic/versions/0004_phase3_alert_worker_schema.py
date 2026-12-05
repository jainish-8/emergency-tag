"""phase3_alert_worker_schema

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-05 02:13:47.760139
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("alerts", schema=None) as batch_op:
        batch_op.add_column(sa.Column("payload", sa.JSON(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "attempt_count",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("0"),
            )
        )
        batch_op.add_column(
            sa.Column("last_error", sa.String(length=500), nullable=True)
        )
        batch_op.alter_column(
            "next_attempt_at",
            existing_type=sa.DateTime(timezone=True),
            nullable=True,
        )
        batch_op.drop_index(batch_op.f("ix_alerts_alert_token_hash"))
        batch_op.drop_column("attempts")
        batch_op.drop_column("alert_token_encrypted")
        batch_op.drop_column("alert_token_hash")
        batch_op.drop_column("error")

    with op.batch_alter_table("scan_events", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("alert_token_hash", sa.String(length=64), nullable=True)
        )
        batch_op.add_column(
            sa.Column("alert_token_expires_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.create_index(
            batch_op.f("ix_scan_events_alert_token_hash"),
            ["alert_token_hash"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("scan_events", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_scan_events_alert_token_hash"))
        batch_op.drop_column("acknowledged_at")
        batch_op.drop_column("alert_token_expires_at")
        batch_op.drop_column("alert_token_hash")

    with op.batch_alter_table("alerts", schema=None) as batch_op:
        batch_op.add_column(sa.Column("error", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column("alert_token_hash", sa.String(length=64), nullable=True)
        )
        batch_op.add_column(sa.Column("alert_token_encrypted", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "attempts",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("0"),
            )
        )
        batch_op.create_index(
            batch_op.f("ix_alerts_alert_token_hash"),
            ["alert_token_hash"],
            unique=True,
        )
        batch_op.alter_column(
            "next_attempt_at",
            existing_type=sa.DateTime(timezone=True),
            nullable=False,
        )
        batch_op.drop_column("last_error")
        batch_op.drop_column("attempt_count")
        batch_op.drop_column("payload")
