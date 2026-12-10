"""Outbox alert worker: claims pending/due alerts with SKIP LOCKED and delivers them.

Usage:
    python -m app.workers.alert_worker --once
    python -m app.workers.alert_worker --poll-interval 2.0
"""
import argparse
import logging
import random
import signal
import threading
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.db import SessionLocal
from app.models import AlertDelivery, AuditLog, Profile, ScanEvent, Tag, WorkerHeartbeat
from app.redaction import configure_redacting_logging, redact_secrets
from app.services.notifications import (
    DeliveryResult,
    send_alert_delivery_failure_notice,
    send_ops_alarm_email,
    send_scan_alert,
)

logger = logging.getLogger("resq.alert_worker")
_RNG = random.SystemRandom()

CLAIM_BATCH_SIZE = 20
MAX_ATTEMPTS = 3
CLAIMABLE_STATUSES = ("pending", "queued", "failed")


def compute_backoff_seconds(
    attempt_index: int, *, jitter_ratio: float | None = None
) -> int:
    """Compute exponential backoff delay (30 * 2**attempt_index seconds) with jitter."""
    base = 30 * (2**attempt_index)
    ratio = max(
        0.0,
        get_settings().ALERT_RETRY_JITTER_RATIO if jitter_ratio is None else jitter_ratio,
    )
    if ratio == 0.0:
        return base
    jitter_delta = round(base * ratio)
    return max(1, base + _RNG.randint(-jitter_delta, jitter_delta))


def build_claim_query(now: datetime, *, batch_size: int = CLAIM_BATCH_SIZE):
    """Build the FOR UPDATE SKIP LOCKED query to claim due AlertDelivery rows."""
    return (
        select(AlertDelivery)
        .where(
            AlertDelivery.status.in_(CLAIMABLE_STATUSES),
            AlertDelivery.sent_at.is_(None),
            AlertDelivery.attempt_count < MAX_ATTEMPTS,
            or_(
                AlertDelivery.next_attempt_at.is_(None),
                AlertDelivery.next_attempt_at <= now,
            ),
        )
        .order_by(
            AlertDelivery.next_attempt_at.asc().nulls_first(),
            AlertDelivery.created_at.asc(),
        )
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    )


def claim_due_alerts(
    db: Session,
    *,
    batch_size: int = CLAIM_BATCH_SIZE,
    now: datetime | None = None,
) -> list[uuid.UUID]:
    """Claim up to batch_size due alerts, mark them 'processing', and commit."""
    current_time = now or datetime.now(UTC)
    rows = list(db.scalars(build_claim_query(current_time, batch_size=batch_size)).all())
    if not rows:
        return []

    claimed_ids: list[uuid.UUID] = []
    for row in rows:
        row.status = "processing"
        claimed_ids.append(row.id)
    db.commit()
    return claimed_ids


def _mark_permanent_failure(db: Session, alert: AlertDelivery, reason: str) -> None:
    alert.status = "failed"
    alert.attempt_count = MAX_ATTEMPTS
    alert.next_attempt_at = None
    alert.last_error = redact_secrets(reason)[:500]
    db.commit()


def _emit_ops_alarm(
    db: Session,
    *,
    action: str,
    target_type: str,
    target_id: str,
    period_start: datetime,
    metadata: dict[str, Any],
    subject: str,
    body: str,
) -> None:
    already_logged = db.scalar(
        select(AuditLog.id).where(
            AuditLog.action == action,
            AuditLog.target_id == target_id,
            AuditLog.created_at >= period_start,
        )
    )
    if already_logged is not None:
        return

    db.add(
        AuditLog(
            actor_user_id=None,
            action=action,
            target_type=target_type,
            target_id=target_id,
            metadata_json=metadata,
        )
    )
    db.commit()
    try:
        send_ops_alarm_email(subject=subject, body=body)
    except Exception:
        logger.exception("Failed to send ops alarm email for %s (%s)", action, target_id)


