from datetime import timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.models import AlertDelivery, EmergencyContact, ScanEvent, utcnow
from app.security import encrypt_json, hash_token
from app.services.notifications import (
    DeliveryResult,
    format_scan_alert_message,
    get_captured_messages,
    get_email_provider,
    get_sms_provider,
    get_whatsapp_provider,
)
from app.services.scans import record_scan
from app.workers import alert_worker
from app.workers.alert_worker import (
    MAX_ATTEMPTS,
    build_claim_query,
    process_due_alerts,
)
from tests.conftest import BROWSER_UA


def test_claim_commits_processing_before_provider_call_and_marks_sent(db, make_tag, monkeypatch):
    tag, _ = make_tag()
    ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4")
    assert len(ev.alerts) == 2

    # Verify both 'pending' and 'queued' alerts are claimable
    ev.alerts[1].status = "queued"
    db.commit()

    observed_statuses_during_send = []
    original_send = alert_worker.send_scan_alert

    def spy_send(*args, **kwargs):
        # Independent query confirms 'processing' was committed before provider I/O
        db.expire_all()
        statuses = list(db.scalars(select(AlertDelivery.status)).all())
        observed_statuses_during_send.append(statuses)
        return original_send(*args, **kwargs)

    monkeypatch.setattr(alert_worker, "send_scan_alert", spy_send)

    processed = process_due_alerts(db)
    assert processed == 2
    assert len(observed_statuses_during_send) == 2
    assert "processing" in observed_statuses_during_send[0]

    db.expire_all()
    alerts = list(db.scalars(select(AlertDelivery)).all())
    assert all(a.status == "sent" for a in alerts)
    assert all(a.sent_at is not None for a in alerts)
    assert all(a.provider_message_id is not None for a in alerts)
    assert all(a.next_attempt_at is None for a in alerts)
    assert len(get_captured_messages()) == 2


def test_worker_claims_at_most_20_alerts_per_batch(db, make_tag):
    tag, _ = make_tag()
    contact = tag.profile.contacts[0]
    now = utcnow()
    for i in range(25):
        ev = ScanEvent(tag_id=tag.id, is_bot=False, is_test=False, alerts_queued=True)
        db.add(ev)
        db.flush()
        db.add(
            AlertDelivery(
                scan_event_id=ev.id,
                contact_id=contact.id,
                channel="sms",
                status="queued",
                payload={"raw_alert_token": f"tok-{i}", "first_name": "Rohan"},
                next_attempt_at=now - timedelta(seconds=1),
            )
        )
    db.commit()

    first_batch = process_due_alerts(db, now=now)
    assert first_batch == 20
    assert (
        db.scalar(
            select(func.count())
            .select_from(AlertDelivery)
            .where(AlertDelivery.status == "sent")
        )
        == 20
    )

    second_batch = process_due_alerts(db, now=now)
    assert second_batch == 5
    assert (
        db.scalar(
            select(func.count())
            .select_from(AlertDelivery)
            .where(AlertDelivery.status == "sent")
        )
        == 25
    )


