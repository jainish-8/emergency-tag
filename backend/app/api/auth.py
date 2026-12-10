import hmac
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

import httpx
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Query,
    Request,
    Response,
    status,
)
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import (
    describe_device,
    get_client_ip,
    get_current_session,
    get_current_user,
    get_rough_location,
    record_audit_log,
)
from app.errors import AppError, ErrorCode
from app.models import AuthChallenge, User, UserSession
from app.redaction import redact_secrets
from app.schemas import (
    MagicLinkRequest,
    MagicLinkResponse,
    SessionResponse,
    UserResponse,
    VerifyOtpRequest,
)
from app.security import (
    generate_otp_code,
    generate_random_token,
    hash_ip,
    hash_secret,
    sign_payload,
    verify_secret_hash,
    verify_signed_payload,
)
from app.services.notifications import notify_owner_security_event, send_magic_link_email

router = APIRouter(prefix="/api/auth", tags=["auth"])
logger = logging.getLogger("resq.auth")

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def _send_magic_link_background(to_email: str, raw_token: str, otp_code: str) -> None:
    try:
        result = send_magic_link_email(to_email=to_email, raw_token=raw_token, otp_code=otp_code)
        if not result.ok:
            logger.error(
                "Magic-link email delivery failed for %s: %s",
                redact_secrets(to_email),
                redact_secrets(result.error or ""),
            )
    except Exception:
        logger.exception(
            "Unexpected error sending magic-link email to %s",
            redact_secrets(to_email),
        )


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def _get_or_create_user(
    db: Session, *, email: str, google_id: str | None = None, name: str | None = None
) -> User:
    normalized_email = email.strip().lower()
    user = None
    if google_id:
        user = db.scalar(select(User).where(User.google_id == google_id))
    if user is None:
        user = db.scalar(select(User).where(User.email == normalized_email))

    if user is not None:
        if user.deleted_at is not None:
            raise AppError(
                status_code=status.HTTP_403_FORBIDDEN,
                error_code=ErrorCode.ACCOUNT_DELETED,
                detail="Account is deleted or scheduled for deletion",
            )
        if google_id and not user.google_id:
            user.google_id = google_id
        if name and not user.name:
            user.name = name
        return user

    settings = get_settings()
    user = User(
        email=normalized_email,
        google_id=google_id,
        name=name,
        is_admin=normalized_email in settings.admin_email_set,
    )
    db.add(user)
    db.flush()
    return user


def _create_session_and_set_cookie(
    db: Session, request: Request, response: Response, user: User
) -> tuple[UserSession, bool]:
    settings = get_settings()
    raw_session_token = generate_random_token(32)
    now = datetime.now(UTC)
    expires_at = now + timedelta(days=settings.SESSION_TTL_DAYS)
    client_ip = get_client_ip(request)
    user_agent = request.headers.get("user-agent", "")[:255] or None
    rough_location = get_rough_location(request)

    prior_sessions = list(
        db.scalars(select(UserSession).where(UserSession.user_id == user.id)).all()
    )
    is_new_device = bool(prior_sessions) and not any(
        (s.user_agent or "") == (user_agent or "") for s in prior_sessions
    )

    session_row = UserSession(
        user_id=user.id,
        token_hash=hash_secret(raw_session_token),
        expires_at=expires_at,
        user_agent=user_agent,
        rough_location=rough_location,
        ip_hash=hash_ip(client_ip),
        last_active_at=now,
    )
    db.add(session_row)

    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=raw_session_token,
        max_age=settings.SESSION_TTL_DAYS * 86400,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
        path="/",
    )
    return session_row, is_new_device


def _notify_new_device_if_needed(
    user: User, session_row: UserSession, is_new_device: bool
) -> None:
    if not is_new_device:
        return
    device = describe_device(session_row.user_agent)
    location = session_row.rough_location or "Unknown location"
    notify_owner_security_event(
        user_id=user.id,
        to_email=user.email,
        subject="New device sign-in",
        summary="A new device signed in to your account.",
        details=f"{device} ({location})",
    )


