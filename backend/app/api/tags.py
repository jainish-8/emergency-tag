import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.profiles import get_owned_profile
from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user, record_audit_log
from app.errors import AppError, ErrorCode
from app.models import Profile, Tag, User
from app.schemas import TagCreate, TagResponse, TagUpdate
from app.security import derive_token, hash_token
from app.services.qr import make_qr_svg, make_sticker_pdf, tag_url

router = APIRouter(prefix="/api/tags", tags=["tags"])


def tag_to_response(tag: Tag) -> TagResponse:
    settings = get_settings()
    public_url = tag_url(str(tag.id), tag.token_version) if tag.status != "revoked" else None
    return TagResponse(
        id=tag.id,
        profile_id=tag.profile_id,
        label=tag.label,
        tag_type=tag.type,
        token_version=tag.token_version,
        status=tag.status,  # type: ignore[arg-type]
        cooldown_seconds=(
            tag.cooldown_seconds
            if tag.cooldown_seconds is not None
            else settings.alert_cooldown_seconds
        ),
        daily_alert_cap=(
            tag.daily_alert_cap if tag.daily_alert_cap is not None else settings.daily_alert_cap
        ),
        public_url=public_url,
        created_at=tag.created_at,
    )


def _get_owned_tag(db: Session, tag_id: uuid.UUID, user: User) -> Tag:
    tag = db.scalar(
        select(Tag)
        .join(Profile, Tag.profile_id == Profile.id)
        .where(Tag.id == tag_id, Profile.user_id == user.id)
    )
    if tag is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.TAG_NOT_FOUND,
            detail="Tag not found",
        )
    return tag


@router.get("", response_model=list[TagResponse])
def list_tags(
    profile_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TagResponse]:
    stmt = (
        select(Tag)
        .join(Profile, Tag.profile_id == Profile.id)
        .where(Profile.user_id == current_user.id)
    )
    if profile_id is not None:
        stmt = stmt.where(Tag.profile_id == profile_id)
    stmt = stmt.order_by(Tag.created_at.desc())
    return [tag_to_response(t) for t in db.scalars(stmt).all()]


@router.post("", response_model=TagResponse, status_code=status.HTTP_201_CREATED)
def create_tag(
    payload: TagCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TagResponse:
    profile = get_owned_profile(db, payload.profile_id, current_user)
    tag = Tag(
        profile_id=profile.id,
        label=payload.label.strip(),
        type=payload.tag_type,
        token_hash="pending",
        token_version=1,
        status="active",
        cooldown_seconds=payload.cooldown_seconds,
        daily_alert_cap=payload.daily_alert_cap,
    )
    db.add(tag)
    db.flush()
    tag.token_hash = hash_token(derive_token(tag.id, tag.token_version))
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="tag.create",
        target_type="tag",
        target_id=str(tag.id),
    )
    db.commit()
    db.refresh(tag)
    return tag_to_response(tag)


@router.patch("/{tag_id}", response_model=TagResponse)
def update_tag(
    tag_id: uuid.UUID,
    payload: TagUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TagResponse:
    tag = _get_owned_tag(db, tag_id, current_user)
    if payload.label is not None:
        tag.label = payload.label.strip()
    if payload.tag_type is not None:
        tag.type = payload.tag_type
    if payload.cooldown_seconds is not None:
        tag.cooldown_seconds = payload.cooldown_seconds
    if payload.daily_alert_cap is not None:
        tag.daily_alert_cap = payload.daily_alert_cap
    if payload.status is not None:
        if tag.status == "revoked" and payload.status != "revoked":
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                error_code=ErrorCode.TAG_REVOKED,
                detail="Revoked tags cannot be resumed or paused; regenerate to issue a new token",
            )
        tag.status = payload.status
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="tag.update",
        target_type="tag",
        target_id=str(tag.id),
    )
    db.commit()
    db.refresh(tag)
    return tag_to_response(tag)


@router.post("/{tag_id}/pause", response_model=TagResponse)
def pause_tag(
    tag_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TagResponse:
    tag = _get_owned_tag(db, tag_id, current_user)
    if tag.status == "revoked":
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.TAG_REVOKED,
            detail="Revoked tags cannot be paused; regenerate to issue a new token",
        )
    tag.status = "paused"
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="tag.pause",
        target_type="tag",
        target_id=str(tag.id),
    )
    db.commit()
    db.refresh(tag)
    return tag_to_response(tag)


@router.post("/{tag_id}/resume", response_model=TagResponse)
def resume_tag(
    tag_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TagResponse:
    tag = _get_owned_tag(db, tag_id, current_user)
    if tag.status == "revoked":
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.TAG_REVOKED,
            detail="Revoked tags cannot be resumed; regenerate to issue a new token",
        )
    tag.status = "active"
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="tag.resume",
        target_type="tag",
        target_id=str(tag.id),
    )
    db.commit()
    db.refresh(tag)
    return tag_to_response(tag)


@router.post("/{tag_id}/revoke", response_model=TagResponse)
def revoke_tag(
    tag_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TagResponse:
    tag = _get_owned_tag(db, tag_id, current_user)
    tag.status = "revoked"
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="tag.revoke",
        target_type="tag",
        target_id=str(tag.id),
    )
    db.commit()
    db.refresh(tag)
    return tag_to_response(tag)


@router.post("/{tag_id}/regenerate", response_model=TagResponse)
def regenerate_tag(
    tag_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TagResponse:
    tag = _get_owned_tag(db, tag_id, current_user)
    tag.token_version += 1
    tag.token_hash = hash_token(derive_token(tag.id, tag.token_version))
    tag.status = "active"
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="tag.regenerate",
        target_type="tag",
        target_id=str(tag.id),
        metadata={"token_version": tag.token_version},
    )
    db.commit()
    db.refresh(tag)
    return tag_to_response(tag)


@router.get("/{tag_id}/qr.svg")
def download_tag_qr_svg(
    tag_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    tag = _get_owned_tag(db, tag_id, current_user)
    if tag.status == "revoked":
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.TAG_REVOKED,
            detail="Cannot download QR for a revoked tag; regenerate first",
        )
    svg = make_qr_svg(tag_url(str(tag.id), tag.token_version))
    return Response(
        content=svg,
        media_type="image/svg+xml",
        headers={"Content-Disposition": f'inline; filename="tag-{tag.id}.svg"'},
    )


@router.get("/{tag_id}/sticker.pdf")
def download_tag_sticker_pdf(
    tag_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    tag = _get_owned_tag(db, tag_id, current_user)
    if tag.status == "revoked":
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.TAG_REVOKED,
            detail="Cannot download sticker PDF for a revoked tag; regenerate first",
        )
    pdf = make_sticker_pdf(
        tag_url(str(tag.id), tag.token_version),
        label=tag.label,
        tag_type=tag.type,
    )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="sticker-{tag.id}.pdf"'},
    )
