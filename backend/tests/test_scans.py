from datetime import timedelta

from sqlalchemy import func, select

from app.models import Alert, AlertDelivery, EmergencyContact, ScanEvent, utcnow
from app.security import hash_token
from app.services.scans import classify_ua, record_scan
from tests.conftest import BROWSER_UA


def test_scan_queues_alerts_for_each_contact_and_channel(db, make_tag):
    tag, _ = make_tag(contacts=[
        EmergencyContact(name="Mom", phone="+911111111111", email="m@example.com", priority=1),
        EmergencyContact(name="Dad", phone="+912222222222", priority=2),
    ])
    ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4")
    assert ev.alerts_queued and ev.suppressed_reason is None
    channels = sorted((a.contact.name, a.channel) for a in ev.alerts)
    assert channels == [("Dad", "sms"), ("Mom", "email"), ("Mom", "sms")]
    assert all(a.status == "pending" for a in ev.alerts)


def test_cooldown_suppresses_second_scan(db, make_tag):
    tag, _ = make_tag()
    now = utcnow()
    first = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.1.1.1", now=now)
    second = record_scan(
        db, tag, user_agent=BROWSER_UA, ip="2.2.2.2", now=now + timedelta(seconds=60)
    )
    assert first.alerts_queued and not second.alerts_queued
    assert second.suppressed_reason == "cooldown"
    later = record_scan(
        db, tag, user_agent=BROWSER_UA, ip="3.3.3.3", now=now + timedelta(seconds=700)
    )
    assert later.alerts_queued


def test_daily_cap(db, make_tag):
    tag, _ = make_tag()
    now = utcnow()
    results = [
        record_scan(
            db, tag, user_agent=BROWSER_UA, ip="1.1.1.1", now=now + timedelta(minutes=11 * i)
        )
        for i in range(12)
    ]
    assert sum(r.alerts_queued for r in results) == 10  # DAILY_ALERT_CAP default
    assert results[-1].suppressed_reason == "daily_cap"


def test_bots_and_previews_never_alert(db, make_tag):
    tag, _ = make_tag()
    for ua in ("WhatsApp/2.23 A", "facebookexternalhit/1.1", "Googlebot/2.1", "curl/8.0", ""):
        assert classify_ua(ua) == "bot"
        ev = record_scan(db, tag, user_agent=ua, ip="9.9.9.9")
        assert not ev.alerts_queued and ev.suppressed_reason == "bot"
    assert db.scalar(select(func.count()).select_from(Alert)) == 0


def test_real_phone_user_agents_are_not_bots():
    for ua in (
        BROWSER_UA,
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
        "AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1",
        "Mozilla/5.0 (Linux; Android 10; Cubot X30) "
        "AppleWebKit/537.36 Chrome/110 Mobile Safari/537.36",
    ):
        assert classify_ua(ua) == "browser"


def test_no_contacts_means_no_alert_but_scan_is_logged(db, make_tag):
    tag, _ = make_tag(contacts=[])
    ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.1.1.1")
    assert not ev.alerts_queued and ev.suppressed_reason == "no_contacts"


def test_raw_ip_is_never_stored(db, make_tag):
    tag, _ = make_tag()
    ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="203.0.113.7")
    assert "203.0.113.7" not in (ev.ip_hash or "")


def test_beacon_endpoint_records_scan_and_returns_204(client, db, make_tag):
    tag, token = make_tag()
    assert client.post(f"/t/{token}/scan").status_code == 204
    assert db.scalar(select(func.count()).select_from(ScanEvent)) == 1
    assert db.scalar(select(func.count()).select_from(Alert)) == 2  # sms + email for one contact


def test_beacon_succeeds_from_alternate_origin_and_queues_alerts(client, db, make_tag):
    _, token = make_tag()
    resp = client.post(
        f"/t/{token}/scan",
        headers={"Origin": "https://short-domain.example", "User-Agent": BROWSER_UA},
    )
    assert resp.status_code == 204
    assert db.scalar(select(func.count()).select_from(ScanEvent)) == 1
    assert db.scalar(select(func.count()).select_from(Alert)) == 2