@router.post("/magic-link", response_model=MagicLinkResponse)
def request_magic_link(
    payload: MagicLinkRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> MagicLinkResponse:
    settings = get_settings()
    normalized_email = payload.email.strip().lower()
    now = datetime.now(UTC)
    hour_ago = now - timedelta(hours=1)
    client_ip_hash = hash_ip(get_client_ip(request))

    email_count = db.scalar(
        select(func.count())
        .select_from(AuthChallenge)
        .where(
            AuthChallenge.email == normalized_email,
            AuthChallenge.created_at >= hour_ago,
        )
    )
    ip_count = 0
    if client_ip_hash is not None:
        ip_count = (
            db.scalar(
                select(func.count())
                .select_from(AuthChallenge)
                .where(
                    AuthChallenge.ip_hash == client_ip_hash,
                    AuthChallenge.created_at >= hour_ago,
                )
            )
            or 0
        )

    generic_response = MagicLinkResponse(
        message="A sign-in link and 6-digit code have been sent to your email."
    )
    if (email_count or 0) >= settings.MAGIC_LINK_PER_EMAIL_PER_HOUR or (
        ip_count >= settings.MAGIC_LINK_PER_IP_PER_HOUR
    ):
        return generic_response

    # Invalidate older unconsumed challenges so OTP attempts cannot be reset by re-requesting
    db.execute(
        update(AuthChallenge)
        .where(
            AuthChallenge.email == normalized_email,
            AuthChallenge.consumed_at.is_(None),
        )
        .values(consumed_at=now),
        execution_options={"synchronize_session": False},
    )

    raw_token = generate_random_token(24)
    otp_code = generate_otp_code(6)
    expires_at = now + timedelta(minutes=settings.MAGIC_LINK_TTL_MINUTES)

    challenge = AuthChallenge(
        email=normalized_email,
        token_hash=hash_secret(raw_token),
        code_hash=hash_secret(otp_code),
        expires_at=expires_at,
        ip_hash=client_ip_hash,
    )
    db.add(challenge)
    db.commit()

    background_tasks.add_task(
        _send_magic_link_background,
        normalized_email,
        raw_token,
        otp_code,
    )
    return generic_response


@router.post("/verify", response_model=UserResponse)
def verify_otp_code(
    payload: VerifyOtpRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> User:
    settings = get_settings()
    normalized_email = payload.email.strip().lower()
    challenge = db.scalar(
        select(AuthChallenge)
        .where(
            AuthChallenge.email == normalized_email,
            AuthChallenge.consumed_at.is_(None),
        )
        .order_by(AuthChallenge.created_at.desc())
    )
    if challenge is None:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code=ErrorCode.INVALID_OR_EXPIRED_OTP,
            detail="Invalid or expired sign-in code",
        )

    now = datetime.now(UTC)
    if _as_utc(challenge.expires_at) <= now:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code=ErrorCode.OTP_EXPIRED,
            detail="Sign-in code has expired",
        )

    code_hash = challenge.code_hash

    # Atomically record the attempt BEFORE comparing the code to prevent parallel brute force
    attempt_res = db.execute(
        update(AuthChallenge)
        .where(
            AuthChallenge.id == challenge.id,
            AuthChallenge.consumed_at.is_(None),
            AuthChallenge.attempts < settings.MAGIC_LINK_MAX_ATTEMPTS,
        )
        .values(attempts=AuthChallenge.attempts + 1),
        execution_options={"synchronize_session": False},
    )
    if attempt_res.rowcount == 0:
        db.rollback()
        latest = db.get(AuthChallenge, challenge.id)
        if latest is None or latest.consumed_at is not None:
            raise AppError(
                status_code=status.HTTP_401_UNAUTHORIZED,
                error_code=ErrorCode.INVALID_OR_EXPIRED_OTP,
                detail="Invalid or expired sign-in code",
            )
        raise AppError(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            error_code=ErrorCode.OTP_ATTEMPTS_EXCEEDED,
            detail="Too many invalid attempts; request a new code",
        )
    db.commit()

    if not verify_secret_hash(payload.code.strip(), code_hash):
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code=ErrorCode.INVALID_OR_EXPIRED_OTP,
            detail="Invalid or expired sign-in code",
        )

    consume_res = db.execute(
        update(AuthChallenge)
        .where(
            AuthChallenge.id == challenge.id,
            AuthChallenge.consumed_at.is_(None),
            AuthChallenge.expires_at > now,
        )
        .values(consumed_at=now),
        execution_options={"synchronize_session": False},
    )
    if consume_res.rowcount == 0:
        db.rollback()
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code=ErrorCode.INVALID_OR_EXPIRED_OTP,
            detail="Invalid or expired sign-in code",
        )

    user = _get_or_create_user(db, email=normalized_email)
    session_row, is_new_device = _create_session_and_set_cookie(db, request, response, user)
    record_audit_log(
        db,
        actor_user_id=user.id,
        action="auth.login_otp",
        target_type="user",
        target_id=str(user.id),
    )
    db.commit()
    db.refresh(user)
    _notify_new_device_if_needed(user, session_row, is_new_device)
    return user