def test_claim_query_uses_for_update_skip_locked_on_postgres():
    stmt = build_claim_query(utcnow(), batch_size=20)
    sql = str(stmt.compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE SKIP LOCKED" in sql
    assert "LIMIT" in sql


def test_postgres_skip_locked_across_two_sessions(test_engine, db, make_tag):
    if test_engine.dialect.name != "postgresql":
        pytest.skip("Live two-session SKIP LOCKED concurrency test requires PostgreSQL")

    tag, _ = make_tag()
    contact = tag.profile.contacts[0]
    now = utcnow()
    for i in range(4):
        ev = ScanEvent(tag_id=tag.id, alerts_queued=True)
        db.add(ev)
        db.flush()
        db.add(
            AlertDelivery(
                scan_event_id=ev.id,
                contact_id=contact.id,
                channel="sms",
                status="queued",
                payload={"raw_alert_token": f"pg-tok-{i}"},
                next_attempt_at=now,
            )
        )
    db.commit()

    SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    s1 = SessionFactory()
    s2 = SessionFactory()
    try:
        rows_1 = list(s1.scalars(build_claim_query(now, batch_size=2)).all())
        rows_2 = list(s2.scalars(build_claim_query(now, batch_size=2)).all())
        ids_1 = {r.id for r in rows_1}
        ids_2 = {r.id for r in rows_2}
        assert len(ids_1) == 2
        assert len(ids_2) == 2
        assert ids_1.isdisjoint(ids_2)
    finally:
        s1.rollback()
        s2.rollback()
        s1.close()
        s2.close()


def test_exponential_backoff_and_dead_letter_after_3_attempts(db, make_tag, monkeypatch):
    monkeypatch.setattr(get_settings(), "ALERT_RETRY_JITTER_RATIO", 0.0)
    tag, _ = make_tag(
        contacts=[
            EmergencyContact(
                name="Mom",
                phone="+919999900000",
                priority=1,
            )
        ]
    )
    t0 = utcnow()
    ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4", now=t0)
    assert len(ev.alerts) == 1
    alert_id = ev.alerts[0].id

    long_error = "Gateway timeout: " + ("X" * 600)

    def failing_send(*args, **kwargs):
        return DeliveryResult(ok=False, error=long_error)

    monkeypatch.setattr(alert_worker, "send_scan_alert", failing_send)

    # Attempt 1 (0 -> 1): 30 * 2**0 = 30s backoff
    assert process_due_alerts(db, now=t0) == 1
    db.expire_all()
    a = db.get(AlertDelivery, alert_id)
    assert a.status == "failed"
    assert a.attempt_count == 1
    assert a.last_error is not None and len(a.last_error) == 500
    next_1 = a.next_attempt_at.replace(tzinfo=t0.tzinfo)
    assert next_1 == t0 + timedelta(seconds=30)

    # Too early -> not claimed
    assert process_due_alerts(db, now=t0 + timedelta(seconds=29)) == 0

    # Attempt 2 (1 -> 2): 30 * 2**1 = 60s backoff
    t1 = t0 + timedelta(seconds=30)
    assert process_due_alerts(db, now=t1) == 1
    db.expire_all()
    a = db.get(AlertDelivery, alert_id)
    assert a.attempt_count == 2
    next_2 = a.next_attempt_at.replace(tzinfo=t0.tzinfo)
    assert next_2 == t1 + timedelta(seconds=60)

    assert process_due_alerts(db, now=t1 + timedelta(seconds=59)) == 0

    # Attempt 3 (2 -> 3): dead-letter (no further next_attempt_at)
    t2 = t1 + timedelta(seconds=60)
    assert process_due_alerts(db, now=t2) == 1
    db.expire_all()
    a = db.get(AlertDelivery, alert_id)
    assert a.status == "failed"
    assert a.attempt_count == MAX_ATTEMPTS
    assert a.next_attempt_at is None

    # Dead-lettered alert is never claimed again
    assert process_due_alerts(db, now=t2 + timedelta(days=7)) == 0


def test_sms_and_whatsapp_enforce_strict_privacy(db, make_tag):
    tag, _ = make_tag(
        contacts=[
            EmergencyContact(
                name="Mom",
                phone="+919999900000",
                priority=1,
            )
        ]
    )
    tag.profile.blood_group = "AB-"
    tag.profile.medical_data_enc = encrypt_json(
        {
            "critical_flags": ["epilepsy"],
            "allergies": ["Penicillin"],
            "medicines": ["Metformin"],
        }
    )
    db.commit()

    ev = record_scan(
        db,
        tag,
        user_agent=BROWSER_UA,
        ip="203.0.113.55",
        lat=28.61394,
        lng=77.20902,
    )
    raw_token = ev.alerts[0].payload["raw_alert_token"]

    # Add a WhatsApp delivery row for the same scan event
    db.add(
        AlertDelivery(
            scan_event_id=ev.id,
            contact_id=tag.profile.contacts[0].id,
            channel="whatsapp",
            status="queued",
            payload=dict(ev.alerts[0].payload),
            next_attempt_at=utcnow(),
        )
    )
    db.commit()

    assert process_due_alerts(db) == 2
    captured = get_captured_messages()
    assert {m.channel for m in captured} == {"sms", "whatsapp"}

    for msg in captured:
        assert "Rohan" in msg.body
        assert f"/a/{raw_token}" in msg.body
        assert "https://maps.google.com/?q=28.6139,77.2090" in msg.body
        for forbidden in ("AB-", "Penicillin", "Metformin", "203.0.113.55", ev.ip_hash):
            assert forbidden not in msg.body

    # Blank display name falls back to 'Emergency Tag Holder' without leaking location if None
    _, fallback_body = format_scan_alert_message(
        display_first_name="   ",
        raw_alert_token="abc123token",
    )
    assert "Emergency Tag Holder" in fallback_body
    assert "/a/abc123token" in fallback_body
    assert "maps.google.com" not in fallback_body


def test_notification_providers_respect_env_and_http_adapters(monkeypatch):
    settings = get_settings()

    # In ENV=development, console providers are always used even if provider='http'
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "SMS_PROVIDER", "http")
    monkeypatch.setattr(settings, "WHATSAPP_PROVIDER", "http")
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "http")
    assert get_sms_provider().send_sms("+919999900000", "hello").ok is True
    assert get_whatsapp_provider().send_whatsapp("+919999900000", "hello").ok is True
    assert get_email_provider().send_email("a@b.com", "subj", "hello").ok is True

    # In ENV=production with 'http', real HTTP requests are dispatched
    sent_requests = []

    class FakeResp:
        status_code = 202

        def json(self):
            return {"message_id": "gw-123"}

    class FakeHttpxClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None, headers=None):
            sent_requests.append((url, json, headers))
            return FakeResp()

    monkeypatch.setattr("app.services.notifications.httpx.Client", FakeHttpxClient)
    monkeypatch.setattr(settings, "ENV", "production")
    monkeypatch.setattr(settings, "SMS_WEBHOOK_URL", "https://sms.example/send")
    monkeypatch.setattr(settings, "SMS_API_KEY", "sms-key")
    monkeypatch.setattr(settings, "WHATSAPP_WEBHOOK_URL", "https://wa.example/send")
    monkeypatch.setattr(settings, "EMAIL_WEBHOOK_URL", "https://email.example/send")

    res_sms = get_sms_provider().send_sms("+919999900000", "alert")
    res_wa = get_whatsapp_provider().send_whatsapp("+919999900000", "alert")
    res_email = get_email_provider().send_email("a@b.com", "subj", "alert")

    assert res_sms.ok and res_sms.provider_message_id == "gw-123"
    assert res_wa.ok and res_email.ok
    assert len(sent_requests) == 3
    assert sent_requests[0][0] == "https://sms.example/send"
    assert sent_requests[0][2]["Authorization"] == "Bearer sms-key"


