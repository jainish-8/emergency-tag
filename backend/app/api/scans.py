import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.profiles import get_owned_profile
from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user, record_audit_log
from app.models import AlertDelivery, Profile, ScanEvent, Tag, User
from app.schemas import (
    ScanAlertStatusItem,
    ScanHistoryItem,
    TestAlertRequest,
    TestAlertResponse,
)
from app.security import generate_random_token, hash_token
from app.workers.alert_worker import _deliver_claimed_alert

router = APIRouter(prefix="/api", tags=["scans"])


@router.get("/scans", response_model=list[ScanHistoryItem])
def list_scan_history(
    profile_id: uuid.UUID | None = Query(default=None),
    tag_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ScanHistoryItem]:
    stmt = (
        select(ScanEvent)
        .join(Tag, ScanEvent.tag_id == Tag.id)
        .join(Profile, Tag.profile_id == Profile.id)
        .options(
            joinedload(ScanEvent.tag).joinedload(Tag.profile),
            joinedload(ScanEvent.alerts).joinedload(AlertDelivery.contact),
        )
        .where(Profile.user_id == current_user.id)
    )
    if profile_id is not None:
        stmt = stmt.where(Profile.id == profile_id)
    if tag_id is not None:
        stmt = stmt.where(Tag.id == tag_id)

    scans = db.scalars(stmt.order_by(ScanEvent.scanned_at.desc()).limit(limit)).unique().all()
    items: list[ScanHistoryItem] = []
    for s in scans:
        items.append(
            ScanHistoryItem(
                id=s.id,
                tag_id=s.tag_id,
                tag_label=s.tag.label,
                profile_id=s.tag.profile_id,
                profile_name=s.tag.profile.display_first_name,
                scanned_at=s.scanned_at,
                is_bot=s.is_bot,
                is_test=s.is_test,
                alerts_queued=s.alerts_queued,
                suppressed_reason=s.suppressed_reason,
                acknowledged_at=s.acknowledged_at,
                shared_lat=s.shared_lat,
                shared_lng=s.shared_lng,
                alerts=[
                    ScanAlertStatusItem(
                        id=a.id,
                        contact_name=a.contact.name if a.contact else "Contact",
                        channel=a.channel,
                        status=a.status,
                        attempt_count=a.attempt_count,
                        sent_at=a.sent_at,
                        last_error=a.last_error,
                    )
                    for a in s.alerts
                ],
            )
        )
    return items


@router.post("/alerts/test", response_model=TestAlertResponse)
def send_test_alert(
    payload: TestAlertRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TestAlertResponse:
    profile = get_owned_profile(db, payload.profile_id, current_user)
    active_contacts = [c for c in profile.contacts if not c.opted_out]
    if not active_contacts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Add at least one active emergency contact before sending a test alert",
        )

    tag = next((t for t in profile.tags if t.status != "revoked"), None)
    if tag is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Create an active or paused tag before sending a test alert",
        )

    now = datetime.now(UTC)
    raw_alert_token = generate_random_token(24)
    ev = ScanEvent(
        tag_id=tag.id,
        scanned_at=now,
        is_bot=False,
        is_test=True,
        ua_class="owner_test",
        alerts_queued=True,
        alert_token_hash=hash_token(raw_alert_token),
        alert_token_expires_at=now + timedelta(hours=24),
    )
    db.add(ev)
    db.flush()

    alert_context = {
        "raw_alert_token": raw_alert_token,
        "tag_label": tag.label,
        "first_name": f"[TEST] {profile.display_first_name}",
    }
    created_alerts: list[AlertDelivery] = []
    for contact in active_contacts:
        if contact.phone:
            created_alerts.append(
                AlertDelivery(
                    scan_event_id=ev.id,
                    contact_id=contact.id,
                    channel="sms",
                    status="processing",
                    payload=dict(alert_context),
                    next_attempt_at=now,
                )
            )
        if contact.email:
            created_alerts.append(
                AlertDelivery(
                    scan_event_id=ev.id,
                    contact_id=contact.id,
                    channel="email",
                    status="processing",
                    payload=dict(alert_context),
                    next_attempt_at=now,
                )
            )

    if not created_alerts:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Contacts must have a phone number or email address",
        )

    db.add_all(created_alerts)
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="alerts.test",
        target_type="profile",
        target_id=str(profile.id),
    )
    db.commit()

    alert_ids = [a.id for a in created_alerts]
    for alert_id in alert_ids:
        _deliver_claimed_alert(db, alert_id, now=now)

    db.expire_all()
    refreshed = list(
        db.scalars(select(AlertDelivery).where(AlertDelivery.id.in_(alert_ids))).all()
    )
    sent_count = sum(1 for a in refreshed if a.status == "sent")
    failed_count = len(refreshed) - sent_count

    settings = get_settings()
    return TestAlertResponse(
        scan_event_id=ev.id,
        queued_count=len(refreshed),
        sent_count=sent_count,
        failed_count=failed_count,
        alert_url=f"{settings.PUBLIC_BASE_URL}/a/{raw_alert_token}",
    )