@router.get("/magic-link/verify", response_class=HTMLResponse)
def preview_magic_link(
    request: Request,
    token: str = Query(..., min_length=16),
    redirect: bool = Query(default=False),
) -> HTMLResponse:
    """Render a confirmation button so email link scanners cannot consume the token on GET."""
    settings = get_settings()
    nonce = secrets.token_urlsafe(16)
    return templates.TemplateResponse(
        request=request,
        name="confirm_action.html",
        context={
            "title": f"Sign in to {settings.APP_NAME}",
            "description": "Click the button below to complete your sign-in.",
            "action_url": "/api/auth/magic-link/verify",
            "button_label": "Complete Sign-In",
            "token": token,
            "redirect_flag": redirect,
            "danger": False,
            "nonce": nonce,
        },
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Robots-Tag": "noindex",
            "Content-Security-Policy": (
                f"default-src 'none'; style-src 'nonce-{nonce}'; "
                "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
            ),
        },
    )


@router.post("/magic-link/verify")
async def consume_magic_link(
    request: Request,
    response: Response,
    token: str | None = Query(default=None),
    redirect: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    resolved_token = token
    resolved_redirect = redirect
    content_type = (request.headers.get("content-type") or "").lower()
    if resolved_token is None:
        if "application/json" in content_type:
            body = await request.json()
            if isinstance(body, dict):
                resolved_token = body.get("token")
                resolved_redirect = bool(body.get("redirect", resolved_redirect))
        elif (
            "application/x-www-form-urlencoded" in content_type
            or "multipart/form-data" in content_type
        ):
            form = await request.form()
            raw_form_token = form.get("token")
            resolved_token = raw_form_token if isinstance(raw_form_token, str) else None
            resolved_redirect = form.get("redirect") == "true" or resolved_redirect

    if not resolved_token or len(resolved_token) < 16:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.MAGIC_LINK_TOKEN_REQUIRED,
            detail="Valid magic link token is required",
        )

    token_hash = hash_secret(resolved_token)
    challenge = db.scalar(
        select(AuthChallenge).where(AuthChallenge.token_hash == token_hash)
    )
    now = datetime.now(UTC)
    if (
        challenge is None
        or challenge.consumed_at is not None
        or _as_utc(challenge.expires_at) <= now
    ):
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code=ErrorCode.INVALID_MAGIC_LINK,
            detail="Invalid or expired magic link",
        )

    consume_res = db.execute(
        update(AuthChallenge)
        .where(
            AuthChallenge.id == challenge.id,
            AuthChallenge.consumed_at.is_(None),
            AuthChallenge.expires_at > now,
        )
        .values(consumed_at=now),
        execution_options={"synchronize_session": False},
    )
    if consume_res.rowcount == 0:
        db.rollback()
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code=ErrorCode.INVALID_MAGIC_LINK,
            detail="Invalid or expired magic link",
        )

    user = _get_or_create_user(db, email=challenge.email)

    if resolved_redirect:
        settings = get_settings()
        redir = RedirectResponse(
            url=f"{settings.FRONTEND_URL}/dashboard",
            status_code=status.HTTP_302_FOUND,
        )
        session_row, is_new_device = _create_session_and_set_cookie(db, request, redir, user)
        record_audit_log(
            db,
            actor_user_id=user.id,
            action="auth.login_magic_link",
            target_type="user",
            target_id=str(user.id),
        )
        db.commit()
        _notify_new_device_if_needed(user, session_row, is_new_device)
        return redir

    session_row, is_new_device = _create_session_and_set_cookie(db, request, response, user)
    record_audit_log(
        db,
        actor_user_id=user.id,
        action="auth.login_magic_link",
        target_type="user",
        target_id=str(user.id),
    )
    db.commit()
    db.refresh(user)
    _notify_new_device_if_needed(user, session_row, is_new_device)
    return UserResponse.model_validate(user)


