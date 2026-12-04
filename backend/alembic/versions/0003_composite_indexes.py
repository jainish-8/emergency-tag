"""Add composite indexes for alert outbox polling and scan cooldown/cap queries.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-04 14:06:00
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_alerts_status_next_attempt_at",
        "alerts",
        ["status", "next_attempt_at"],
        unique=False,
    )
    op.create_index(
        "ix_scan_events_tag_id_alerts_queued_scanned_at",
        "scan_events",
        ["tag_id", "alerts_queued", "scanned_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_scan_events_tag_id_alerts_queued_scanned_at",
        table_name="scan_events",
    )
    op.drop_index("ix_alerts_status_next_attempt_at", table_name="alerts")
