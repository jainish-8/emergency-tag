import re
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from starlette.requests import Request

from app.config import get_settings
from app.deps import get_client_ip
from app.models import (
    Alert,
    AuditLog,
    AuthChallenge,
    EmergencyContact,
    Profile,
    Tag,
    User,
    UserSession,
    utc_now,
)
from app.security import hash_secret
from app.services.notifications import get_captured_messages
from app.services.retention import (
    cleanup_expired_auth_and_sessions,
    purge_deleted_accounts,
)
from tests.conftest import BROWSER_UA, authenticate_client


def test_health_endpoint(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_magic_link_get_does_not_consume_and_post_completes_login(client):
    resp = client.post("/api/auth/magic-link", json={"email": "Rider@Example.com"})
    assert resp.status_code == 200

    email_msg = get_captured_messages()[-1]
    assert email_msg.recipient == "rider@example.com"
    link_match = re.search(r"token=([A-Za-z0-9_\-]+)", email_msg.body)
    assert link_match is not None
    raw_token = link_match.group(1)

    # Exhaust OTP attempts
    for _ in range(5):
        bad = client.post(
            "/api/auth/verify", json={"email": "rider@example.com", "code": "000000"}
        )
        assert bad.status_code == 401
    locked = client.post(
        "/api/auth/verify", json={"email": "rider@example.com", "code": "000000"}
    )
    assert locked.status_code == 429

    # GET renders confirmation button and MUST NOT consume the token (protects against scanners)
    preview = client.get(f"/api/auth/magic-link/verify?token={raw_token}")
    assert preview.status_code == 200
    assert preview.headers["referrer-policy"] == "no-referrer"
    assert preview.headers["x-robots-tag"] == "noindex"
    assert preview.headers["cache-control"] == "no-store"
    assert "form-action 'self'" in preview.headers["content-security-policy"]
    assert 'method="post"' in preview.text
    assert client.get("/api/auth/me").status_code == 401

    # POST consumes the token and sets session cookie
    consume = client.post("/api/auth/magic-link/verify", data={"token": raw_token})
    assert consume.status_code == 200
    assert consume.json()["email"] == "rider@example.com"

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "rider@example.com"

    # Reusing consumed link fails
    reused = client.post("/api/auth/magic-link/verify", json={"token": raw_token})
    assert reused.status_code == 401

    # Logout revokes session
    logout_resp = client.post("/api/auth/logout")
    assert logout_resp.status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_csrf_origin_protection(client):
    authenticate_client(client, "csrf@example.com")

    # Cross-origin POST is rejected
    bad_origin = client.post(
        "/api/profiles",
        json={"display_first_name": "X", "age_band": "18-30"},
        headers={"Origin": "https://evil.example"},
    )
    assert bad_origin.status_code == 403

    # Cookie-authenticated POST without Origin or Referer is rejected
    bare_client = TestClient(client.app, cookies=client.cookies)
    no_origin = bare_client.post(
        "/api/profiles",
        json={"display_first_name": "X", "age_band": "18-30"},
    )
    assert no_origin.status_code == 403


def test_google_oauth_verifies_state_and_email_verified(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-client-id")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "test-client-secret")

    login_resp = client.get("/api/auth/google/login", follow_redirects=False)
    assert login_resp.status_code == 302
    state = parse_qs(urlparse(login_resp.headers["location"]).query)["state"][0]

    # Tampered state rejected
    bad_state = client.get(
        "/api/auth/google/callback?code=abc&state=tampered.sig", follow_redirects=False
    )
    assert bad_state.status_code == 400

    # Non-ASCII state returns 400 cleanly (never 500)
    non_ascii_state = client.get(
        "/api/auth/google/callback?code=abc&state=héllo.sig", follow_redirects=False
    )
    assert non_ascii_state.status_code == 400

    # Login CSRF: valid state WITHOUT matching browser cookie is rejected
    no_cookie_client = TestClient(client.app, headers={"Origin": "http://localhost:5173"})
    csrf_login = no_cookie_client.get(
        f"/api/auth/google/callback?code=abc&state={state}", follow_redirects=False
    )
    assert csrf_login.status_code == 400

    # Valid state WITH mismatched cookie is rejected
    mismatch_client = TestClient(
        client.app,
        headers={"Origin": "http://localhost:5173"},
        cookies={settings.OAUTH_STATE_COOKIE_NAME: "wrong-nonce"},
    )
    mismatch_login = mismatch_client.get(
        f"/api/auth/google/callback?code=abc&state={state}", follow_redirects=False
    )
    assert mismatch_login.status_code == 400

    class FakeResp:
        def __init__(self, status_code: int, body: dict):
            self.status_code = status_code
            self._body = body

        def json(self):
            return self._body

    def make_fake_httpx(email_verified: bool):
        class FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def post(self, *args, **kwargs):
                return FakeResp(200, {"access_token": "tok"})

            def get(self, *args, **kwargs):
                return FakeResp(
                    200,
                    {
                        "sub": "google-sub-123",
                        "email": "guser@example.com",
                        "email_verified": email_verified,
                        "name": "Google User",
                    },
                )

        return FakeClient

    monkeypatch.setattr("app.api.auth.httpx.Client", make_fake_httpx(False))
    unverified = client.get(
        f"/api/auth/google/callback?code=abc&state={state}", follow_redirects=False
    )
    assert unverified.status_code == 401

    monkeypatch.setattr("app.api.auth.httpx.Client", make_fake_httpx(True))
    ok = client.get(
        f"/api/auth/google/callback?code=abc&state={state}", follow_redirects=False
    )
    assert ok.status_code == 302
    assert settings.OAUTH_STATE_COOKIE_NAME not in client.cookies
    assert client.get("/api/auth/me").json()["email"] == "guser@example.com"


def test_magic_link_invalidates_old_challenges_and_rate_limits(client, db_session, monkeypatch):
    # First request
    r1 = client.post("/api/auth/magic-link", json={"email": "flood@example.com"})
    assert r1.status_code == 200
    first_body = get_captured_messages()[-1].body
    first_code = re.search(r"Use code (\d{6})", first_body).group(1)

    # Second request invalidates the first challenge
    r2 = client.post("/api/auth/magic-link", json={"email": "flood@example.com"})
    assert r2.status_code == 200
    assert (
        client.post(
            "/api/auth/verify", json={"email": "flood@example.com", "code": first_code}
        ).status_code
        == 401
    )

    # Requests 3, 4, 5 succeed; 6th for same email is silently suppressed
    for _ in range(3):
        assert (
            client.post("/api/auth/magic-link", json={"email": "flood@example.com"}).status_code
            == 200
        )
    before_6th = len(get_captured_messages())
    sixth = client.post("/api/auth/magic-link", json={"email": "flood@example.com"})
    assert sixth.status_code == 200
    assert len(get_captured_messages()) == before_6th
    assert (
        db_session.scalar(
            select(func.count())
            .select_from(AuthChallenge)
            .where(AuthChallenge.email == "flood@example.com")
        )
        == 5
    )

    # Per-IP limit (20/hour across different emails)
    settings = get_settings()
    monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", True)
    # 5 challenges already exist from same testclient IP, send 15 more across distinct emails
    for i in range(15):
        r = client.post(
            "/api/auth/magic-link",
            json={"email": f"ipuser{i}@example.com"},
            headers={"CF-Connecting-IP": "198.51.100.42"},
        )
        assert r.status_code == 200

    # Now use a fresh IP with 20 requests, 21st is silently dropped
    for i in range(20):
        r = client.post(
            "/api/auth/magic-link",
            json={"email": f"fresh{i}@example.com"},
            headers={"CF-Connecting-IP": "203.0.113.99"},
        )
        assert r.status_code == 200

    before_21st = len(get_captured_messages())
    r21 = client.post(
        "/api/auth/magic-link",
        json={"email": "fresh20@example.com"},
        headers={"CF-Connecting-IP": "203.0.113.99"},
    )
    assert r21.status_code == 200
    assert len(get_captured_messages()) == before_21st


def test_client_ip_respects_trust_proxy_headers(monkeypatch):
    settings = get_settings()
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [(b"cf-connecting-ip", b"198.51.100.77"), (b"x-forwarded-for", b"203.0.113.1")],
        "client": ("10.0.0.5", 12345),
    }
    req = Request(scope)

    monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", False)
    assert get_client_ip(req) == "10.0.0.5"

    monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", True)
    assert get_client_ip(req) == "198.51.100.77"


def test_scan_beacon_works_from_cross_origin_and_queues_alerts(client, db_session, make_tag):
    _, token = make_tag()
    resp = client.post(
        f"/t/{token}/scan",
        headers={"Origin": "https://m.other-domain.example", "User-Agent": BROWSER_UA},
    )
    assert resp.status_code == 204
    assert db_session.scalar(select(func.count()).select_from(Alert)) == 2


def test_sqlite_foreign_keys_enabled(db_session):
    if db_session.bind.dialect.name == "sqlite":
        assert db_session.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_magic_link_email_failure_in_background_does_not_500(client, monkeypatch, caplog):
    def failing_send(*args, **kwargs):
        raise RuntimeError("SMTP down")

    monkeypatch.setattr("app.api.auth.send_magic_link_email", failing_send)
    resp = client.post("/api/auth/magic-link", json={"email": "bgfail@example.com"})
    assert resp.status_code == 200
    assert "Unexpected error sending magic-link email" in caplog.text


def test_cleanup_expired_auth_and_sessions(db_session):
    now = utc_now()
    user = User(email="cleanup@example.com")
    db_session.add(user)
    db_session.flush()

    db_session.add_all(
        [
            AuthChallenge(
                email="old@example.com",
                token_hash=hash_secret("old-tok"),
                code_hash=hash_secret("111111"),
                expires_at=now - timedelta(hours=30),
            ),
            AuthChallenge(
                email="fresh@example.com",
                token_hash=hash_secret("fresh-tok"),
                code_hash=hash_secret("222222"),
                expires_at=now + timedelta(minutes=10),
            ),
            UserSession(
                user_id=user.id,
                token_hash=hash_secret("expired-sess"),
                expires_at=now - timedelta(hours=30),
            ),
            UserSession(
                user_id=user.id,
                token_hash=hash_secret("revoked-sess"),
                expires_at=now + timedelta(days=10),
                revoked_at=now - timedelta(hours=30),
            ),
            UserSession(
                user_id=user.id,
                token_hash=hash_secret("active-sess"),
                expires_at=now + timedelta(days=10),
            ),
        ]
    )
    db_session.commit()

    counts = cleanup_expired_auth_and_sessions(db_session, grace_hours=24, now=now)
    assert counts == {"auth_challenges": 1, "sessions": 2}
    assert db_session.scalar(select(func.count()).select_from(AuthChallenge)) == 1
    assert db_session.scalar(select(func.count()).select_from(UserSession)) == 1


def test_profile_encryption_defaults_and_owner_isolation(client, db_session):
    authenticate_client(client, "owner1@example.com")

    create_resp = client.post(
        "/api/profiles",
        json={
            "display_first_name": "Rohan",
            "age_band": "18-30",
            "blood_group": "O+",
            "language": "hi",
            "medical_data": {
                "critical_flags": ["diabetic"],
                "allergies": ["penicillin"],
                "medicines": ["Insulin Glargine"],
                "organ_donor": True,
                "preferred_hospital": "AIIMS Delhi",
            },
        },
    )
    assert create_resp.status_code == 201
    data = create_resp.json()
    assert data["display_first_name"] == "Rohan"
    assert "blood_group" in data["public_fields"]
    assert "medicines" not in data["public_fields"]
    assert "preferred_hospital" not in data["public_fields"]

    # Verify medical data is encrypted at rest in DB
    profile_row = db_session.scalar(select(Profile))
    assert profile_row is not None
    assert "Insulin Glargine" not in profile_row.medical_data_enc
    assert "penicillin" not in profile_row.medical_data_enc

    upd = client.put(
        f"/api/profiles/{data['id']}",
        json={"blood_group": "O-", "public_fields": {"blood_group": True, "medicines": True}},
    )
    assert upd.status_code == 200
    assert upd.json()["blood_group"] == "O-"
    assert "medicines" in upd.json()["public_fields"]

    authenticate_client(client, "other@example.com")
    assert client.get(f"/api/profiles/{data['id']}").status_code == 404
    assert client.put(f"/api/profiles/{data['id']}", json={"blood_group": "A+"}).status_code == 404
    assert client.delete(f"/api/profiles/{data['id']}").status_code == 404


def test_contacts_limit_get_preview_and_post_verify_opt_out(client):
    authenticate_client(client, "parent@example.com")
    profile = client.post(
        "/api/profiles",
        json={"display_first_name": "Aarav", "age_band": "0-12", "blood_group": "B+"},
    ).json()

    created_contacts = []
    for idx in range(1, 4):
        resp = client.post(
            f"/api/profiles/{profile['id']}/contacts",
            json={
                "name": f"Contact {idx}",
                "relation": "Parent",
                "phone": f"987654321{idx}",
                "email": f"c{idx}@example.com",
                "priority": idx,
            },
        )
        assert resp.status_code == 201
        created_contacts.append(resp.json())

    assert created_contacts[0]["phone"] == "+919876543211"
    assert created_contacts[0]["show_number_on_page"] is False

    fourth = client.post(
        f"/api/profiles/{profile['id']}/contacts",
        json={"name": "Extra", "relation": "Uncle", "phone": "9876543219", "priority": 3},
    )
    assert fourth.status_code == 400

    c1_email = next(
        m
        for m in get_captured_messages()
        if m.channel == "email" and m.recipient == "c1@example.com"
    )
    token = re.search(r"/api/contacts/verify/([A-Za-z0-9_\-]+)", c1_email.body).group(1)

    # GET does not verify
    get_verify = client.get(f"/api/contacts/verify/{token}")
    assert get_verify.status_code == 200
    assert 'method="post"' in get_verify.text
    assert client.get(f"/api/profiles/{profile['id']}/contacts").json()[0]["verified_at"] is None

    # POST verifies
    verify_resp = client.post(f"/api/contacts/verify/{token}")
    assert verify_resp.status_code == 200
    assert verify_resp.json()["status"] == "verified"
    assert (
        client.get(f"/api/profiles/{profile['id']}/contacts").json()[0]["verified_at"]
        is not None
    )

    # GET opt-out does not mutate
    get_opt_out = client.get(f"/api/contacts/opt-out/{token}")
    assert get_opt_out.status_code == 200
    assert client.get(f"/api/profiles/{profile['id']}/contacts").json()[0]["opted_out"] is False

    # POST opt-out mutates
    opt_out_resp = client.post(f"/api/contacts/opt-out/{token}")
    assert opt_out_resp.status_code == 200
    listed_after = client.get(f"/api/profiles/{profile['id']}/contacts").json()
    assert listed_after[0]["opted_out"] is True
    assert listed_after[0]["verified_at"] is None


def test_contact_alert_channels_create_validate_and_update(client):
    authenticate_client(client, "channels@example.com")
    profile = client.post(
        "/api/profiles",
        json={"display_first_name": "Neha", "age_band": "18-30", "blood_group": "O+"},
    ).json()

    # WhatsApp without phone is rejected
    bad = client.post(
        f"/api/profiles/{profile['id']}/contacts",
        json={
            "name": "Sister",
            "relation": "Sister",
            "email": "sis@example.com",
            "alert_channels": ["whatsapp", "email"],
        },
    )
    assert bad.status_code == 422

    # Valid SMS + WhatsApp + Email contact
    created = client.post(
        f"/api/profiles/{profile['id']}/contacts",
        json={
            "name": "Sister",
            "relation": "Sister",
            "phone": "9876543210",
            "email": "sis@example.com",
            "alert_channels": ["whatsapp", "email"],
        },
    )
    assert created.status_code == 201
    contact = created.json()
    assert contact["alert_channels"] == ["whatsapp", "email"]

    # Update channels via PUT /api/contacts/{id}
    updated = client.put(
        f"/api/contacts/{contact['id']}",
        json={"alert_channels": ["sms", "whatsapp"]},
    )
    assert updated.status_code == 200
    assert updated.json()["alert_channels"] == ["sms", "whatsapp"]


def test_tag_lifecycle_and_account_export_and_hard_purge(client, db_session):
    authenticate_client(client, "commuter@example.com")
    profile = client.post(
        "/api/profiles",
        json={"display_first_name": "Meera", "age_band": "31-45", "blood_group": "AB+"},
    ).json()

    tag_resp = client.post(
        "/api/tags",
        json={"profile_id": profile["id"], "label": "Blue Helmet", "tag_type": "helmet"},
    )
    assert tag_resp.status_code == 201
    tag = tag_resp.json()
    first_url = tag["public_url"]
    first_token = first_url.rsplit("/", 1)[-1]
    assert len(first_token) == 22

    assert client.post(f"/api/tags/{tag['id']}/pause").json()["status"] == "paused"
    assert client.post(f"/api/tags/{tag['id']}/resume").json()["status"] == "active"

    regen = client.post(f"/api/tags/{tag['id']}/regenerate").json()
    assert regen["token_version"] == 2
    assert regen["public_url"] != first_url
    assert db_session.scalar(select(Tag).where(Tag.token_hash == hash_secret(first_token))) is None

    revoked = client.post(f"/api/tags/{tag['id']}/revoke").json()
    assert revoked["status"] == "revoked"
    assert revoked["public_url"] is None
    assert client.post(f"/api/tags/{tag['id']}/resume").status_code == 400
    assert (
        client.patch(f"/api/tags/{tag['id']}", json={"status": "active"}).status_code == 400
    )

    consent = client.post("/api/consents", json={"consent_type": "privacy", "version": "1.0"})
    assert consent.status_code == 201

    export_resp = client.get("/api/account/export")
    assert export_resp.status_code == 200
    export_data = export_resp.json()
    assert export_data["user"]["email"] == "commuter@example.com"
    assert len(export_data["profiles"]) == 1
    assert len(export_data["tags"]) == 1
    assert len(export_data["consents"]) == 1

    del_resp = client.delete("/api/account")
    assert del_resp.status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    # Not purged at 29 days
    now = utc_now()
    assert purge_deleted_accounts(db_session, retention_days=30, now=now + timedelta(days=29)) == 0
    assert db_session.scalar(select(func.count()).select_from(User)) == 1

    # Purged at 31 days along with cascading records
    assert purge_deleted_accounts(db_session, retention_days=30, now=now + timedelta(days=31)) == 1
    assert db_session.scalar(select(func.count()).select_from(User)) == 0
    assert db_session.scalar(select(func.count()).select_from(Profile)) == 0
    assert db_session.scalar(select(func.count()).select_from(Tag)) == 0
    assert db_session.scalar(select(func.count()).select_from(EmergencyContact)) == 0

    audit_actions = list(db_session.scalars(select(AuditLog.action)).all())
    assert "account.delete" in audit_actions
    assert "account.hard_purge" in audit_actions


def test_tag_custom_cooldown_daily_cap_and_patch(client):
    authenticate_client(client, "tagpatch@example.com")
    profile = client.post(
        "/api/profiles",
        json={"display_first_name": "Kabir", "age_band": "18-30", "blood_group": "O+"},
    ).json()

    custom_tag = client.post(
        "/api/tags",
        json={
            "profile_id": profile["id"],
            "label": "Wallet Card",
            "tag_type": "wallet",
            "cooldown_seconds": 120,
            "daily_alert_cap": 5,
        },
    )
    assert custom_tag.status_code == 201
    tag_data = custom_tag.json()
    assert tag_data["cooldown_seconds"] == 120
    assert tag_data["daily_alert_cap"] == 5

    patched = client.patch(
        f"/api/tags/{tag_data['id']}",
        json={
            "label": "PVC Wallet Card",
            "cooldown_seconds": 300,
            "daily_alert_cap": 3,
            "status": "paused",
        },
    )
    assert patched.status_code == 200
    patched_data = patched.json()
    assert patched_data["label"] == "PVC Wallet Card"
    assert patched_data["cooldown_seconds"] == 300
    assert patched_data["daily_alert_cap"] == 3
    assert patched_data["status"] == "paused"
