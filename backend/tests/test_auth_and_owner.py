import re
import threading
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker
from starlette.requests import Request

from app.config import get_settings
from app.db import Base, enable_sqlite_foreign_keys, get_db
from app.deps import get_client_ip
from app.main import create_app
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

    # Non-ASCII state cookie returns 400 cleanly (never 500 TypeError in compare_digest)
    non_ascii_cookie_login = client.get(
        f"/api/auth/google/callback?code=abc&state={state}",
        headers=[
            (b"origin", b"http://localhost:5173"),
            (
                b"cookie",
                f"{settings.OAUTH_STATE_COOKIE_NAME}=wrong-nonc".encode("ascii") + b"\xe9",
            ),
        ],
        follow_redirects=False,
    )
    assert non_ascii_cookie_login.status_code == 400

    # State cookie is short-lived, HttpOnly, SameSite=Lax, and scoped to /api/auth/google
    set_cookie_header = login_resp.headers.get("set-cookie", "")
    assert f"{settings.OAUTH_STATE_COOKIE_NAME}=" in set_cookie_header
    assert "HttpOnly" in set_cookie_header
    assert "Max-Age=600" in set_cookie_header
    assert "SameSite=lax" in set_cookie_header.replace("SameSite=Lax", "SameSite=lax")
    assert "Path=/api/auth/google" in set_cookie_header

    # Expired state token is rejected even when matching cookie nonce is present
    from app.security import sign_payload

    expired_nonce = "expired-nonce-val"
    expired_state = sign_payload({"nonce": expired_nonce}, expires_in_seconds=-5)
    expired_client = TestClient(
        client.app,
        headers={"Origin": "http://localhost:5173"},
        cookies={settings.OAUTH_STATE_COOKIE_NAME: expired_nonce},
    )
    assert (
        expired_client.get(
            f"/api/auth/google/callback?code=abc&state={expired_state}",
            follow_redirects=False,
        ).status_code
        == 400
    )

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
    first_token = re.search(r"token=([A-Za-z0-9_\-]+)", first_body).group(1)

    # Second request invalidates both the first OTP code and the first magic-link token
    r2 = client.post("/api/auth/magic-link", json={"email": "flood@example.com"})
    assert r2.status_code == 200
    assert (
        client.post(
            "/api/auth/verify", json={"email": "flood@example.com", "code": first_code}
        ).status_code
        == 401
    )
    assert (
        client.post("/api/auth/magic-link/verify", json={"token": first_token}).status_code == 401
    )

    # Requests 3, 4, 5 succeed; 6th for same email is silently suppressed
    for _ in range(3):
        assert (
            client.post("/api/auth/magic-link", json={"email": "flood@example.com"}).status_code
            == 200
        )
    fifth_code = re.search(r"Use code (\d{6})", get_captured_messages()[-1].body).group(1)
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
    # Rate-limited 6th request must not invalidate the active 5th challenge
    assert (
        client.post(
            "/api/auth/verify", json={"email": "flood@example.com", "code": fifth_code}
        ).status_code
        == 200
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


def test_otp_attempts_are_committed_before_compare_and_survive_parallel_guesses(
    tmp_path, monkeypatch
):
    from app.api import auth as auth_api
    from app.security import verify_secret_hash

    db_file = tmp_path / "parallel_otp.db"
    eng = create_engine(
        f"sqlite+pysqlite:///{db_file}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    enable_sqlite_foreign_keys(eng)
    Base.metadata.create_all(bind=eng)
    SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=eng)

    app = create_app()

    def override_get_db():
        session = SessionFactory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app, headers={"Origin": "http://localhost:5173"}) as c:
            assert (
                c.post("/api/auth/magic-link", json={"email": "atomic@example.com"}).status_code
                == 200
            )
            valid_code = re.search(
                r"Use code (\d{6})", get_captured_messages()[-1].body
            ).group(1)

        observed_attempts_during_compare: list[int] = []
        barrier = threading.Barrier(8)

        def spy_verify(value: str, expected_hash: str) -> bool:
            with SessionFactory() as check_db:
                row = check_db.scalar(
                    select(AuthChallenge).where(AuthChallenge.email == "atomic@example.com")
                )
                observed_attempts_during_compare.append(row.attempts)
            return verify_secret_hash(value, expected_hash)

        monkeypatch.setattr(auth_api, "verify_secret_hash", spy_verify)

        statuses: list[int] = []
        lock = threading.Lock()

        def worker() -> None:
            with TestClient(app, headers={"Origin": "http://localhost:5173"}) as tc:
                barrier.wait()
                resp = tc.post(
                    "/api/auth/verify",
                    json={"email": "atomic@example.com", "code": "000000"},
                )
                with lock:
                    statuses.append(resp.status_code)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert statuses.count(401) == 5
        assert statuses.count(429) == 3
        assert len(observed_attempts_during_compare) == 5
        assert all(count >= 1 for count in observed_attempts_during_compare)

        # Even the valid code is rejected with 429 once max attempts are exhausted
        with TestClient(app, headers={"Origin": "http://localhost:5173"}) as c:
            locked = c.post(
                "/api/auth/verify",
                json={"email": "atomic@example.com", "code": valid_code},
            )
            assert locked.status_code == 429
    finally:
        eng.dispose()