def test_worker_cli_once_flag(db, make_tag, monkeypatch):
    tag, _ = make_tag()
    record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4")

    class SessionCtx:
        def __enter__(self):
            return db

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(alert_worker, "SessionLocal", lambda: SessionCtx())
    alert_worker.main(["--once"])

    db.expire_all()
    alerts = list(db.scalars(select(AlertDelivery)).all())
    assert len(alerts) == 2
    assert all(a.status == "sent" for a in alerts)
    assert hash_token(alerts[0].payload["raw_alert_token"]) is not None


def test_family_alert_valid_view_timestamps_map_visibility_and_contacts(client, db, make_tag):
    tag, _ = make_tag(
        public_fields=["blood_group", "allergies"],
        contacts=[
            EmergencyContact(name="Mom", relation="Mother", phone="+919999900001", priority=1),
            EmergencyContact(
                name="Hidden OptOut",
                relation="Friend",
                phone="+919999900002",
                priority=2,
                opted_out=True,
            ),
        ],
    )
    ev = record_scan(
        db,
        tag,
        user_agent=BROWSER_UA,
        ip="1.2.3.4",
        lat=28.61394,
        lng=77.20902,
    )
    raw_token = ev.alerts[0].payload["raw_alert_token"]

    resp = client.get(f"/a/{raw_token}")
    assert resp.status_code == 200
    html = resp.text
    assert "IST" in html and "UTC" in html
    assert "https://maps.google.com/?q=28.6139,77.2090" in html
    assert "B+" in html and "Penicillin" in html
    for hidden in ("Metformin", "Type 1 diabetes", "City Hospital", "20-29", "Hidden OptOut"):
        assert hidden not in html
    assert "Mom" in html and "+919999900001" in html
    assert "I'm Handling This" in html


