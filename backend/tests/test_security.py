import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.security import (
    decrypt_json,
    decrypt_text,
    encrypt_json,
    encrypt_text,
    generate_otp_code,
    generate_random_token,
    hash_ip,
    hash_secret,
    sign_payload,
    verify_secret_hash,
    verify_signed_payload,
)


def test_random_token_entropy_and_uniqueness():
    t1 = generate_random_token(16)
    t2 = generate_random_token(16)
    assert len(t1) >= 22
    assert t1 != t2


def test_otp_code_format():
    code = generate_otp_code(6)
    assert len(code) == 6
    assert code.isdigit()


def test_hmac_hash_and_constant_time_verify():
    digest = hash_secret("my-token-123")
    assert len(digest) == 64
    assert verify_secret_hash("my-token-123", digest) is True
    assert verify_secret_hash("wrong-token", digest) is False
    assert hash_ip(None) is None
    assert hash_ip("192.168.1.1") == hash_ip(" 192.168.1.1 ")


def test_fernet_encryption_roundtrip_and_tamper_rejection():
    sample = {"allergies": ["penicillin"], "medicines": "Metformin 500mg"}
    ciphertext = encrypt_json(sample)
    assert "penicillin" not in ciphertext
    assert decrypt_json(ciphertext) == sample

    other_key = Fernet.generate_key().decode("utf-8")
    with pytest.raises(ValueError):
        decrypt_json(ciphertext, key=other_key)

    text_cipher = encrypt_text("secret-tag-token")
    assert decrypt_text(text_cipher) == "secret-tag-token"


def test_signed_payload_verification_and_expiry():
    token = sign_payload({"user": "u1"}, expires_in_seconds=60)
    decoded = verify_signed_payload(token)
    assert decoded is not None
    assert decoded["user"] == "u1"

    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
    assert verify_signed_payload(tampered) is None

    expired = sign_payload({"user": "u1"}, expires_in_seconds=-5)
    assert verify_signed_payload(expired) is None

    # Non-ASCII tokens must return None cleanly instead of raising UnicodeEncodeError
    assert verify_signed_payload("héllo.world") is None
    assert verify_signed_payload("hello.wörld") is None


def test_production_settings_reject_default_or_weak_secrets():
    valid_fernet = Fernet.generate_key().decode("utf-8")

    with pytest.raises(ValidationError):
        Settings(ENV="production")

    with pytest.raises(ValidationError):
        Settings(
            ENV="production",
            SECRET_KEY="unique-production-secret-key-at-least-32-chars",
            HASH_SALT="dev-only-change-me-hash-salt",
            DATA_ENCRYPTION_KEY=valid_fernet,
        )

    with pytest.raises(ValidationError):
        Settings(
            ENV="production",
            SECRET_KEY="unique-production-secret-key-at-least-32-chars",
            HASH_SALT="unique-production-hash-salt-1234",
            DATA_ENCRYPTION_KEY="not-a-valid-fernet-key",
        )

    ok = Settings(
        ENV="production",
        SECRET_KEY="unique-production-secret-key-at-least-32-chars",
        HASH_SALT="unique-production-hash-salt-1234",
        DATA_ENCRYPTION_KEY=valid_fernet,
    )
    assert ok.ENV == "production"


def test_multifernet_key_rotation_and_reencrypt_script(db, make_tag, monkeypatch):
    from app.models import Profile
    from app.services.key_rotation import reencrypt_profiles

    old_key = Fernet.generate_key().decode("utf-8")
    new_key = Fernet.generate_key().decode("utf-8")

    settings = get_settings()
    # Encrypt existing profile medical data with old_key
    monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEY", old_key)
    tag, _ = make_tag()
    profile = db.get(Profile, tag.profile_id)
    assert decrypt_json(profile.medical_data_enc, key=old_key)["allergies"] == ["Penicillin"]

    # Configure rotated key list: first encrypts, all decrypt
    monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEY", f"{new_key},{old_key}")
    assert decrypt_json(profile.medical_data_enc)["allergies"] == ["Penicillin"]

    new_cipher = encrypt_json({"allergies": ["Latex"]})
    assert decrypt_json(new_cipher, key=new_key)["allergies"] == ["Latex"]
    with pytest.raises(ValueError):
        decrypt_json(new_cipher, key=old_key)

    # Re-encrypt all rows onto primary key via script entrypoint
    from scripts import reencrypt_data

    class SessionCtx:
        def __enter__(self):
            return db

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(reencrypt_data, "SessionLocal", lambda: SessionCtx())
    reencrypt_data.main(["--dry-run"])
    # Dry run keeps old ciphertext unchanged
    db.expire_all()
    with pytest.raises(ValueError):
        decrypt_json(db.get(Profile, tag.profile_id).medical_data_enc, key=new_key)

    reencrypt_data.main([])
    # Second run skips already-rotated rows
    stats = reencrypt_profiles(db)
    assert stats["skipped"] == 1
    assert stats["rotated"] == 0

    # Dropping old_key now still decrypts cleanly
    monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEY", new_key)
    db.expire_all()
    refreshed = db.get(Profile, tag.profile_id)
    assert decrypt_json(refreshed.medical_data_enc)["allergies"] == ["Penicillin"]

    # Production settings accept rotated key list and reject invalid secondary key
    prod_ok = Settings(
        ENV="production",
        SECRET_KEY="unique-production-secret-key-at-least-32-chars",
        HASH_SALT="unique-production-hash-salt-1234",
        DATA_ENCRYPTION_KEY=f"{new_key},{old_key}",
    )
    assert prod_ok.encryption_keys == [new_key, old_key]

    with pytest.raises(ValidationError):
        Settings(
            ENV="production",
            SECRET_KEY="unique-production-secret-key-at-least-32-chars",
            HASH_SALT="unique-production-hash-salt-1234",
            DATA_ENCRYPTION_KEY=f"{new_key},bad-key",
        )


