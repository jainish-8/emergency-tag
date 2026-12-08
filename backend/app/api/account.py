from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.profiles import profile_to_response
from app.api.tags import tag_to_response
from app.config import get_settings
from app.db import get_db
from app.deps import get_client_ip, get_current_user, record_audit_log
from app.models import (
    Consent,
    EmergencyContact,
    Profile,
    ScanEvent,
    Tag,
    User,
    UserSession,
)
from app.schemas import (
    AccountExportResponse,
    ConsentCreate,
    ConsentResponse,
    ContactResponse,
    UserResponse,
)
from app.security import hash_ip
from app.services.notifications import notify_owner_security_event

router = APIRouter(prefix="/api", tags=["account"])


@router.post("/consents", response_model=ConsentResponse, status_code=status.HTTP_201_CREATED)
def record_consent(
    payload: ConsentCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Consent:
    consent = Consent(
        user_id=current_user.id,
        consent_type=payload.consent_type,
        version=payload.version.strip(),
        ip_hash=hash_ip(get_client_ip(request)),
    )
    db.add(consent)
    db.commit()
    db.refresh(consent)
    return consent


@router.get("/account/export", response_model=AccountExportResponse)
def export_account_data(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AccountExportResponse:
    profiles = list(
        db.scalars(select(Profile).where(Profile.user_id == current_user.id)).all()
    )
    profile_ids = [p.id for p in profiles]

    contacts: list[EmergencyContact] = []
    tags: list[Tag] = []
    scans: list[ScanEvent] = []
    if profile_ids:
        contacts = list(
            db.scalars(
                select(EmergencyContact).where(
                    EmergencyContact.profile_id.in_(profile_ids)
                )
            ).all()
        )
        tags = list(
            db.scalars(select(Tag).where(Tag.profile_id.in_(profile_ids))).all()
        )
        tag_ids = [t.id for t in tags]
        if tag_ids:
            scans = list(
                db.scalars(
                    select(ScanEvent)
                    .where(ScanEvent.tag_id.in_(tag_ids))
                    .order_by(ScanEvent.scanned_at.desc())
                ).all()
            )

    consents = list(
        db.scalars(select(Consent).where(Consent.user_id == current_user.id)).all()
    )

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="account.export",
        target_type="user",
        target_id=str(current_user.id),
    )
    db.commit()
    notify_owner_security_event(
        user_id=current_user.id,
        to_email=current_user.email,
        subject="Account data export",
        summary="A JSON export of your account data was generated.",
    )

    return AccountExportResponse(
        exported_at=datetime.now(UTC),
        user=UserResponse.model_validate(current_user),
        profiles=[profile_to_response(p) for p in profiles],
        contacts=[ContactResponse.model_validate(c) for c in contacts],
        tags=[tag_to_response(t) for t in tags],
        consents=[ConsentResponse.model_validate(c) for c in consents],
        scan_events=[
            {
                "id": str(s.id),
                "tag_id": str(s.tag_id),
                "scanned_at": s.scanned_at.isoformat(),
                "is_bot": s.is_bot,
                "is_test": s.is_test,
                "shared_lat": s.shared_lat,
                "shared_lng": s.shared_lng,
            }
            for s in scans
        ],
    )


@router.delete("/account")
def delete_account(
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    now = datetime.now(UTC)
    current_user.deleted_at = now

    # Revoke all active sessions
    sessions = db.scalars(
        select(UserSession).where(
            UserSession.user_id == current_user.id, UserSession.revoked_at.is_(None)
        )
    ).all()
    for sess in sessions:
        sess.revoked_at = now

    # Immediately revoke all tags owned by this user
    tags = db.scalars(
        select(Tag)
        .join(Profile, Tag.profile_id == Profile.id)
        .where(Profile.user_id == current_user.id, Tag.status != "revoked")
    ).all()
    for tag in tags:
        tag.status = "revoked"

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="account.delete",
        target_type="user",
        target_id=str(current_user.id),
    )
    db.commit()
    notify_owner_security_event(
        user_id=current_user.id,
        to_email=current_user.email,
        subject="Account deletion requested",
        summary=(
            "Account deletion was requested. All active sessions and QR tags "
            "have been disabled."
        ),
    )

    settings = get_settings()
    response.delete_cookie(key=settings.SESSION_COOKIE_NAME, path="/")
    return {
        "status": "scheduled_for_deletion",
        "message": "Your account has been deactivated, sessions revoked, and tags disabled.",
    }