def test_family_alert_acknowledgement_flow_and_cross_origin_exempt(client, db, make_tag):
    tag, _ = make_tag()
    ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4")
    raw_token = ev.alerts[0].payload["raw_alert_token"]

    ack_resp = client.post(
        f"/a/{raw_token}/ack",
        headers={"Origin": "https://inapp-sms-webview.example"},
        follow_redirects=False,
    )
    assert ack_resp.status_code == 303
    assert ack_resp.headers["location"] == f"/a/{raw_token}"

    db.expire_all()
    refreshed = db.get(ScanEvent, ev.id)
    first_ack_at = refreshed.acknowledged_at
    assert first_ack_at is not None

    page_after = client.get(f"/a/{raw_token}")
    assert page_after.status_code == 200
    assert "Acknowledged" in page_after.text
    assert "I'm Handling This" not in page_after.text

    # Repeating POST keeps initial acknowledgement timestamp
    assert (
        client.post(f"/a/{raw_token}/ack", follow_redirects=False).status_code == 303
    )
    db.expire_all()
    assert db.get(ScanEvent, ev.id).acknowledged_at == first_ack_at


def test_family_alert_xss_escaping(client, db, make_tag):
    tag, _ = make_tag(public_fields=["allergies"])
    tag.label = "<script>alert('tag')</script>"
    tag.profile.display_first_name = "<script>alert('name')</script>"
    tag.profile.medical_data_enc = encrypt_json(
        {"allergies": ["<script>alert('allergy')</script>"]}
    )
    db.commit()

    ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4")
    raw_token = ev.alerts[0].payload["raw_alert_token"]

    html = client.get(f"/a/{raw_token}").text
    assert "<script>alert(" not in html
    assert "&lt;script&gt;alert(" in html


def test_family_alert_strict_csp_and_security_headers(client, db, make_tag):
    tag, _ = make_tag()
    ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4")
    raw_token = ev.alerts[0].payload["raw_alert_token"]

    resp = client.get(f"/a/{raw_token}")
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "no-store"
    assert resp.headers["x-robots-tag"] == "noindex"
    assert resp.headers["referrer-policy"] == "no-referrer"
    assert resp.headers["x-frame-options"] == "DENY"
    csp = resp.headers["content-security-policy"]
    assert "default-src 'none'" in csp
    assert "style-src 'nonce-" in csp
    assert "img-src 'self' data:" in csp
    assert "form-action 'self'" in csp
    assert "frame-ancestors 'none'" in csp