def test_logs_and_error_tracking_redact_secrets(client, caplog, monkeypatch):
    import logging

    from app.redaction import redact_error_event, redact_secrets
    from app.services.notifications import send_contact_verification_notice, send_scan_alert

    with caplog.at_level(logging.INFO):
        client.post("/api/auth/magic-link", json={"email": "secret-user@example.com"})
        send_contact_verification_notice(
            contact_name="Mom",
            owner_profile_name="Rohan",
            verify_token="contact-secret-token-987654",
            phone="+919876543210",
            email="mom-secret@example.com",
        )
        send_scan_alert(
            "sms",
            recipient="+919876543210",
            display_first_name="Rohan",
            raw_alert_token="alert-secret-token-123456",
        )

        # Also check exception / direct logger redaction
        resq_logger = logging.getLogger("resq.test")
        resq_logger.error(
            "Failed for user@example.com phone +919876543210 code 654321 token=tok_secret_12345"
        )

    logs = caplog.text
    for sensitive in (
        "secret-user@example.com",
        "mom-secret@example.com",
        "user@example.com",
        "+919876543210",
        "9876543210",
        "contact-secret-token-987654",
        "alert-secret-token-123456",
        "tok_secret_12345",
        "654321",
    ):
        assert sensitive not in logs

    # Direct redaction helper keeps UUIDs/dates intact while stripping PII/tokens
    sample = (
        "id=550e8400-e29b-41d4-a716-446655440000 date=2026-12-09 "
        "email=a@b.com phone=+919876543210 otp=123456 /t/secretTagToken123"
    )
    redacted = redact_secrets(sample)
    assert "550e8400-e29b-41d4-a716-446655440000" in redacted
    assert "2026-12-09" in redacted
    assert "a@b.com" not in redacted
    assert "9876543210" not in redacted
    assert "123456" not in redacted
    assert "secretTagToken123" not in redacted

    # Error-tracking redaction hook strips request headers, cookies, user PII, and message secrets
    event = {
        "request": {
            "url": "https://app.example/api/auth/magic-link/verify?token=rawMagicTok123456",
            "headers": {"Authorization": "Bearer secret-jwt", "Cookie": "resq_session=abc123"},
        },
        "user": {"id": "u1", "email": "victim@example.com", "ip_address": "1.2.3.4"},
        "extra": {"phone": "+919876543210", "note": "Use code 998877 for victim@example.com"},
    }
    cleaned = redact_error_event(event, None)
    serialized = str(cleaned)
    for secret in (
        "rawMagicTok123456",
        "secret-jwt",
        "abc123",
        "victim@example.com",
        "9876543210",
        "998877",
    ):
        assert secret not in serialized


def test_security_headers_on_every_response(client, make_tag, db):
    from app.services.scans import record_scan
    from tests.conftest import BROWSER_UA

    tag, token = make_tag()
    ev = record_scan(db, tag, user_agent=BROWSER_UA, ip="1.2.3.4")
    alert_token = ev.alerts[0].payload["raw_alert_token"]

    # API / health responses get HSTS, strict no-inline-script CSP, and off Permissions-Policy
    for path in ("/health", "/api/auth/me"):
        resp = client.get(path)
        assert resp.headers["strict-transport-security"].startswith("max-age=")
        assert resp.headers["x-content-type-options"] == "nosniff"
        assert resp.headers["x-frame-options"] == "DENY"
        assert resp.headers["referrer-policy"] == "no-referrer"
        assert (
            resp.headers["permissions-policy"]
            == "geolocation=(), camera=(), microphone=(), payment=()"
        )
        csp = resp.headers["content-security-policy"]
        assert "script-src 'self'" in csp
        assert "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]
        assert "frame-ancestors 'none'" in csp
        assert "base-uri 'none'" in csp

    # Scan page allows geolocation=(self), keeps nonce CSP, and adds noindex
    scan_page = client.get(f"/t/{token}")
    assert scan_page.status_code == 200
    assert scan_page.headers["strict-transport-security"].startswith("max-age=")
    assert (
        scan_page.headers["permissions-policy"]
        == "geolocation=(self), camera=(), microphone=(), payment=()"
    )
    assert scan_page.headers["x-robots-tag"] == "noindex"

    # Family alert, pixel, and /c/ routes include noindex + geolocation=()
    for noindex_path in (f"/t/{token}/p.gif", f"/a/{alert_token}", "/c/sample"):
        r = client.get(noindex_path)
        assert r.headers["x-robots-tag"] == "noindex"
        assert (
            r.headers["permissions-policy"]
            == "geolocation=(), camera=(), microphone=(), payment=()"
        )


def test_ci_workflow_runs_postgres_and_scanners():
    from pathlib import Path

    ci_path = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml"
    assert ci_path.exists()
    content = ci_path.read_text(encoding="utf-8")
    assert "postgres:" in content
    assert "pytest" in content
    assert "ruff" in content
    assert "alembic upgrade head" in content
    assert "pip-audit" in content
    assert "npm audit" in content
    assert "gitleaks" in content