def _check_sms_controls(db: Session, alert: AlertDelivery, now: datetime) -> str | None:
    """Enforce global SMS kill switch, monthly SMS cap, and daily spend cap."""
    settings = get_settings()
    if settings.SMS_KILL_SWITCH:
        logger.warning("Global SMS kill switch enabled; skipping SMS alert %s", alert.id)
        return "SMS delivery disabled by global kill switch"

    utc_now = now.astimezone(UTC) if now.tzinfo else now.replace(tzinfo=UTC)

    # Global monthly SMS cap (count-based) with 80% warning alarm
    monthly_cap = settings.MONTHLY_SMS_CAP
    if monthly_cap >= 0:
        month_start = utc_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        month_key = month_start.strftime("%Y-%m")
        sent_this_month = (
            db.scalar(
                select(func.count())
                .select_from(AlertDelivery)
                .where(
                    AlertDelivery.channel == "sms",
                    AlertDelivery.status == "sent",
                    AlertDelivery.sent_at >= month_start,
                )
            )
            or 0
        )
        projected_month = sent_this_month + 1
        if projected_month > monthly_cap:
            logger.critical(
                "Monthly SMS cap reached (sent=%d, cap=%d) for %s; blocking alert %s",
                sent_this_month,
                monthly_cap,
                month_key,
                alert.id,
            )
            _emit_ops_alarm(
                db,
                action="ops.monthly_sms_cap_reached",
                target_type="sms_budget",
                target_id=month_key,
                period_start=month_start,
                metadata={"sent": sent_this_month, "cap": monthly_cap},
                subject=f"[{settings.APP_NAME}] ALARM: Monthly SMS cap reached",
                body=(
                    f"Monthly SMS count has reached {sent_this_month} "
                    f"(cap: {monthly_cap}) in {month_key}. Further SMS deliveries are blocked."
                ),
            )
            return "Monthly SMS cap reached"

        monthly_warn_threshold = max(1, int(monthly_cap * settings.SMS_SPEND_ALARM_THRESHOLD))
        if monthly_cap > 0 and projected_month >= monthly_warn_threshold:
            logger.warning(
                "Monthly SMS count reached %.0f%% threshold (projected=%d, cap=%d) in %s",
                settings.SMS_SPEND_ALARM_THRESHOLD * 100,
                projected_month,
                monthly_cap,
                month_key,
            )
            _emit_ops_alarm(
                db,
                action="ops.monthly_sms_warning",
                target_type="sms_budget",
                target_id=month_key,
                period_start=month_start,
                metadata={"sent": projected_month, "cap": monthly_cap},
                subject=f"[{settings.APP_NAME}] WARNING: Monthly SMS usage at 80% of cap",
                body=(
                    f"Monthly SMS usage reached {projected_month} of {monthly_cap} "
                    f"in {month_key}."
                ),
            )

    # Daily spending cap with 80% warning alarm
    cap = settings.DAILY_SMS_SPEND_CAP
    cost = settings.SMS_COST_PER_MESSAGE
    if cap < 0 or cost <= 0:
        return None

    day_start = utc_now.replace(hour=0, minute=0, second=0, microsecond=0)
    day_key = day_start.strftime("%Y-%m-%d")

    sent_today = (
        db.scalar(
            select(func.count())
            .select_from(AlertDelivery)
            .where(
                AlertDelivery.channel == "sms",
                AlertDelivery.status == "sent",
                AlertDelivery.sent_at >= day_start,
            )
        )
        or 0
    )
    current_spend = sent_today * cost
    projected_spend = (sent_today + 1) * cost

    if projected_spend > cap:
        logger.critical(
            "Daily SMS spend cap reached (spend=%.2f, cap=%.2f) for %s; blocking alert %s",
            current_spend,
            cap,
            day_key,
            alert.id,
        )
        _emit_ops_alarm(
            db,
            action="ops.sms_spend_cap_reached",
            target_type="sms_budget",
            target_id=day_key,
            period_start=day_start,
            metadata={"spend": round(current_spend, 4), "cap": round(cap, 4)},
            subject=f"[{settings.APP_NAME}] ALARM: Daily SMS spending cap reached",
            body=(
                f"Daily SMS spend has reached {current_spend:.2f} (cap: {cap:.2f}) on {day_key}. "
                f"Further SMS deliveries are blocked."
            ),
        )
        return "Daily SMS spending cap reached"

    threshold = cap * settings.SMS_SPEND_ALARM_THRESHOLD
    if cap > 0 and projected_spend >= threshold:
        logger.warning(
            "Daily SMS spend reached %.0f%% threshold (projected=%.2f, cap=%.2f) on %s",
            settings.SMS_SPEND_ALARM_THRESHOLD * 100,
            projected_spend,
            cap,
            day_key,
        )
        _emit_ops_alarm(
            db,
            action="ops.sms_spend_warning",
            target_type="sms_budget",
            target_id=day_key,
            period_start=day_start,
            metadata={"spend": round(projected_spend, 4), "cap": round(cap, 4)},
            subject=f"[{settings.APP_NAME}] WARNING: Daily SMS spend at 80% of cap",
            body=(
                f"Daily SMS spend reached {projected_spend:.2f} of {cap:.2f} cap on {day_key}."
            ),
        )
    return None


