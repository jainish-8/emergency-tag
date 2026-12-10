import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Depends, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.errors import AppError, ErrorCode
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


def get_rough_location(request: Request) -> str | None:
    """Extract non-identifying rough location from trusted proxy geo headers."""
    settings = get_settings()
    if not settings.TRUST_PROXY_HEADERS:
        return None
    city = (request.headers.get("cf-ipcity") or "").strip()
    country = (
        request.headers.get("cf-ipcountry")
        or request.headers.get("cloudfront-viewer-country")
        or request.headers.get("x-country-code")
        or ""
    ).strip()
    if city and country and country.upper() != "XX":
        return f"{city}, {country}"[:120]
    if country and country.upper() != "XX":
        return country[:120]
    return None


def describe_device(user_agent: str | None) -> str:
    """Build a human-readable browser/OS summary from a User-Agent string."""
    ua = (user_agent or "").strip()
    if not ua:
        return "Unknown device"
    ua_lower = ua.lower()

    if "edg/" in ua_lower:
        browser = "Edge"
    elif "firefox/" in ua_lower:
        browser = "Firefox"
    elif "chrome/" in ua_lower and "chromium" not in ua_lower:
        browser = "Chrome"
    elif "safari/" in ua_lower and "chrome/" not in ua_lower:
        browser = "Safari"
    elif "curl/" in ua_lower:
        browser = "curl"
    else:
        browser = "Browser"

    if "iphone" in ua_lower or "ipad" in ua_lower:
        os_name = "iPhone" if "iphone" in ua_lower else "iPad"
    elif "android" in ua_lower:
        os_name = "Android"
    elif "windows" in ua_lower:
        os_name = "Windows"
    elif "mac os" in ua_lower or "macintosh" in ua_lower:
        os_name = "macOS"
    elif "linux" in ua_lower:
        os_name = "Linux"
    else:
        os_name = "Unknown OS"

    return f"{browser} on {os_name}"


def get_optional_session(
    request: Request, db: Session = Depends(get_db)
) -> UserSession | None:
    """Return the active UserSession if a valid session cookie is present, else None."""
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

    now = datetime.now(UTC)
    if _as_utc(session_row.expires_at) <= now:
        return None

    user = db.get(User, session_row.user_id)
    if user is None or user.deleted_at is not None:
        return None

    if session_row.last_active_at is None or (
        now - _as_utc(session_row.last_active_at) >= timedelta(seconds=60)
    ):
        session_row.last_active_at = now
        db.commit()
    return session_row


def get_current_session(
    session_row: UserSession | None = Depends(get_optional_session),
) -> UserSession:
    """Require an active, non-revoked session."""
    if session_row is None:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code=ErrorCode.AUTH_REQUIRED,
            detail="Authentication required",
        )
    return session_row


def get_optional_user(
    session_row: UserSession | None = Depends(get_optional_session),
    db: Session = Depends(get_db),
) -> User | None:
    """Return the signed-in User if a valid session cookie is present, else None."""
    if session_row is None:
        return None
    user = db.get(User, session_row.user_id)
    if user is None or user.deleted_at is not None:
        return None
    return user


def get_current_user(user: User | None = Depends(get_optional_user)) -> User:
    """Require an authenticated, non-deleted user."""
    if user is None:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code=ErrorCode.AUTH_REQUIRED,
            detail="Authentication required",
        )
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    """Require an admin user."""
    settings = get_settings()
    if not (user.is_admin or user.email.lower() in settings.admin_email_set):
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            error_code=ErrorCode.ADMIN_REQUIRED,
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
