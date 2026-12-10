import secrets
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.profiles import get_owned_profile
from app.db import get_db
from app.deps import get_current_user, record_audit_log
from app.errors import AppError, ErrorCode
from app.models import DEFAULT_ALERT_CHANNELS, EmergencyContact, Profile, User
from app.schemas import (
    ContactCreate,
    ContactResponse,
    ContactUpdate,
    default_channels_for_endpoints,
)
from app.security import generate_random_token, hash_secret
from app.services.notifications import (
    notify_owner_security_event,
    send_contact_verification_notice,
)

router = APIRouter(prefix="/api", tags=["contacts"])

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

MAX_CONTACTS_PER_PROFILE = 3


def _get_owned_contact(
    db: Session, contact_id: uuid.UUID, user: User
) -> tuple[EmergencyContact, Profile]:
    row = db.execute(
        select(EmergencyContact, Profile)
        .join(Profile, EmergencyContact.profile_id == Profile.id)
        .where(EmergencyContact.id == contact_id, Profile.user_id == user.id)
    ).first()
    if row is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.CONTACT_NOT_FOUND,
            detail="Emergency contact not found",
        )
    return row[0], row[1]


@router.get("/profiles/{profile_id}/contacts", response_model=list[ContactResponse])
def list_contacts(
    profile_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[EmergencyContact]:
    get_owned_profile(db, profile_id, current_user)
    return list(
        db.scalars(
            select(EmergencyContact)
            .where(EmergencyContact.profile_id == profile_id)
            .order_by(EmergencyContact.priority.asc(), EmergencyContact.created_at.asc())
        ).all()
    )


@router.post(
    "/profiles/{profile_id}/contacts",
    response_model=ContactResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_contact(
    profile_id: uuid.UUID,
    payload: ContactCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EmergencyContact:
    profile = get_owned_profile(db, profile_id, current_user)
    existing_count = db.scalar(
        select(func.count())
        .select_from(EmergencyContact)
        .where(EmergencyContact.profile_id == profile_id)
    )
    if existing_count is not None and existing_count >= MAX_CONTACTS_PER_PROFILE:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.CONTACT_LIMIT_REACHED,
            detail=f"At most {MAX_CONTACTS_PER_PROFILE} emergency contacts are allowed per profile",
        )

    raw_verify_token = generate_random_token(24)
    contact = EmergencyContact(
        profile_id=profile.id,
        name=payload.name.strip(),
        relation=payload.relation.strip(),
        phone=payload.phone,
        email=payload.email.lower() if payload.email else None,
        priority=payload.priority,
        alert_channels=list(payload.alert_channels or default_channels_for_endpoints(
            payload.phone, payload.email
        )),
        verification_token_hash=hash_secret(raw_verify_token),
        show_number_on_page=payload.show_number_on_page,
    )
    db.add(contact)
    db.flush()
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="contact.create",
        target_type="emergency_contact",
        target_id=str(contact.id),
    )
    db.commit()
    db.refresh(contact)

    send_contact_verification_notice(
        contact_name=contact.name,
        owner_profile_name=profile.display_first_name,
        verify_token=raw_verify_token,
        phone=contact.phone,
        email=contact.email,
    )
    notify_owner_security_event(
        user_id=current_user.id,
        to_email=current_user.email,
        subject="Emergency contact added",
        summary=(
            f"Emergency contact '{contact.name}' was added to "
            f"{profile.display_first_name}'s profile."
        ),
    )
    return contact


@router.put("/contacts/{contact_id}", response_model=ContactResponse)
def update_contact(
    contact_id: uuid.UUID,
    payload: ContactUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EmergencyContact:
    contact, profile = _get_owned_contact(db, contact_id, current_user)
    new_phone = payload.phone if "phone" in payload.model_fields_set else contact.phone
    new_email = (
        payload.email.lower()
        if "email" in payload.model_fields_set and payload.email is not None
        else (None if "email" in payload.model_fields_set else contact.email)
    )
    if not new_phone and not new_email:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            error_code=ErrorCode.CONTACT_ENDPOINT_REQUIRED,
            detail="At least one of phone or email is required",
        )

    destination_changed = (new_phone != contact.phone) or (new_email != contact.email)

    candidate_channels = (
        list(payload.alert_channels)
        if payload.alert_channels is not None
        else list(contact.alert_channels or DEFAULT_ALERT_CHANNELS)
    )
    if payload.alert_channels is not None:
        if any(ch in ("sms", "whatsapp") for ch in candidate_channels) and not new_phone:
            raise AppError(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                error_code=ErrorCode.CONTACT_PHONE_REQUIRED,
                detail="Phone number is required for SMS or WhatsApp alerts",
            )
        if "email" in candidate_channels and not new_email:
            raise AppError(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                error_code=ErrorCode.CONTACT_EMAIL_REQUIRED,
                detail="Email address is required for Email alerts",
            )
    elif destination_changed:
        candidate_channels = [
            ch
            for ch in candidate_channels
            if (ch in ("sms", "whatsapp") and new_phone) or (ch == "email" and new_email)
        ]
        if not candidate_channels:
            candidate_channels = default_channels_for_endpoints(new_phone, new_email)

    if payload.name is not None:
        contact.name = payload.name.strip()
    if payload.relation is not None:
        contact.relation = payload.relation.strip()
    if payload.priority is not None:
        contact.priority = payload.priority
    if payload.alert_channels is not None or destination_changed:
        contact.alert_channels = candidate_channels
    if payload.show_number_on_page is not None:
        if payload.show_number_on_page and contact.opted_out:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                error_code=ErrorCode.CONTACT_SHOW_NUMBER_OPTED_OUT,
                detail="Cannot display number for a contact who opted out",
            )
        contact.show_number_on_page = payload.show_number_on_page

    contact.phone = new_phone
    contact.email = new_email

    raw_verify_token: str | None = None
    if destination_changed:
        raw_verify_token = generate_random_token(24)
        contact.verified_at = None
        contact.opted_out = False
        contact.opted_out_at = None
        contact.verification_token_hash = hash_secret(raw_verify_token)

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="contact.update",
        target_type="emergency_contact",
        target_id=str(contact.id),
    )
    db.commit()
    db.refresh(contact)

    if raw_verify_token is not None:
        send_contact_verification_notice(
            contact_name=contact.name,
            owner_profile_name=profile.display_first_name,
            verify_token=raw_verify_token,
            phone=contact.phone,
            email=contact.email,
        )
    notify_owner_security_event(
        user_id=current_user.id,
        to_email=current_user.email,
        subject="Emergency contact updated",
        summary=(
            f"Emergency contact '{contact.name}' was updated on "
            f"{profile.display_first_name}'s profile."
        ),
    )
    return contact


