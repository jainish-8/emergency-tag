"""Stable machine-readable error codes and application exception type."""
from enum import StrEnum
from typing import Any

from fastapi import HTTPException


class ErrorCode(StrEnum):
    AUTH_REQUIRED = "AUTH_REQUIRED"
    ADMIN_REQUIRED = "ADMIN_REQUIRED"
    ACCOUNT_DELETED = "ACCOUNT_DELETED"
    INVALID_OR_EXPIRED_OTP = "INVALID_OR_EXPIRED_OTP"
    OTP_EXPIRED = "OTP_EXPIRED"
    OTP_ATTEMPTS_EXCEEDED = "OTP_ATTEMPTS_EXCEEDED"
    INVALID_MAGIC_LINK = "INVALID_MAGIC_LINK"
    MAGIC_LINK_TOKEN_REQUIRED = "MAGIC_LINK_TOKEN_REQUIRED"
    OAUTH_NOT_CONFIGURED = "OAUTH_NOT_CONFIGURED"
    INVALID_OAUTH_STATE = "INVALID_OAUTH_STATE"
    OAUTH_EXCHANGE_FAILED = "OAUTH_EXCHANGE_FAILED"
    OAUTH_USERINFO_FAILED = "OAUTH_USERINFO_FAILED"
    OAUTH_EMAIL_UNVERIFIED = "OAUTH_EMAIL_UNVERIFIED"
    SESSION_NOT_FOUND = "SESSION_NOT_FOUND"
    INVALID_SECURITY_TOKEN = "INVALID_SECURITY_TOKEN"
    CSRF_ORIGIN_REJECTED = "CSRF_ORIGIN_REJECTED"
    PROFILE_NOT_FOUND = "PROFILE_NOT_FOUND"
    CONTACT_NOT_FOUND = "CONTACT_NOT_FOUND"
    CONTACT_LIMIT_REACHED = "CONTACT_LIMIT_REACHED"
    CONTACT_ENDPOINT_REQUIRED = "CONTACT_ENDPOINT_REQUIRED"
    CONTACT_PHONE_REQUIRED = "CONTACT_PHONE_REQUIRED"
    CONTACT_EMAIL_REQUIRED = "CONTACT_EMAIL_REQUIRED"
    CONTACT_SHOW_NUMBER_OPTED_OUT = "CONTACT_SHOW_NUMBER_OPTED_OUT"
    CONTACT_OPTED_OUT = "CONTACT_OPTED_OUT"
    INVALID_VERIFICATION_TOKEN = "INVALID_VERIFICATION_TOKEN"
    INVALID_OPT_OUT_TOKEN = "INVALID_OPT_OUT_TOKEN"
    TAG_NOT_FOUND = "TAG_NOT_FOUND"
    TAG_REVOKED = "TAG_REVOKED"
    NO_ACTIVE_CONTACTS = "NO_ACTIVE_CONTACTS"
    NO_ACTIVE_TAG = "NO_ACTIVE_TAG"
    NO_REACHABLE_CONTACT_CHANNELS = "NO_REACHABLE_CONTACT_CHANNELS"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    NOT_FOUND = "NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    HTTP_ERROR = "HTTP_ERROR"


class AppError(HTTPException):
    """HTTPException carrying a stable ErrorCode for API clients."""

    def __init__(
        self,
        *,
        status_code: int,
        error_code: ErrorCode,
        detail: Any,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        self.error_code = error_code


def infer_error_code(status_code: int) -> ErrorCode:
    if status_code == 401:
        return ErrorCode.AUTH_REQUIRED
    if status_code == 403:
        return ErrorCode.CSRF_ORIGIN_REJECTED
    if status_code == 404:
        return ErrorCode.NOT_FOUND
    if status_code == 405:
        return ErrorCode.METHOD_NOT_ALLOWED
    if status_code == 422:
        return ErrorCode.VALIDATION_ERROR
    if status_code == 503:
        return ErrorCode.SERVICE_UNAVAILABLE
    if status_code >= 500:
        return ErrorCode.INTERNAL_ERROR
    return ErrorCode.HTTP_ERROR
