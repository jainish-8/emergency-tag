import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, record_audit_log
from app.errors import AppError, ErrorCode
from app.models import DEFAULT_PUBLIC_FIELDS, Profile, User
from app.schemas import (
    MedicalDataPayload,
    ProfileCreate,
    ProfileResponse,
    ProfileUpdate,
)
from app.security import decrypt_json, encrypt_json

router = APIRouter(prefix="/api/profiles", tags=["profiles"])


def profile_to_response(profile: Profile) -> ProfileResponse:
    decrypted = decrypt_json(profile.medical_data_enc) if profile.medical_data_enc else {}
    public_fields = (
        list(profile.public_fields)
        if profile.public_fields is not None
        else list(DEFAULT_PUBLIC_FIELDS)
    )
    return ProfileResponse(
        id=profile.id,
        user_id=profile.user_id,
        display_first_name=profile.display_first_name,
        age_band=profile.age_band,
        blood_group=profile.blood_group,
        language=profile.language,
        alert_mode=profile.alert_mode,
        medical_data=MedicalDataPayload.model_validate(decrypted),
        public_fields=public_fields,
        last_verified_at=profile.last_verified_at,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


def get_owned_profile(db: Session, profile_id: uuid.UUID, user: User) -> Profile:
    profile = db.scalar(
        select(Profile).where(Profile.id == profile_id, Profile.user_id == user.id)
    )
    if profile is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.PROFILE_NOT_FOUND,
            detail="Profile not found",
        )
    return profile


@router.get("", response_model=list[ProfileResponse])
def list_profiles(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[ProfileResponse]:
    profiles = db.scalars(
        select(Profile)
        .where(Profile.user_id == current_user.id)
        .order_by(Profile.created_at.asc())
    ).all()
    return [profile_to_response(p) for p in profiles]


@router.post("", response_model=ProfileResponse, status_code=status.HTTP_201_CREATED)
def create_profile(
    payload: ProfileCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    encrypted_medical = encrypt_json(payload.medical_data.model_dump())
    profile = Profile(
        user_id=current_user.id,
        display_first_name=payload.display_first_name.strip(),
        age_band=payload.age_band,
        blood_group=payload.blood_group,
        language=payload.language,
        alert_mode=payload.alert_mode,
        medical_data_enc=encrypted_medical,
        public_fields=payload.public_fields,
    )
    db.add(profile)
    db.flush()
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="profile.create",
        target_type="profile",
        target_id=str(profile.id),
    )
    db.commit()
    db.refresh(profile)
    return profile_to_response(profile)


@router.get("/{profile_id}", response_model=ProfileResponse)
def get_profile(
    profile_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    profile = get_owned_profile(db, profile_id, current_user)
    return profile_to_response(profile)


@router.put("/{profile_id}", response_model=ProfileResponse)
def update_profile(
    profile_id: uuid.UUID,
    payload: ProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    profile = get_owned_profile(db, profile_id, current_user)
    now = datetime.now(UTC)

    if payload.display_first_name is not None:
        profile.display_first_name = payload.display_first_name.strip()
    if payload.age_band is not None:
        profile.age_band = payload.age_band
    if payload.blood_group is not None:
        profile.blood_group = payload.blood_group
    if payload.language is not None:
        profile.language = payload.language
    if payload.alert_mode is not None:
        profile.alert_mode = payload.alert_mode
    if payload.medical_data is not None:
        profile.medical_data_enc = encrypt_json(payload.medical_data.model_dump())
    if payload.public_fields is not None:
        profile.public_fields = payload.public_fields

    profile.last_verified_at = now
    profile.updated_at = now
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="profile.update",
        target_type="profile",
        target_id=str(profile.id),
    )
    db.commit()
    db.refresh(profile)
    return profile_to_response(profile)


@router.post("/{profile_id}/verify", response_model=ProfileResponse)
def confirm_profile_current(
    profile_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    profile = get_owned_profile(db, profile_id, current_user)
    profile.last_verified_at = datetime.now(UTC)
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="profile.verify",
        target_type="profile",
        target_id=str(profile.id),
    )
    db.commit()
    db.refresh(profile)
    return profile_to_response(profile)


@router.delete("/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_profile(
    profile_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    profile = get_owned_profile(db, profile_id, current_user)
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="profile.delete",
        target_type="profile",
        target_id=str(profile.id),
    )
    db.delete(profile)
    db.commit()