@router.post("/contacts/{contact_id}/resend-verification")
def resend_contact_verification(
    contact_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    contact, profile = _get_owned_contact(db, contact_id, current_user)
    if contact.opted_out:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.CONTACT_OPTED_OUT,
            detail="Contact has opted out",
        )
    raw_verify_token = generate_random_token(24)
    contact.verification_token_hash = hash_secret(raw_verify_token)
    db.commit()

    send_contact_verification_notice(
        contact_name=contact.name,
        owner_profile_name=profile.display_first_name,
        verify_token=raw_verify_token,
        phone=contact.phone,
        email=contact.email,
    )
    return {"message": "Verification notice sent"}


@router.delete("/contacts/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_contact(
    contact_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    contact, profile = _get_owned_contact(db, contact_id, current_user)
    contact_name = contact.name
    profile_name = profile.display_first_name
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="contact.delete",
        target_type="emergency_contact",
        target_id=str(contact.id),
    )
    db.delete(contact)
    db.commit()
    notify_owner_security_event(
        user_id=current_user.id,
        to_email=current_user.email,
        subject="Emergency contact removed",
        summary=(
            f"Emergency contact '{contact_name}' was removed from "
            f"{profile_name}'s profile."
        ),
    )


def _confirm_headers(nonce: str) -> dict[str, str]:
    return {
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
        "X-Robots-Tag": "noindex",
        "Content-Security-Policy": (
            f"default-src 'none'; style-src 'nonce-{nonce}'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
        ),
    }


@router.get("/contacts/verify/{token}", response_class=HTMLResponse)
def preview_verify_contact(token: str, request: Request) -> HTMLResponse:
    """Render confirmation button so email/SMS link scanners do not auto-verify on GET."""
    nonce = secrets.token_urlsafe(16)
    return templates.TemplateResponse(
        request=request,
        name="confirm_action.html",
        context={
            "title": "Confirm Emergency Contact",
            "description": "Click below to confirm that you agree to receive emergency alerts.",
            "action_url": f"/api/contacts/verify/{token}",
            "button_label": "Confirm Emergency Contact",
            "token": "",
            "redirect_flag": False,
            "danger": False,
            "nonce": nonce,
        },
        headers=_confirm_headers(nonce),
    )


@router.post("/contacts/verify/{token}")
def verify_contact(token: str, db: Session = Depends(get_db)) -> dict[str, str]:
    contact = db.scalar(
        select(EmergencyContact).where(
            EmergencyContact.verification_token_hash == hash_secret(token)
        )
    )
    if contact is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.INVALID_VERIFICATION_TOKEN,
            detail="Invalid verification token",
        )
    contact.verified_at = datetime.now(UTC)
    contact.opted_out = False
    contact.opted_out_at = None
    db.commit()
    db.refresh(contact)
    return {
        "status": "verified",
        "contact_name": contact.name,
        "message": "You are now confirmed as an emergency contact.",
    }


@router.get("/contacts/opt-out/{token}", response_class=HTMLResponse)
def preview_opt_out_contact(token: str, request: Request) -> HTMLResponse:
    """Render confirmation button so link previews do not accidentally opt out contacts."""
    nonce = secrets.token_urlsafe(16)
    return templates.TemplateResponse(
        request=request,
        name="confirm_action.html",
        context={
            "title": "Opt Out of Emergency Alerts",
            "description": "Click below to stop receiving emergency alerts for this profile.",
            "action_url": f"/api/contacts/opt-out/{token}",
            "button_label": "Confirm Opt-Out",
            "token": "",
            "redirect_flag": False,
            "danger": True,
            "nonce": nonce,
        },
        headers=_confirm_headers(nonce),
    )


@router.post("/contacts/opt-out/{token}")
def opt_out_contact(token: str, db: Session = Depends(get_db)) -> dict[str, str]:
    contact = db.scalar(
        select(EmergencyContact).where(
            EmergencyContact.verification_token_hash == hash_secret(token)
        )
    )
    if contact is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.INVALID_OPT_OUT_TOKEN,
            detail="Invalid opt-out token",
        )
    now = datetime.now(UTC)
    contact.opted_out = True
    contact.opted_out_at = now
    contact.verified_at = None
    contact.show_number_on_page = False
    db.commit()
    return {
        "status": "opted_out",
        "message": "You have been opted out and will no longer receive alerts for this profile.",
    }