@router.get("/google/login")
def google_login():
    settings = get_settings()
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        raise AppError(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            error_code=ErrorCode.OAUTH_NOT_CONFIGURED,
            detail="Google sign-in is not configured",
        )
    nonce = generate_random_token(16)
    state = sign_payload({"nonce": nonce}, expires_in_seconds=600)
    params = urlencode(
        {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "redirect_uri": settings.GOOGLE_REDIRECT_URI,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "prompt": "select_account",
        }
    )
    redir = RedirectResponse(
        url=f"https://accounts.google.com/o/oauth2/v2/auth?{params}",
        status_code=status.HTTP_302_FOUND,
    )
    redir.set_cookie(
        key=settings.OAUTH_STATE_COOKIE_NAME,
        value=nonce,
        max_age=600,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
        path="/api/auth/google",
    )
    return redir


@router.get("/google/callback")
def google_callback(
    request: Request,
    code: str = Query(...),
    state: str = Query(...),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        raise AppError(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            error_code=ErrorCode.OAUTH_NOT_CONFIGURED,
            detail="Google sign-in is not configured",
        )
    state_payload = verify_signed_payload(state)
    cookie_nonce = request.cookies.get(settings.OAUTH_STATE_COOKIE_NAME)
    state_nonce = state_payload.get("nonce") if state_payload else None
    if (
        state_payload is None
        or not cookie_nonce
        or not cookie_nonce.isascii()
        or not isinstance(state_nonce, str)
        or not state_nonce.isascii()
        or not hmac.compare_digest(cookie_nonce, state_nonce)
    ):
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.INVALID_OAUTH_STATE,
            detail="Invalid or expired OAuth state",
        )

    with httpx.Client(timeout=10.0) as client:
        token_resp = client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "redirect_uri": settings.GOOGLE_REDIRECT_URI,
                "grant_type": "authorization_code",
            },
        )
        if token_resp.status_code != 200:
            raise AppError(
                status_code=status.HTTP_401_UNAUTHORIZED,
                error_code=ErrorCode.OAUTH_EXCHANGE_FAILED,
                detail="Failed to exchange Google authorization code",
            )
        access_token = token_resp.json().get("access_token")
        userinfo_resp = client.get(
            "https://openidconnect.googleapis.com/v1/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if userinfo_resp.status_code != 200:
            raise AppError(
                status_code=status.HTTP_401_UNAUTHORIZED,
                error_code=ErrorCode.OAUTH_USERINFO_FAILED,
                detail="Failed to fetch Google user profile",
            )
        info = userinfo_resp.json()

    email = info.get("email")
    google_id = info.get("sub")
    if not email or not google_id or info.get("email_verified") is not True:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code=ErrorCode.OAUTH_EMAIL_UNVERIFIED,
            detail="Verified Google email is required",
        )

    user = _get_or_create_user(
        db, email=email, google_id=google_id, name=info.get("name")
    )
    redir = RedirectResponse(
        url=f"{settings.FRONTEND_URL}/dashboard",
        status_code=status.HTTP_302_FOUND,
    )
    redir.delete_cookie(key=settings.OAUTH_STATE_COOKIE_NAME, path="/api/auth/google")
    session_row, is_new_device = _create_session_and_set_cookie(db, request, redir, user)
    record_audit_log(
        db,
        actor_user_id=user.id,
        action="auth.login_google",
        target_type="user",
        target_id=str(user.id),
    )
    db.commit()
    _notify_new_device_if_needed(user, session_row, is_new_device)
    return redir


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.post("/logout")
def logout(
    request: Request, response: Response, db: Session = Depends(get_db)
) -> dict[str, str]:
    settings = get_settings()
    raw_token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if raw_token:
        session_row = db.scalar(
            select(UserSession).where(
                UserSession.token_hash == hash_secret(raw_token),
                UserSession.revoked_at.is_(None),
            )
        )
        if session_row is not None:
            session_row.revoked_at = datetime.now(UTC)
            db.commit()

    response.delete_cookie(key=settings.SESSION_COOKIE_NAME, path="/")
    return {"message": "Signed out"}