def _trigger_sms_email_fallback(
    db: Session,
    alert: AlertDelivery,
    contact: Any,
    payload: dict[str, Any],
    finish_time: datetime,
) -> None:
    """If SMS fails twice, log the failure and send an email immediately if reachable."""
    if not contact.email or contact.opted_out or get_settings().ALERTS_KILL_SWITCH:
        return

    existing_email = db.scalar(
        select(AlertDelivery).where(
            AlertDelivery.scan_event_id == alert.scan_event_id,
            AlertDelivery.contact_id == alert.contact_id,
            AlertDelivery.channel == "email",
        )
    )
    if existing_email is not None:
        if existing_email.status == "sent" or existing_email.sent_at is not None:
            return
        if existing_email.status in CLAIMABLE_STATUSES:
            existing_email.status = "processing"
            db.commit()
            logger.warning(
                "SMS alert %s failed twice; delivering queued email fallback %s immediately",
                alert.id,
                existing_email.id,
            )
            _deliver_claimed_alert(db, existing_email.id, now=finish_time)
        return

    fallback_alert = AlertDelivery(
        scan_event_id=alert.scan_event_id,
        contact_id=alert.contact_id,
        channel="email",
        status="processing",
        payload=dict(payload),
        next_attempt_at=None,
    )
    db.add(fallback_alert)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return

    logger.warning(
        "SMS alert %s failed twice; sending immediate email fallback %s for scan %s",
        alert.id,
        fallback_alert.id,
        alert.scan_event_id,
    )
    _deliver_claimed_alert(db, fallback_alert.id, now=finish_time)


def _notify_owner_permanent_failure(
    db: Session,
    alert: AlertDelivery,
    profile: Profile | None,
    contact: Any,
    reason: str,
) -> None:
    if profile is None or profile.user is None:
        return
    owner = profile.user
    db.add(
        AuditLog(
            actor_user_id=owner.id,
            action="alert.delivery_failed",
            target_type="alert",
            target_id=str(alert.id),
            metadata_json={"channel": alert.channel, "contact_name": contact.name},
        )
    )
    db.commit()
    try:
        send_alert_delivery_failure_notice(
            to_email=owner.email,
            holder_name=profile.display_first_name,
            contact_name=contact.name,
            channel=alert.channel,
            reason=reason,
        )
    except Exception:
        logger.exception("Failed to notify owner of alert %s permanent failure", alert.id)


