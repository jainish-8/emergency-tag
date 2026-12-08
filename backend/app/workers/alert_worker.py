"""Outbox alert worker: claims pending/due alerts with SKIP LOCKED and delivers them.

Usage:
    python -m app.workers.alert_worker --once
    python -m app.workers.alert_worker --poll-interval 2.0
"""
import argparse
import logging
import signal
import threading
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.db import SessionLocal
from app.models import AlertDelivery, AuditLog, ScanEvent, Tag
from app.redaction import configure_redacting_logging, redact_secrets
from app.services.notifications import (
    DeliveryResult,
    send_ops_alarm_email,
    send_scan_alert,
)

logger = logging.getLogger("resq.alert_worker")

CLAIM_BATCH_SIZE = 20
MAX_ATTEMPTS = 3
CLAIMABLE_STATUSES = ("pending", "queued", "failed")


def compute_backoff_seconds(attempt_index: int) -> int:
    """Compute exponential backoff delay (30 * 2**attempt_index seconds)."""
    return 30 * (2**attempt_index)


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


def _emit_sms_spend_alarm(
    db: Session,
    *,
    action: str,
    day_key: str,
    current_spend: float,
    cap: float,
    subject: str,
    body: str,
) -> None:
    day_start = datetime.strptime(day_key, "%Y-%m-%d").replace(tzinfo=UTC)
    already_logged = db.scalar(
        select(AuditLog.id).where(
            AuditLog.action == action,
            AuditLog.created_at >= day_start,
        )
    )
    if already_logged is not None:
        return

    db.add(
        AuditLog(
            actor_user_id=None,
            action=action,
            target_type="sms_budget",
            target_id=day_key,
            metadata_json={"spend": round(current_spend, 4), "cap": round(cap, 4)},
        )
    )
    db.commit()
    try:
        send_ops_alarm_email(subject=subject, body=body)
    except Exception:
        logger.exception("Failed to send SMS spend alarm email for %s", day_key)


def _check_sms_controls(db: Session, alert: AlertDelivery, now: datetime) -> str | None:
    """Enforce global SMS kill switch and daily spend cap. Returns error reason if blocked."""
    settings = get_settings()
    if settings.SMS_KILL_SWITCH:
        logger.warning("Global SMS kill switch enabled; skipping SMS alert %s", alert.id)
        return "SMS delivery disabled by global kill switch"

    cap = settings.DAILY_SMS_SPEND_CAP
    cost = settings.SMS_COST_PER_MESSAGE
    if cap < 0 or cost <= 0:
        return None

    utc_now = now.astimezone(UTC) if now.tzinfo else now.replace(tzinfo=UTC)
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
        _emit_sms_spend_alarm(
            db,
            action="ops.sms_spend_cap_reached",
            day_key=day_key,
            current_spend=current_spend,
            cap=cap,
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
        _emit_sms_spend_alarm(
            db,
            action="ops.sms_spend_warning",
            day_key=day_key,
            current_spend=projected_spend,
            cap=cap,
            subject=f"[{settings.APP_NAME}] WARNING: Daily SMS spend at 80% of cap",
            body=(
                f"Daily SMS spend reached {projected_spend:.2f} of {cap:.2f} cap on {day_key}."
            ),
        )
    return None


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
            .joinedload(Tag.profile),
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

    current_time = now or datetime.now(UTC)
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
    else:
        prior_attempts = alert.attempt_count
        new_attempts = prior_attempts + 1
        alert.status = "failed"
        alert.attempt_count = new_attempts
        alert.last_error = redact_secrets(result.error or "Delivery failed")[:500]
        if new_attempts < MAX_ATTEMPTS:
            backoff_seconds = compute_backoff_seconds(prior_attempts)
            alert.next_attempt_at = finish_time + timedelta(seconds=backoff_seconds)
        else:
            alert.next_attempt_at = None

    db.commit()


def process_due_alerts(
    db: Session,
    *,
    batch_size: int = CLAIM_BATCH_SIZE,
    now: datetime | None = None,
) -> int:
    """Claim due alerts (releasing row locks before I/O) and send them."""
    claimed_ids = claim_due_alerts(db, batch_size=batch_size, now=now)
    for alert_id in claimed_ids:
        _deliver_claimed_alert(db, alert_id, now=now)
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
            processed = process_due_alerts(db)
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