def test_beacon_succeeds_from_null_origin_and_with_non_owner_cookie(client, db, make_tag):
    from tests.conftest import authenticate_client

    _, token = make_tag()

    # Origin: null (e.g. sandboxed iframe / QR webview) still queues alerts
    null_resp = client.post(
        f"/t/{token}/scan",
        headers={"Origin": "null", "User-Agent": BROWSER_UA},
    )
    assert null_resp.status_code == 204
    assert db.scalar(select(func.count()).select_from(ScanEvent)) == 1
    assert db.scalar(select(func.count()).select_from(Alert)) == 2

    # Even with a non-owner session cookie and no Origin/Referer, scan endpoint stays exempt
    authenticate_client(client, "bystander-logged-in@example.com")
    tag2, token2 = make_tag()
    assert tag2 is not None
    from fastapi.testclient import TestClient

    bare_with_cookie = TestClient(client.app, cookies=client.cookies)
    cookie_resp = bare_with_cookie.post(
        f"/t/{token2}/scan",
        headers={"User-Agent": BROWSER_UA},
    )
    assert cookie_resp.status_code == 204
    assert db.scalar(select(func.count()).select_from(ScanEvent)) == 2
    assert db.scalar(select(func.count()).select_from(Alert)) == 4

    # Non-scan API endpoints with the same session cookie still enforce Origin/Referer
    assert (
        bare_with_cookie.post(
            "/api/profiles",
            json={"display_first_name": "X", "age_band": "18-30"},
        ).status_code
        == 403
    )


def test_viewing_the_page_alone_does_not_alert(client, db, make_tag):
    """Only the beacon (real browser executing JS) or the no-JS pixel triggers alerts."""
    _, token = make_tag()
    client.get(f"/t/{token}")
    assert db.scalar(select(func.count()).select_from(ScanEvent)) == 0


def test_pixel_fallback_records_scan(client, db, make_tag):
    _, token = make_tag()
    r = client.get(f"/t/{token}/p.gif")
    assert r.status_code == 200 and r.headers["content-type"] == "image/gif"
    assert db.scalar(select(func.count()).select_from(ScanEvent)) == 1


def test_beacon_on_unknown_token_is_silent(client):
    assert client.post("/t/nope/scan").status_code == 204


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_record_scan_acquires_for_update_tag_lock(db, make_tag, monkeypatch):
    from sqlalchemy.dialects import postgresql

    tag, _ = make_tag()
    executed_statements = []
    original_execute = db.execute

    def spy_execute(statement, *args, **kwargs):
        executed_statements.append(statement)
        return original_execute(statement, *args, **kwargs)

    monkeypatch.setattr(db, "execute", spy_execute)
    record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4")

    compiled = [
        str(stmt.compile(dialect=postgresql.dialect()))
        for stmt in executed_statements
        if hasattr(stmt, "compile")
    ]
    assert any("FOR UPDATE" in sql for sql in compiled)


def test_queued_scan_stores_alert_token_hash_24h_expiry_and_payload(db, make_tag):
    assert AlertDelivery is Alert
    tag, _ = make_tag()
    now = utcnow()
    ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4", now=now)

    assert ev.alerts_queued is True
    assert ev.alert_token_hash is not None
    assert len(ev.alert_token_hash) == 64
    assert ev.acknowledged_at is None
    assert ev.alert_token_expires_at is not None
    expires_at = ev.alert_token_expires_at.replace(tzinfo=now.tzinfo)
    assert expires_at - now == timedelta(hours=24)

    assert len(ev.alerts) == 2
    tokens = set()
    for alert in ev.alerts:
        assert alert.attempt_count == 0
        assert alert.last_error is None
        assert alert.sent_at is None
        assert alert.provider_message_id is None
        assert alert.payload is not None
        raw_token = alert.payload["raw_alert_token"]
        assert raw_token != ev.alert_token_hash
        assert hash_token(raw_token) == ev.alert_token_hash
        tokens.add(raw_token)
    assert len(tokens) == 1


def test_suppressed_scan_does_not_generate_alert_token(db, make_tag):
    tag, _ = make_tag()
    bot_ev = record_scan(db, tag, user_agent="Googlebot/2.1", ip="1.2.3.4")
    assert bot_ev.alerts_queued is False
    assert bot_ev.alert_token_hash is None
    assert bot_ev.alert_token_expires_at is None

    test_ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4", is_test=True)
    assert test_ev.alerts_queued is False
    assert test_ev.alert_token_hash is None
    assert test_ev.alert_token_expires_at is None