def _deliver_claimed_alert(
    db: Session,
    alert_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> None:
    alert = db.scalar(
        select(AlertDelivery)
        .options(
            joinedload(AlertDelivery.contact),
            joinedload(AlertDelivery.scan_event)
            .joinedload(ScanEvent.tag)
            .joinedload(Tag.profile)
            .joinedload(Profile.user),
        )
        .where(AlertDelivery.id == alert_id)
    )
    if alert is None or alert.status == "sent" or alert.sent_at is not None:
        return

    contact = alert.contact
    if contact is None or contact.opted_out:
        _mark_permanent_failure(db, alert, "Contact opted out or missing")
        return

    recipient = contact.email if alert.channel == "email" else contact.phone
    payload = alert.payload if isinstance(alert.payload, dict) else {}
    raw_alert_token = payload.get("raw_alert_token")
    if not recipient or not isinstance(raw_alert_token, str) or not raw_alert_token:
        _mark_permanent_failure(db, alert, "Missing recipient or alert token")
        return

    settings = get_settings()
    current_time = now or datetime.now(UTC)
    if settings.ALERTS_KILL_SWITCH:
        logger.warning("Global alerts kill switch enabled; skipping alert %s", alert.id)
        _mark_permanent_failure(db, alert, "All emergency alerts disabled by global kill switch")
        return

    if alert.channel == "whatsapp" and settings.WHATSAPP_KILL_SWITCH:
        logger.warning("Global WhatsApp kill switch enabled; skipping alert %s", alert.id)
        _mark_permanent_failure(db, alert, "WhatsApp delivery disabled by global kill switch")
        return

    if alert.channel == "sms":
        blocked_reason = _check_sms_controls(db, alert, current_time)
        if blocked_reason is not None:
            _mark_permanent_failure(db, alert, blocked_reason)
            return

    scan_event = alert.scan_event
    profile = scan_event.tag.profile if scan_event and scan_event.tag else None
    display_first_name = payload.get("first_name") or (
        profile.display_first_name if profile is not None else None
    )
    shared_lat = scan_event.shared_lat if scan_event is not None else None
    shared_lng = scan_event.shared_lng if scan_event is not None else None

    try:
        result = send_scan_alert(
            alert.channel,
            recipient=recipient,
            display_first_name=display_first_name,
            raw_alert_token=raw_alert_token,
            shared_lat=shared_lat,
            shared_lng=shared_lng,
        )
    except Exception as exc:
        logger.exception("Alert %s delivery raised an exception", alert.id)
        result = DeliveryResult(ok=False, error=redact_secrets(str(exc)))

    finish_time = now or datetime.now(UTC)
    if result.ok:
        alert.status = "sent"
        alert.sent_at = finish_time
        alert.provider_message_id = result.provider_message_id
        alert.next_attempt_at = None
        alert.last_error = None
        db.commit()
        return

    prior_attempts = alert.attempt_count
    new_attempts = prior_attempts + 1
    alert.status = "failed"
    alert.attempt_count = new_attempts
    failure_reason = redact_secrets(result.error or "Delivery failed")[:500]
    alert.last_error = failure_reason
    if new_attempts < MAX_ATTEMPTS:
        backoff_seconds = compute_backoff_seconds(prior_attempts)
        alert.next_attempt_at = finish_time + timedelta(seconds=backoff_seconds)
    else:
        alert.next_attempt_at = None

    db.commit()

    if alert.channel == "sms" and new_attempts == 2:
        _trigger_sms_email_fallback(db, alert, contact, payload, finish_time)

    if new_attempts >= MAX_ATTEMPTS:
        _notify_owner_permanent_failure(db, alert, profile, contact, failure_reason)


def record_worker_heartbeat(
    db: Session,
    *,
    worker_name: str = "alert_worker",
    processed_count: int = 0,
    last_error: str | None = None,
    now: datetime | None = None,
) -> None:
    """Atomically upsert the worker heartbeat timestamp for uptime monitoring."""
    current_time = now or datetime.now(UTC)
    safe_error = redact_secrets(last_error)[:500] if last_error else None
    dialect = db.get_bind().dialect.name
    values = {
        "worker_name": worker_name,
        "last_heartbeat_at": current_time,
        "last_processed_count": processed_count,
        "last_error": safe_error,
        "updated_at": current_time,
    }
    update_values = {
        "last_heartbeat_at": current_time,
        "last_processed_count": processed_count,
        "last_error": safe_error,
        "updated_at": current_time,
    }

    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        stmt = (
            pg_insert(WorkerHeartbeat)
            .values(**values)
            .on_conflict_do_update(
                index_elements=[WorkerHeartbeat.worker_name],
                set_=update_values,
            )
        )
        db.execute(stmt)
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert

        stmt = (
            sqlite_insert(WorkerHeartbeat)
            .values(**values)
            .on_conflict_do_update(
                index_elements=[WorkerHeartbeat.worker_name],
                set_=update_values,
            )
        )
        db.execute(stmt)
    else:
        existing = db.get(WorkerHeartbeat, worker_name)
        if existing is None:
            db.add(WorkerHeartbeat(**values))
        else:
            for key, val in update_values.items():
                setattr(existing, key, val)
    db.commit()


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def check_worker_health_and_backlog(
    db: Session,
    *,
    worker_name: str = "alert_worker",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Evaluate worker heartbeat freshness and pending backlog; emit ops alarm if degraded."""
    settings = get_settings()
    current_time = _as_utc(now or datetime.now(UTC))

    heartbeat = db.get(WorkerHeartbeat, worker_name)
    heartbeat_age_seconds: float | None = None
    worker_alive = False
    if heartbeat is not None:
        hb_time = _as_utc(heartbeat.last_heartbeat_at)
        heartbeat_age_seconds = max(0.0, (current_time - hb_time).total_seconds())
        worker_alive = heartbeat_age_seconds <= settings.WORKER_HEARTBEAT_MAX_AGE_SECONDS

    pending_rows = list(
        db.execute(
            select(AlertDelivery.next_attempt_at, AlertDelivery.created_at).where(
                AlertDelivery.status.in_(("pending", "queued")),
                AlertDelivery.sent_at.is_(None),
            )
        ).all()
    )
    pending_count = len(pending_rows)
    oldest_pending_age_seconds: float | None = None
    if pending_rows:
        oldest_due = min(_as_utc(next_at or created_at) for next_at, created_at in pending_rows)
        oldest_pending_age_seconds = max(0.0, (current_time - oldest_due).total_seconds())

    backlog_ok = pending_count <= settings.ALERT_BACKLOG_MAX_COUNT and (
        oldest_pending_age_seconds is None
        or oldest_pending_age_seconds <= settings.ALERT_BACKLOG_MAX_AGE_SECONDS
    )
    healthy = worker_alive and backlog_ok

    if not healthy:
        logger.critical(
            "Alert worker degraded (alive=%s, hb_age=%s, pending=%d, oldest_age=%s)",
            worker_alive,
            heartbeat_age_seconds,
            pending_count,
            oldest_pending_age_seconds,
        )
        _emit_ops_alarm(
            db,
            action="ops.worker_unhealthy",
            target_type="alert_worker",
            target_id=worker_name,
            period_start=current_time - timedelta(minutes=15),
            metadata={
                "worker_alive": worker_alive,
                "heartbeat_age_seconds": heartbeat_age_seconds,
                "pending_count": pending_count,
                "oldest_pending_age_seconds": oldest_pending_age_seconds,
            },
            subject=f"[{settings.APP_NAME}] ALARM: Alert worker heartbeat or backlog degraded",
            body=(
                f"Worker alive: {worker_alive}, heartbeat age: {heartbeat_age_seconds}s, "
                f"pending alerts: {pending_count}, oldest pending age: "
                f"{oldest_pending_age_seconds}s."
            ),
        )

    return {
        "healthy": healthy,
        "worker_alive": worker_alive,
        "heartbeat_age_seconds": heartbeat_age_seconds,
        "pending_count": pending_count,
        "oldest_pending_age_seconds": oldest_pending_age_seconds,
    }


def process_due_alerts(
    db: Session,
    *,
    batch_size: int = CLAIM_BATCH_SIZE,
    now: datetime | None = None,
) -> int:
    """Claim due alerts (releasing row locks before I/O), send them, and update heartbeat."""
    claimed_ids = claim_due_alerts(db, batch_size=batch_size, now=now)
    for alert_id in claimed_ids:
        _deliver_claimed_alert(db, alert_id, now=now)
    record_worker_heartbeat(db, processed_count=len(claimed_ids), now=now)
    return len(claimed_ids)


def run_worker_loop(*, poll_interval_seconds: float = 2.0, once: bool = False) -> None:
    """Run the alert worker once or as a graceful polling loop."""
    stop_event = threading.Event()

    def _handle_stop(signum, _frame) -> None:
        logger.info("Received signal %s; shutting down alert worker...", signum)
        stop_event.set()

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGINT, _handle_stop)
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, _handle_stop)

    while not stop_event.is_set():
        processed = 0
        with SessionLocal() as db:
            try:
                processed = process_due_alerts(db)
            except Exception as exc:
                logger.exception("Alert worker poll cycle failed")
                record_worker_heartbeat(db, processed_count=0, last_error=str(exc))
        if once:
            break
        if processed == 0:
            stop_event.wait(poll_interval_seconds)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Process queued emergency alert deliveries.")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process a single batch of due alerts and exit.",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=2.0,
        help="Seconds to wait between empty polls (default: 2.0).",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    configure_redacting_logging()
    run_worker_loop(poll_interval_seconds=args.poll_interval, once=args.once)


if __name__ == "__main__":
    main()