@router.get("/sessions", response_model=list[SessionResponse])
def list_active_sessions(
    current_user: User = Depends(get_current_user),
    current_session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> list[SessionResponse]:
    now = datetime.now(UTC)
    sessions = list(
        db.scalars(
            select(UserSession)
            .where(
                UserSession.user_id == current_user.id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
            )
            .order_by(UserSession.last_active_at.desc(), UserSession.created_at.desc())
        ).all()
    )
    return [
        SessionResponse(
            id=s.id,
            device=describe_device(s.user_agent),
            rough_location=s.rough_location,
            created_at=s.created_at,
            last_active_at=s.last_active_at,
            expires_at=s.expires_at,
            is_current=(s.id == current_session.id),
        )
        for s in sessions
    ]


@router.delete("/sessions/{session_id}")
def revoke_single_session(
    session_id: uuid.UUID,
    response: Response,
    current_user: User = Depends(get_current_user),
    current_session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    target = db.scalar(
        select(UserSession).where(
            UserSession.id == session_id,
            UserSession.user_id == current_user.id,
            UserSession.revoked_at.is_(None),
        )
    )
    if target is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.SESSION_NOT_FOUND,
            detail="Active session not found",
        )
    target.revoked_at = datetime.now(UTC)
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="auth.session_revoke",
        target_type="session",
        target_id=str(target.id),
    )
    db.commit()
    if target.id == current_session.id:
        response.delete_cookie(key=get_settings().SESSION_COOKIE_NAME, path="/")
    return {"message": "Session revoked"}


def _revoke_all_user_sessions(
    db: Session, user_id: uuid.UUID, *, action: str
) -> int:
    now = datetime.now(UTC)
    res = db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=now),
        execution_options={"synchronize_session": False},
    )
    record_audit_log(
        db,
        actor_user_id=user_id,
        action=action,
        target_type="user",
        target_id=str(user_id),
    )
    db.commit()
    return res.rowcount or 0


@router.post("/sessions/revoke-all")
def sign_out_everywhere(
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, int | str]:
    revoked_count = _revoke_all_user_sessions(
        db, current_user.id, action="auth.logout_all"
    )
    response.delete_cookie(key=get_settings().SESSION_COOKIE_NAME, path="/")
    return {"message": "Signed out everywhere", "revoked_count": revoked_count}


@router.get("/security/revoke-all", response_class=HTMLResponse)
def preview_security_revoke_all(
    request: Request,
    token: str = Query(..., min_length=16),
) -> HTMLResponse:
    """Render confirmation form so email link scanners cannot revoke sessions on GET."""
    nonce = secrets.token_urlsafe(16)
    return templates.TemplateResponse(
        request=request,
        name="confirm_action.html",
        context={
            "title": "This Was Not Me — Sign Out Everywhere",
            "description": (
                "Click below to immediately sign out every active session and device "
                "on your account."
            ),
            "action_url": "/api/auth/security/revoke-all",
            "button_label": "Sign Out All Devices",
            "token": token,
            "redirect_flag": False,
            "danger": True,
            "nonce": nonce,
        },
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Robots-Tag": "noindex",
            "Content-Security-Policy": (
                f"default-src 'none'; style-src 'nonce-{nonce}'; "
                "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
            ),
        },
    )


@router.post("/security/revoke-all")
async def execute_security_revoke_all(
    request: Request,
    response: Response,
    token: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, int | str]:
    resolved_token = token
    content_type = (request.headers.get("content-type") or "").lower()
    if resolved_token is None:
        if "application/json" in content_type:
            body = await request.json()
            if isinstance(body, dict):
                raw = body.get("token")
                resolved_token = raw if isinstance(raw, str) else None
        elif (
            "application/x-www-form-urlencoded" in content_type
            or "multipart/form-data" in content_type
        ):
            form = await request.form()
            raw = form.get("token")
            resolved_token = raw if isinstance(raw, str) else None

    payload = verify_signed_payload(resolved_token or "")
    if payload is None or payload.get("purpose") != "security_revoke_all":
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code=ErrorCode.INVALID_SECURITY_TOKEN,
            detail="Invalid or expired security token",
        )
    try:
        user_id = uuid.UUID(str(payload.get("user_id")))
    except ValueError as exc:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code=ErrorCode.INVALID_SECURITY_TOKEN,
            detail="Invalid or expired security token",
        ) from exc

    revoked_count = _revoke_all_user_sessions(
        db, user_id, action="auth.security_revoke_all"
    )
    response.delete_cookie(key=get_settings().SESSION_COOKIE_NAME, path="/")
    return {
        "status": "revoked",
        "revoked_count": revoked_count,
        "message": "All active sessions have been signed out.",
    }
