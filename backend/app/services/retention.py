"""Retention helpers: hard-delete accounts and clean up expired auth/session rows."""
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from app.models import AuditLog, AuthChallenge, User, UserSession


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


def cleanup_expired_auth_and_sessions(
    db: Session,
    *,
    grace_hours: int = 24,
    now: datetime | None = None,
) -> dict[str, int]:
    """Delete expired auth_challenges and expired/revoked sessions past grace window."""
    current_time = now or datetime.now(UTC)
    cutoff = current_time - timedelta(hours=grace_hours)

    challenges_res = db.execute(
        delete(AuthChallenge).where(AuthChallenge.expires_at <= cutoff),
        execution_options={"synchronize_session": False},
    )
    sessions_res = db.execute(
        delete(UserSession).where(
            or_(
                UserSession.expires_at <= cutoff,
                UserSession.revoked_at <= cutoff,
            )
        ),
        execution_options={"synchronize_session": False},
    )
    db.commit()
    return {
        "auth_challenges": challenges_res.rowcount or 0,
        "sessions": sessions_res.rowcount or 0,
    }