def test_family_alert_unknown_and_expired_tokens_return_generic_404(client, db, make_tag):
    unknown_get = client.get("/a/unknown-alert-token-123456")
    unknown_post = client.post("/a/unknown-alert-token-123456/ack", follow_redirects=False)
    assert unknown_get.status_code == 404
    assert unknown_post.status_code == 404
    assert "112" in unknown_get.text

    tag, _ = make_tag()
    now = utcnow()
    ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4", now=now - timedelta(hours=25))
    raw_token = ev.alerts[0].payload["raw_alert_token"]
    assert ev.alert_token_expires_at.replace(tzinfo=now.tzinfo) < now

    expired_get = client.get(f"/a/{raw_token}")
    expired_post = client.post(f"/a/{raw_token}/ack", follow_redirects=False)
    assert expired_get.status_code == 404
    assert expired_post.status_code == 404
    assert "Rohan" not in expired_get.text
    assert "expired" not in expired_get.text.lower()


def test_smtp_email_provider_sends_and_handles_errors(monkeypatch):
    import smtplib

    settings = get_settings()
    sent_msgs = []
    calls = []

    class FakeSmtp:
        def __init__(self, host, port, timeout=15):
            calls.append(("init", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            calls.append(("ehlo",))

        def starttls(self):
            calls.append(("starttls",))

        def login(self, user, pwd):
            calls.append(("login", user, pwd))

        def send_message(self, msg):
            sent_msgs.append(msg)

    monkeypatch.setattr("app.services.notifications.smtplib.SMTP", FakeSmtp)
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "smtp")
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USERNAME", "sender@gmail.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "app-pass-16-chars")
    monkeypatch.setattr(settings, "EMAIL_FROM", "alerts@resqtag.example")

    provider = get_email_provider()
    res = provider.send_email("user@gmail.com", "OTP Code", "Your code is 123456")
    assert res.ok is True
    assert res.provider_message_id.startswith("smtp-")
    assert ("starttls",) in calls
    assert ("login", "sender@gmail.com", "app-pass-16-chars") in calls
    assert sent_msgs[0]["From"] == "sender@gmail.com"
    assert sent_msgs[0]["To"] == "user@gmail.com"

    class BrokenSmtp(FakeSmtp):
        def send_message(self, msg):
            raise smtplib.SMTPAuthenticationError(535, b"Bad credentials")

    monkeypatch.setattr("app.services.notifications.smtplib.SMTP", BrokenSmtp)
    fail_res = provider.send_email("user@gmail.com", "OTP", "body")
    assert fail_res.ok is False
    assert "smtp error:" in (fail_res.error or "")


