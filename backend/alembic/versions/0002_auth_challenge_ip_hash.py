"""Add ip_hash column to auth_challenges for per-IP magic-link rate limiting.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-04 13:42:00
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "auth_challenges",
        sa.Column("ip_hash", sa.String(length=64), nullable=True),
    )
    op.create_index(
        op.f("ix_auth_challenges_ip_hash"),
        "auth_challenges",
        ["ip_hash"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_auth_challenges_ip_hash"), table_name="auth_challenges")
    op.drop_column("auth_challenges", "ip_hash")
