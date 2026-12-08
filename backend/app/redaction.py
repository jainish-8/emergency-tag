"""Secret and PII redaction for logs and error-tracking events."""
import logging
import re
import traceback
from typing import Any

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_QUERY_TOKEN_RE = re.compile(
    r"(?i)(\b(?:token|code|otp|secret|api_key|apikey|access_token|refresh_token|password)"
    r"\s*[=:]\s*)([^\s&;,\"']+)"
)
_PATH_TOKEN_RE = re.compile(
    r"(/(?:t|a|api/contacts/verify|api/contacts/opt-out)/)([A-Za-z0-9_\-\.]{8,})"
)
_BEARER_RE = re.compile(r"(?i)(Bearer\s+)([A-Za-z0-9_\-\.=]+)")
_COOKIE_SECRET_RE = re.compile(
    r"(?i)((?:resq_session|resq_oauth_state|session|cookie)\s*=\s*)([^\s;,\"']+)"
)
_OTP_TEXT_RE = re.compile(
    r"(?i)(\b(?:code|otp|pin|passcode)\b(?:\s+is|\s*[:=#-])?\s*)(\d{6}\b)"
)
_FERNET_RE = re.compile(r"\bgAAAAAB[A-Za-z0-9_\-=]{20,}\b")
# Matches E.164/international numbers (+919876543210, +1 555 234 5678) and 10+ digit phone numbers,
# while deliberately excluding UUIDs (hex-dash groups) and ISO dates (YYYY-MM-DD).
_PHONE_RE = re.compile(
    r"(?<![A-Za-z0-9\-])(?:\+\d{1,3}[\s\-()]*(?:\d[\s\-()]*){6,14}\d|\b[6-9]\d{9}\b|\b\d{3}[-.\s]\d{3}[-.\s]\d{4}\b)(?![A-Za-z0-9\-])"
)

_SENSITIVE_EVENT_KEYS = {
    "authorization",
    "cookie",
    "set-cookie",
    "x-api-key",
    "password",
    "secret",
    "secret_key",
    "token",
    "raw_token",
    "raw_alert_token",
    "otp",
    "otp_code",
    "code",
    "phone",
    "email",
    "ip_address",
    "ip",
    "cookies",
}


def redact_secrets(value: str) -> str:
    """Redact emails, phone numbers, OTP codes, and secret tokens from free-form text."""
    if not value:
        return value
    text = _EMAIL_RE.sub("[REDACTED_EMAIL]", value)
    text = _PATH_TOKEN_RE.sub(r"\1[REDACTED]", text)
    text = _QUERY_TOKEN_RE.sub(r"\1[REDACTED]", text)
    text = _BEARER_RE.sub(r"\1[REDACTED]", text)
    text = _COOKIE_SECRET_RE.sub(r"\1[REDACTED]", text)
    text = _OTP_TEXT_RE.sub(r"\1[REDACTED_OTP]", text)
    text = _FERNET_RE.sub("[REDACTED_CIPHERTEXT]", text)
    text = _PHONE_RE.sub("[REDACTED_PHONE]", text)
    return text


class RedactingFilter(logging.Filter):
    """Logging filter that redacts secrets from formatted messages and tracebacks."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)
        record.msg = redact_secrets(rendered)
        record.args = None

        if record.exc_info:
            formatted_tb = "".join(traceback.format_exception(*record.exc_info))
            record.exc_text = redact_secrets(formatted_tb.rstrip())
            record.exc_info = None
        elif record.exc_text:
            record.exc_text = redact_secrets(record.exc_text)
        return True


_ORIGINAL_RECORD_FACTORY = logging.getLogRecordFactory()
_FACTORY_INSTALLED = False


class _RedactingLogRecord(logging.LogRecord):
    def getMessage(self) -> str:  # noqa: N802
        return redact_secrets(super().getMessage())


def _redacting_record_factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
    record = _ORIGINAL_RECORD_FACTORY(*args, **kwargs)
    if record.name.startswith(("resq", "app", "uvicorn", "fastapi")):
        record.__class__ = _RedactingLogRecord
    return record


def configure_redacting_logging(root_logger_name: str = "resq") -> None:
    """Install log redaction via LogRecord factory and RedactingFilter."""
    global _FACTORY_INSTALLED
    if not _FACTORY_INSTALLED:
        logging.setLogRecordFactory(_redacting_record_factory)
        _FACTORY_INSTALLED = True

    redactor = RedactingFilter()

    app_logger = logging.getLogger(root_logger_name)
    if not any(isinstance(f, RedactingFilter) for f in app_logger.filters):
        app_logger.addFilter(redactor)

    for name, existing in logging.Logger.manager.loggerDict.items():
        if isinstance(existing, logging.Logger) and name.startswith(root_logger_name):
            if not any(isinstance(f, RedactingFilter) for f in existing.filters):
                existing.addFilter(redactor)

    root_logger = logging.getLogger()
    for handler in root_logger.handlers:
        if not any(isinstance(f, RedactingFilter) for f in handler.filters):
            handler.addFilter(redactor)


def _redact_structure(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact_secrets(obj)
    if isinstance(obj, list):
        return [_redact_structure(item) for item in obj]
    if isinstance(obj, tuple):
        return tuple(_redact_structure(item) for item in obj)
    if isinstance(obj, dict):
        cleaned: dict[Any, Any] = {}
        for k, v in obj.items():
            key_lower = str(k).lower()
            if key_lower in _SENSITIVE_EVENT_KEYS:
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = _redact_structure(v)
        return cleaned
    return obj


def redact_error_event(
    event: dict[str, Any], _hint: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Error-tracking before_send hook that strips PII, tokens, OTPs, and auth headers."""
    redacted = _redact_structure(event)
    return redacted if isinstance(redacted, dict) else {}