def test_alert_unique_constraint_prevents_duplicate_channel_per_scan_and_contact(db, make_tag):
    from sqlalchemy.exc import IntegrityError

    tag, _ = make_tag()
    ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4")
    contact = tag.profile.contacts[0]

    db.add(
        AlertDelivery(
            scan_event_id=ev.id,
            contact_id=contact.id,
            channel="sms",
            status="queued",
            payload={"raw_alert_token": "dup-tok"},
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_deliver_claimed_alert_skips_already_sent_idempotently(db, make_tag, monkeypatch):
    tag, _ = make_tag(
        contacts=[EmergencyContact(name="Mom", phone="+919999900000", priority=1)]
    )
    ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4")
    alert = ev.alerts[0]

    assert process_due_alerts(db) == 1
    assert len(get_captured_messages()) == 1

    # Re-invoking delivery for an already-sent alert must not send a second SMS
    calls = 0

    def spy_send(*args, **kwargs):
        nonlocal calls
        calls += 1
        return DeliveryResult(ok=True, provider_message_id="dup")

    monkeypatch.setattr(alert_worker, "send_scan_alert", spy_send)
    alert_worker._deliver_claimed_alert(db, alert.id)
    assert calls == 0
    assert len(get_captured_messages()) == 1


def test_sms_kill_switch_blocks_sms_while_allowing_email(db, make_tag, monkeypatch, caplog):
    settings = get_settings()
    monkeypatch.setattr(settings, "SMS_KILL_SWITCH", True)

    tag, _ = make_tag()  # Mom has both phone and email
    ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4")
    assert len(ev.alerts) == 2

    assert process_due_alerts(db) == 2
    captured = get_captured_messages()
    assert [m.channel for m in captured] == ["email"]

    db.expire_all()
    by_channel = {a.channel: a for a in db.scalars(select(AlertDelivery)).all()}
    assert by_channel["email"].status == "sent"
    assert by_channel["sms"].status == "failed"
    assert "kill switch" in (by_channel["sms"].last_error or "").lower()
    assert "kill switch" in caplog.text.lower()

    # Direct SMS provider call is also blocked
    direct_res = get_sms_provider().send_sms("+919999900000", "direct sms")
    assert direct_res.ok is False


def test_daily_sms_spending_cap_with_warning_and_cap_alarms(db, make_tag, monkeypatch, caplog):
    from app.models import AuditLog

    settings = get_settings()
    monkeypatch.setattr(settings, "SMS_COST_PER_MESSAGE", 1.0)
    monkeypatch.setattr(settings, "DAILY_SMS_SPEND_CAP", 5.0)
    monkeypatch.setattr(settings, "SMS_SPEND_ALARM_THRESHOLD", 0.8)
    monkeypatch.setattr(settings, "OPS_ALERT_EMAIL", "ops@example.com")

    tag, _ = make_tag(
        contacts=[EmergencyContact(name="Mom", phone="+919999900000", priority=1)]
    )
    tag.cooldown_seconds = 0
    tag.daily_alert_cap = 20
    db.commit()

    base_now = utcnow().replace(hour=10, minute=0, second=0, microsecond=0)
    for i in range(6):
        record_scan(
            db,
            tag,
            user_agent=BROWSER_UA,
            ip="1.2.3.4",
            now=base_now + timedelta(seconds=i),
        )

    assert process_due_alerts(db, now=base_now + timedelta(seconds=10)) == 6

    captured = get_captured_messages()
    sms_msgs = [m for m in captured if m.channel == "sms"]
    ops_emails = [m for m in captured if m.channel == "email" and m.recipient == "ops@example.com"]
    assert len(sms_msgs) == 5
    assert any(
        "80%" in (m.subject or "") or "warning" in (m.subject or "").lower()
        for m in ops_emails
    )
    assert any("cap" in (m.subject or "").lower() for m in ops_emails)

    audit_actions = list(db.scalars(select(AuditLog.action)).all())
    assert "ops.sms_spend_warning" in audit_actions
    assert "ops.sms_spend_cap_reached" in audit_actions
    assert "sms spend" in caplog.text.lower()

    db.expire_all()
    alerts = list(db.scalars(select(AlertDelivery).order_by(AlertDelivery.created_at.asc())).all())
    assert sum(1 for a in alerts if a.status == "sent") == 5
    blocked = [a for a in alerts if a.status == "failed"]
    assert len(blocked) == 1
    assert "spending cap" in (blocked[0].last_error or "").lower()


def test_two_workers_never_send_same_alert_twice_on_postgres(test_engine, db, make_tag):
    import threading

    if test_engine.dialect.name != "postgresql":
        pytest.skip("Live concurrent two-worker SKIP LOCKED test requires PostgreSQL")

    tag, _ = make_tag(
        contacts=[EmergencyContact(name="Mom", phone="+919999900000", priority=1)]
    )
    now = utcnow()
    for i in range(6):
        ev = ScanEvent(tag_id=tag.id, alerts_queued=True)
        db.add(ev)
        db.flush()
        db.add(
            AlertDelivery(
                scan_event_id=ev.id,
                contact_id=tag.profile.contacts[0].id,
                channel="sms",
                status="queued",
                payload={"raw_alert_token": f"conc-pg-{i}"},
                next_attempt_at=now,
            )
        )
    db.commit()

    SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    barrier = threading.Barrier(2)
    counts: list[int] = []
    lock = threading.Lock()

    def run_worker() -> None:
        with SessionFactory() as session:
            barrier.wait()
            claimed = process_due_alerts(session, batch_size=3, now=now)
            with lock:
                counts.append(claimed)

    t1 = threading.Thread(target=run_worker)
    t2 = threading.Thread(target=run_worker)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert sum(counts) == 6
    assert counts[0] == 3 and counts[1] == 3
    assert len(get_captured_messages()) == 6


def test_retry_backoff_applies_jitter_and_notifies_owner_on_permanent_failure(
    db, make_tag, monkeypatch
):
    from app.models import AuditLog
    from app.workers.alert_worker import compute_backoff_seconds

    settings = get_settings()
    assert settings.ALERT_RETRY_JITTER_RATIO > 0

    delays = {compute_backoff_seconds(0) for _ in range(12)}
    assert all(24 <= d <= 36 for d in delays)
    assert len(delays) > 1

    tag, _ = make_tag(
        contacts=[EmergencyContact(name="Mom", phone="+919999900000", priority=1)]
    )
    t0 = utcnow()
    ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4", now=t0)
    monkeypatch.setattr(
        alert_worker,
        "send_scan_alert",
        lambda *args, **kwargs: DeliveryResult(ok=False, error="SMS gateway down"),
    )

    for step in range(MAX_ATTEMPTS):
        assert process_due_alerts(db, now=t0 + timedelta(minutes=10 * step)) == 1

    db.expire_all()
    alert = db.get(AlertDelivery, ev.alerts[0].id)
    assert alert.status == "failed"
    assert alert.next_attempt_at is None
    assert "alert.delivery_failed" in list(db.scalars(select(AuditLog.action)).all())

    owner_emails = [
        m
        for m in get_captured_messages()
        if m.channel == "email" and m.recipient == tag.profile.user.email
    ]
    assert len(owner_emails) == 1
    assert "failed" in (owner_emails[0].subject or "").lower()


def test_sms_fails_twice_triggers_immediate_email_fallback_and_logs(
    db, make_tag, monkeypatch, caplog
):
    import logging

    tag, _ = make_tag(
        contacts=[
            EmergencyContact(
                name="Mom",
                phone="+919999900000",
                email="mom-fallback@example.com",
                alert_channels=["sms"],
                priority=1,
            )
        ]
    )
    t0 = utcnow()
    ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4", now=t0)
    assert [a.channel for a in ev.alerts] == ["sms"]

    monkeypatch.setattr(get_settings(), "ALERT_RETRY_JITTER_RATIO", 0.0)
    original_send = alert_worker.send_scan_alert

    def sms_fails_email_works(channel, **kwargs):
        if channel == "sms":
            return DeliveryResult(ok=False, error="SMS carrier timeout")
        return original_send(channel, **kwargs)

    monkeypatch.setattr(alert_worker, "send_scan_alert", sms_fails_email_works)

    with caplog.at_level(logging.WARNING):
        # 1st SMS failure: no email fallback yet
        assert process_due_alerts(db, now=t0) == 1
        assert get_captured_messages() == []

        # 2nd SMS failure: immediate email fallback fires + failure logged
        assert process_due_alerts(db, now=t0 + timedelta(seconds=30)) == 1

    captured = get_captured_messages()
    assert len(captured) == 1
    assert captured[0].channel == "email"
    assert captured[0].recipient == "mom-fallback@example.com"
    assert "fallback" in caplog.text.lower()

    db.expire_all()
    fallback_row = db.scalar(
        select(AlertDelivery).where(
            AlertDelivery.scan_event_id == ev.id,
            AlertDelivery.channel == "email",
        )
    )
    assert fallback_row is not None
    assert fallback_row.status == "sent"


def test_worker_heartbeat_and_backlog_health_endpoint(client, db, make_tag, monkeypatch):
    from app.workers.alert_worker import check_worker_health_and_backlog, record_worker_heartbeat

    now = utcnow()
    # Missing heartbeat -> 503 degraded
    degraded = client.get("/health/worker")
    assert degraded.status_code == 503
    assert degraded.json()["error_code"] == "SERVICE_UNAVAILABLE"

    # Fresh heartbeat with no backlog -> 200 ok
    record_worker_heartbeat(db, processed_count=2, now=now)
    ok = client.get("/health/worker")
    assert ok.status_code == 200
    assert ok.json()["worker_alive"] is True
    assert ok.json()["pending_count"] == 0

    # Stale heartbeat or old pending alert -> 503 degraded + backlog alarm
    tag, _ = make_tag(
        contacts=[EmergencyContact(name="Mom", phone="+919999900000", priority=1)]
    )
    record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4", now=now - timedelta(seconds=90))
    status_report = check_worker_health_and_backlog(
        db, now=now + timedelta(seconds=10)
    )
    assert status_report["healthy"] is False
    assert status_report["pending_count"] == 1
    assert status_report["oldest_pending_age_seconds"] >= 100
    assert client.get("/health/worker").status_code == 503


def test_whatsapp_and_global_alerts_kill_switches(db, make_tag, monkeypatch):
    settings = get_settings()
    tag, _ = make_tag(
        contacts=[
            EmergencyContact(
                name="Mom",
                phone="+919999900000",
                email="mom@example.com",
                alert_channels=["whatsapp", "email"],
                priority=1,
            )
        ]
    )

    # WhatsApp kill switch blocks WhatsApp while allowing Email
    monkeypatch.setattr(settings, "WHATSAPP_KILL_SWITCH", True)
    record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4")
    assert process_due_alerts(db) == 2
    assert [m.channel for m in get_captured_messages()] == ["email"]
    assert get_whatsapp_provider().send_whatsapp("+919999900000", "hi").ok is False

    # Global alerts kill switch blocks all scan alert channels
    monkeypatch.setattr(settings, "WHATSAPP_KILL_SWITCH", False)
    monkeypatch.setattr(settings, "ALERTS_KILL_SWITCH", True)
    tag.cooldown_seconds = 0
    db.commit()
    t2 = utcnow() + timedelta(seconds=1)
    record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4", now=t2)
    before = len(get_captured_messages())
    assert process_due_alerts(db, now=t2) == 2
    assert len(get_captured_messages()) == before


def test_monthly_sms_cap_with_80_percent_warning_and_cap_alarm(db, make_tag, monkeypatch):
    from app.models import AuditLog

    settings = get_settings()
    monkeypatch.setattr(settings, "MONTHLY_SMS_CAP", 5)
    monkeypatch.setattr(settings, "DAILY_SMS_SPEND_CAP", 1000.0)
    monkeypatch.setattr(settings, "SMS_SPEND_ALARM_THRESHOLD", 0.8)
    monkeypatch.setattr(settings, "OPS_ALERT_EMAIL", "ops@example.com")

    tag, _ = make_tag(
        contacts=[EmergencyContact(name="Mom", phone="+919999900000", priority=1)]
    )
    tag.cooldown_seconds = 0
    tag.daily_alert_cap = 20
    db.commit()

    base_now = utcnow().replace(day=15, hour=10, minute=0, second=0, microsecond=0)
    for i in range(6):
        record_scan(
            db,
            tag,
            user_agent=BROWSER_UA,
            ip="1.2.3.4",
            now=base_now + timedelta(seconds=i),
        )

    assert process_due_alerts(db, now=base_now + timedelta(seconds=10)) == 6
    sms_msgs = [m for m in get_captured_messages() if m.channel == "sms"]
    assert len(sms_msgs) == 5

    audit_actions = list(db.scalars(select(AuditLog.action)).all())
    assert "ops.monthly_sms_warning" in audit_actions
    assert "ops.monthly_sms_cap_reached" in audit_actions

    ops_emails = [
        m
        for m in get_captured_messages()
        if m.channel == "email" and m.recipient == "ops@example.com"
    ]
    assert any("monthly" in (m.subject or "").lower() for m in ops_emails)
