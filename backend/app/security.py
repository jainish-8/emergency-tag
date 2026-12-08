import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.config import get_settings


def generate_random_token(num_bytes: int = 16) -> str:
    """Generate a URL-safe cryptographically random token (default: 128 bits)."""
    return secrets.token_urlsafe(num_bytes)


def generate_otp_code(length: int = 6) -> str:
    """Generate a zero-padded numeric one-time code."""
    return f"{secrets.randbelow(10**length):0{length}d}"


def derive_token(tag_id: Any, version: int) -> str:
    """Derive a 128-bit (22-char) URL-safe token for a tag and token version."""
    secret = get_settings().SECRET_KEY.encode("utf-8")
    digest = hmac.new(secret, f"{tag_id}:{version}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest[:16]).rstrip(b"=").decode("ascii")


def hash_secret(value: str, salt: str | None = None) -> str:
    """Compute a deterministic HMAC-SHA256 hex digest for indexed lookups."""
    secret_salt = (salt if salt is not None else get_settings().HASH_SALT).encode("utf-8")
    return hmac.new(secret_salt, value.encode("utf-8"), hashlib.sha256).hexdigest()


def hash_token(raw_token: str) -> str:
    """Hash a tag or auth token with the configured secret salt."""
    return hash_secret(raw_token)


def verify_secret_hash(value: str, expected_hash: str, salt: str | None = None) -> bool:
    """Constant-time verification against an HMAC-SHA256 digest."""
    computed = hash_secret(value, salt=salt)
    return hmac.compare_digest(computed, expected_hash)


def hash_ip(ip_address: str | None, extra_salt: str | None = None) -> str | None:
    """Salted one-way hash of an IP address without storing raw IPs."""
    if not ip_address:
        return None
    normalized = ip_address.strip()
    if extra_salt:
        normalized = f"{extra_salt}:{normalized}"
    return hash_secret(normalized)


def _resolve_keys(key: str | list[str] | None = None) -> list[str]:
    if key is None:
        keys = get_settings().encryption_keys
    elif isinstance(key, str):
        keys = [item.strip() for item in key.split(",") if item.strip()]
    else:
        keys = [item.strip() for item in key if item.strip()]
    if not keys:
        raise ValueError("No encryption key configured")
    return keys


def _get_fernet(key: str | list[str] | None = None) -> MultiFernet:
    return MultiFernet([Fernet(k.encode("utf-8")) for k in _resolve_keys(key)])


def encrypt_text(plaintext: str, key: str | list[str] | None = None) -> str:
    """Encrypt UTF-8 plaintext using MultiFernet (primary key encrypts)."""
    return _get_fernet(key).encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_text(ciphertext: str, key: str | list[str] | None = None) -> str:
    """Decrypt MultiFernet ciphertext using any configured key."""
    try:
        return _get_fernet(key).decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Invalid encrypted payload or encryption key") from exc


def can_decrypt_with_primary(ciphertext: str, key: str | list[str] | None = None) -> bool:
    """Return True if ciphertext is already encrypted with the first/primary Fernet key."""
    primary_key = _resolve_keys(key)[0]
    try:
        Fernet(primary_key.encode("utf-8")).decrypt(ciphertext.encode("utf-8"))
        return True
    except InvalidToken:
        return False


def rotate_ciphertext(ciphertext: str, key: str | list[str] | None = None) -> str:
    """Re-encrypt ciphertext onto the primary Fernet key using MultiFernet.rotate."""
    try:
        return _get_fernet(key).rotate(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Invalid encrypted payload or encryption key") from exc


def encrypt_json(data: dict[str, Any], key: str | list[str] | None = None) -> str:
    """Serialize a dictionary to compact JSON and encrypt it."""
    serialized = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    return encrypt_text(serialized, key=key)


def decrypt_json(ciphertext: str, key: str | list[str] | None = None) -> dict[str, Any]:
    """Decrypt and parse JSON payload back into a dictionary."""
    raw = decrypt_text(ciphertext, key=key)
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("Decrypted payload is not a JSON object")
    return parsed


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def sign_payload(payload: dict[str, Any], expires_in_seconds: int) -> str:
    """Create a tamper-proof HMAC-SHA256 signed token with expiration."""
    body = dict(payload)
    body["exp"] = int(time.time()) + expires_in_seconds
    encoded_body = _b64url_encode(
        json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    sig = hmac.new(
        get_settings().SECRET_KEY.encode("utf-8"),
        encoded_body.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{encoded_body}.{_b64url_encode(sig)}"


def verify_signed_payload(token: str) -> dict[str, Any] | None:
    """Verify HMAC signature and expiration; return payload dict or None."""
    if not token or not token.isascii() or "." not in token:
        return None
    encoded_body, encoded_sig = token.split(".", 1)
    try:
        expected_sig = hmac.new(
            get_settings().SECRET_KEY.encode("utf-8"),
            encoded_body.encode("ascii"),
            hashlib.sha256,
        ).digest()
        actual_sig = _b64url_decode(encoded_sig)
        if not hmac.compare_digest(actual_sig, expected_sig):
            return None
        payload = json.loads(_b64url_decode(encoded_body).decode("utf-8"))
    except (
        UnicodeEncodeError,
        binascii.Error,
        UnicodeDecodeError,
        json.JSONDecodeError,
        ValueError,
    ):
        return None
    if not isinstance(payload, dict):
        return None
    exp = payload.get("exp")
    if not isinstance(exp, int) or exp < int(time.time()):
        return None
    return payload
