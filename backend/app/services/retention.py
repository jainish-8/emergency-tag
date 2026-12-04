"""Retention helpers: permanently purge soft-deleted accounts after 30 days."""
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import AuditLog, User


def purge_deleted_accounts(
    db: Session,
    *,
    retention_days: int = 30,
    now: datetime | None = None,
) -> int:
    """Hard-delete users whose deleted_at is older than retention_days.

    Cascades through profiles, contacts, tags, scan_events, alerts, updates,
    acknowledgements, sessions, and consents while preserving anonymised audit_log rows.
    """
    current_time = now or datetime.now(UTC)
    cutoff = current_time - timedelta(days=retention_days)

    users = list(
        db.scalars(
            select(User).where(
                User.deleted_at.is_not(None),
                User.deleted_at <= cutoff,
            )
        ).all()
    )
    if not users:
        return 0

    user_ids = [u.id for u in users]
    db.execute(
        update(AuditLog)
        .where(AuditLog.actor_user_id.in_(user_ids))
        .values(actor_user_id=None)
    )
    for user in users:
        db.delete(user)

    db.add(
        AuditLog(
            actor_user_id=None,
            action="account.hard_purge",
            target_type="user_batch",
            target_id=None,
            metadata_json={"purged_count": len(users), "retention_days": retention_days},
        )
    )
    db.commit()
    return len(users)