def test_owner_scan_history_and_test_alert_endpoint(client):
    from app.services.notifications import get_captured_messages
    from tests.conftest import authenticate_client

    authenticate_client(client, "scanhist@example.com")
    profile = client.post(
        "/api/profiles",
        json={"display_first_name": "Kiran", "age_band": "18-30", "blood_group": "A+"},
    ).json()
    tag = client.post(
        "/api/tags",
        json={"profile_id": profile["id"], "label": "Work Bag", "tag_type": "bag"},
    ).json()

    # Without contacts, test alert returns 400
    assert (
        client.post("/api/alerts/test", json={"profile_id": profile["id"]}).status_code == 400
    )

    client.post(
        f"/api/profiles/{profile['id']}/contacts",
        json={"name": "Mom", "relation": "Mother", "phone": "9876543210", "email": "m@ex.com"},
    )
    before = len(get_captured_messages())
    test_resp = client.post("/api/alerts/test", json={"profile_id": profile["id"]})
    assert test_resp.status_code == 200
    body = test_resp.json()
    assert body["queued_count"] == 2
    assert body["sent_count"] == 2
    assert body["failed_count"] == 0
    assert "/a/" in body["alert_url"]
    assert len(get_captured_messages()) == before + 2

    scans_resp = client.get("/api/scans")
    assert scans_resp.status_code == 200
    scans = scans_resp.json()
    assert len(scans) == 1
    assert scans[0]["tag_id"] == tag["id"]
    assert scans[0]["is_test"] is True
    assert len(scans[0]["alerts"]) == 2
    assert all(a["status"] == "sent" for a in scans[0]["alerts"])

    # Other user cannot see scanhist's scans
    authenticate_client(client, "stranger@example.com")
    assert client.get("/api/scans").json() == []


def test_scan_respects_selected_whatsapp_sms_email_channels(db, make_tag):
    tag, _ = make_tag(
        contacts=[
            EmergencyContact(
                name="Priya",
                phone="+919876543210",
                email="priya@example.com",
                priority=1,
                alert_channels=["whatsapp", "email"],
            ),
        ]
    )
    ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4")
    assert ev.alerts_queued is True
    assert sorted(a.channel for a in ev.alerts) == ["email", "whatsapp"]


def test_per_tag_cooldown_and_daily_cap_override_defaults(db, make_tag):
    tag, _ = make_tag()
    tag.cooldown_seconds = 60
    tag.daily_alert_cap = 2
    db.commit()

    now = utcnow()
    first = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.1.1.1", now=now)
    in_cd = record_scan(
        db, tag, user_agent=BROWSER_UA, ip="1.1.1.1", now=now + timedelta(seconds=30)
    )
    second = record_scan(
        db, tag, user_agent=BROWSER_UA, ip="1.1.1.1", now=now + timedelta(seconds=70)
    )
    over_cap = record_scan(
        db, tag, user_agent=BROWSER_UA, ip="1.1.1.1", now=now + timedelta(seconds=140)
    )

    assert first.alerts_queued is True
    assert in_cd.alerts_queued is False and in_cd.suppressed_reason == "cooldown"
    assert second.alerts_queued is True
    assert over_cap.alerts_queued is False and over_cap.suppressed_reason == "daily_cap"


def test_per_account_daily_alert_cap_across_multiple_tags(db, make_tag, monkeypatch):
    from app.config import get_settings
    from app.models import Tag
    from app.security import derive_token, hash_token

    monkeypatch.setattr(get_settings(), "DAILY_ACCOUNT_ALERT_CAP", 2)

    tag1, _ = make_tag()
    tag1.cooldown_seconds = 0
    tag1.daily_alert_cap = 10
    tag2 = Tag(
        profile=tag1.profile,
        label="Wallet",
        type="wallet",
        token_hash="pending-2",
        status="active",
        cooldown_seconds=0,
        daily_alert_cap=10,
    )
    db.add(tag2)
    db.flush()
    tag2.token_hash = hash_token(derive_token(tag2.id, tag2.token_version))
    db.commit()

    now = utcnow()
    r1 = record_scan(db, tag1, user_agent=BROWSER_UA, ip="1.1.1.1", now=now)
    r2 = record_scan(db, tag2, user_agent=BROWSER_UA, ip="1.1.1.1", now=now + timedelta(seconds=10))
    r3 = record_scan(db, tag2, user_agent=BROWSER_UA, ip="1.1.1.1", now=now + timedelta(seconds=20))

    assert r1.alerts_queued is True
    assert r2.alerts_queued is True
    assert r3.alerts_queued is False
    assert r3.suppressed_reason == "account_daily_cap"