def test_otp_concurrent_consume_returns_401_not_429(client, db_session, monkeypatch):
    client.post("/api/auth/magic-link", json={"email": "race@example.com"})
    code = re.search(r"Use code (\d{6})", get_captured_messages()[-1].body).group(1)

    original_execute = db_session.execute
    injected = False

    def racing_execute(stmt, *args, **kwargs):
        nonlocal injected
        if not injected and getattr(stmt, "is_dml", False):
            injected = True
            from sqlalchemy import update as sa_update

            original_execute(
                sa_update(AuthChallenge)
                .where(AuthChallenge.email == "race@example.com")
                .values(consumed_at=utc_now())
            )
            db_session.commit()
        return original_execute(stmt, *args, **kwargs)

    monkeypatch.setattr(db_session, "execute", racing_execute)
    resp = client.post("/api/auth/verify", json={"email": "race@example.com", "code": code})
    assert resp.status_code == 401


def test_active_sessions_list_revoke_one_and_sign_out_everywhere(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", True)

    # Device 1 signs in
    c1 = TestClient(
        client.app,
        headers={
            "Origin": "http://localhost:5173",
            "User-Agent": "Mozilla/5.0 (Linux; Android 14) Chrome/120.0",
            "CF-Connecting-IP": "198.51.100.10",
            "CF-IPCountry": "IN",
            "CF-IPCity": "Bengaluru",
        },
    )
    authenticate_client(c1, "sessions@example.com")

    # Device 2 signs in
    c2 = TestClient(
        client.app,
        headers={
            "Origin": "http://localhost:5173",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Firefox/125.0",
            "CF-Connecting-IP": "203.0.113.20",
            "CF-IPCountry": "IN",
            "CF-IPCity": "Delhi",
        },
    )
    authenticate_client(c2, "sessions@example.com")

    list_resp = c2.get("/api/auth/sessions")
    assert list_resp.status_code == 200
    sessions = list_resp.json()
    assert len(sessions) == 2
    current = next(s for s in sessions if s["is_current"])
    other = next(s for s in sessions if not s["is_current"])
    assert "Firefox" in current["device"] and "Windows" in current["device"]
    assert current["rough_location"] == "Delhi, IN"
    assert current["last_active_at"] is not None
    assert "Chrome" in other["device"] and "Android" in other["device"]
    assert other["rough_location"] == "Bengaluru, IN"

    # Revoke device 1 only
    rev_resp = c2.delete(f"/api/auth/sessions/{other['id']}")
    assert rev_resp.status_code == 200
    assert c1.get("/api/auth/me").status_code == 401
    assert c2.get("/api/auth/me").status_code == 200

    # Sign out everywhere revokes device 2 as well
    all_resp = c2.post("/api/auth/sessions/revoke-all")
    assert all_resp.status_code == 200
    assert c2.get("/api/auth/me").status_code == 401


def test_security_emails_and_this_was_not_me_revokes_all_sessions(client, db_session):
    c1 = TestClient(
        client.app,
        headers={
            "Origin": "http://localhost:5173",
            "User-Agent": "Mozilla/5.0 (Linux; Android 14) Chrome/120.0",
        },
    )
    authenticate_client(c1, "secmail@example.com")

    # Repeat sign-in on same device should NOT trigger a new-device email
    before_same = len(get_captured_messages())
    c1_repeat = TestClient(
        client.app,
        headers={
            "Origin": "http://localhost:5173",
            "User-Agent": "Mozilla/5.0 (Linux; Android 14) Chrome/120.0",
        },
    )
    authenticate_client(c1_repeat, "secmail@example.com")
    same_device_emails = [
        m
        for m in get_captured_messages()[before_same:]
        if m.channel == "email" and "new device" in (m.subject or "").lower()
    ]
    assert same_device_emails == []

    # Sign in from a NEW device triggers security email with 'This was not me' link
    before_new = len(get_captured_messages())
    c2 = TestClient(
        client.app,
        headers={
            "Origin": "http://localhost:5173",
            "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Safari/604.1",
        },
    )
    authenticate_client(c2, "secmail@example.com")
    new_dev_email = next(
        m
        for m in get_captured_messages()[before_new:]
        if m.channel == "email"
        and m.recipient == "secmail@example.com"
        and "new device" in (m.subject or "").lower()
    )
    assert "this was not me" in new_dev_email.body.lower()
    revoke_match = re.search(
        r"/api/auth/security/revoke-all\?token=([A-Za-z0-9_\-\.]+)", new_dev_email.body
    )
    assert revoke_match is not None
    revoke_token = revoke_match.group(1)

    # Create profile, add contact, update contact, export, and delete -> each sends security email
    profile = c1.post(
        "/api/profiles",
        json={"display_first_name": "Ananya", "age_band": "18-30", "blood_group": "A+"},
    ).json()

    before_add_contact = len(get_captured_messages())
    contact = c1.post(
        f"/api/profiles/{profile['id']}/contacts",
        json={"name": "Dad", "relation": "Father", "phone": "9876543210", "email": "dad@ex.com"},
    ).json()
    add_sec_email = next(
        m
        for m in get_captured_messages()[before_add_contact:]
        if m.channel == "email"
        and m.recipient == "secmail@example.com"
        and "contact" in (m.subject or "").lower()
    )
    assert "this was not me" in add_sec_email.body.lower()

    before_upd_contact = len(get_captured_messages())
    c1.put(f"/api/contacts/{contact['id']}", json={"phone": "9876543211"})
    upd_sec_email = next(
        m
        for m in get_captured_messages()[before_upd_contact:]
        if m.channel == "email"
        and m.recipient == "secmail@example.com"
        and "contact" in (m.subject or "").lower()
    )
    assert "this was not me" in upd_sec_email.body.lower()

    before_export = len(get_captured_messages())
    assert c1.get("/api/account/export").status_code == 200
    export_sec_email = next(
        m
        for m in get_captured_messages()[before_export:]
        if m.channel == "email"
        and m.recipient == "secmail@example.com"
        and "export" in (m.subject or "").lower()
    )
    assert "this was not me" in export_sec_email.body.lower()

    # Clicking GET on 'This was not me' renders confirmation page and MUST NOT revoke sessions yet
    get_revoke = c1.get(f"/api/auth/security/revoke-all?token={revoke_token}")
    assert get_revoke.status_code == 200
    assert 'method="post"' in get_revoke.text
    assert c1.get("/api/auth/me").status_code == 200
    assert c2.get("/api/auth/me").status_code == 200

    # Submitting POST revokes ALL active sessions
    post_revoke = c1.post("/api/auth/security/revoke-all", data={"token": revoke_token})
    assert post_revoke.status_code == 200
    assert c1.get("/api/auth/me").status_code == 401
    assert c2.get("/api/auth/me").status_code == 401

    # Re-authenticate and test account deletion security email
    authenticate_client(c1, "secmail@example.com")
    before_del = len(get_captured_messages())
    assert c1.delete("/api/account").status_code == 200
    del_sec_email = next(
        m
        for m in get_captured_messages()[before_del:]
        if m.channel == "email"
        and m.recipient == "secmail@example.com"
        and "deletion" in (m.subject or "").lower()
    )
    assert "this was not me" in del_sec_email.body.lower()
