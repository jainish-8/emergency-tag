import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import AuditLog, User, UserSession
from app.security import hash_secret


def _as_utc(dt: datetime) -> datetime:
    """Normalize naive datetimes (e.g. from SQLite) to UTC-aware."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def get_client_ip(request: Request) -> str | None:
    """Extract client IP, trusting Cloudflare/proxy headers only when explicitly enabled."""
    settings = get_settings()
    if settings.TRUST_PROXY_HEADERS:
        cf_ip = request.headers.get("cf-connecting-ip")
        if cf_ip and cf_ip.strip():
            return cf_ip.strip()
        xff = request.headers.get("x-forwarded-for")
        if xff and xff.strip():
            return xff.split(",")[0].strip()
    return request.client.host if request.client else None


def get_optional_user(
    request: Request, db: Session = Depends(get_db)
) -> User | None:
    """Return the signed-in User if a valid session cookie is present, else None."""
    settings = get_settings()
    raw_token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if not raw_token:
        return None

    token_hash = hash_secret(raw_token)
    session_row = db.scalar(
        select(UserSession).where(UserSession.token_hash == token_hash)
    )
    if session_row is None or session_row.revoked_at is not None:
        return None

    if _as_utc(session_row.expires_at) <= datetime.now(UTC):
        return None

    user = db.get(User, session_row.user_id)
    if user is None or user.deleted_at is not None:
        return None
    return user


def get_current_user(user: User | None = Depends(get_optional_user)) -> User:
    """Require an authenticated, non-deleted user."""
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    """Require an admin user."""
    settings = get_settings()
    if not (user.is_admin or user.email.lower() in settings.admin_email_set):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return user


def record_audit_log(
    db: Session,
    *,
    actor_user_id: uuid.UUID | None,
    action: str,
    target_type: str,
    target_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    entry = AuditLog(
        actor_user_id=actor_user_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        metadata_json=metadata,
    )
    db.add(entry)
    return entry
