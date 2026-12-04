import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.config import Settings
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
