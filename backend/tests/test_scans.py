from datetime import timedelta

from sqlalchemy import func, select

from app.models import Alert, EmergencyContact, ScanEvent, utcnow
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
