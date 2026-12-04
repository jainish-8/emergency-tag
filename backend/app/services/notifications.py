import logging
import uuid
from dataclasses import dataclass
from typing import Protocol

from app.config import get_settings

logger = logging.getLogger("resq.notifications")


@dataclass(slots=True)
class DeliveryResult:
    ok: bool
    provider_message_id: str | None = None
    error: str | None = None


@dataclass(slots=True)
class CapturedMessage:
    channel: str  # "sms" | "email"
    recipient: str
    subject: str | None
    body: str
    message_id: str


class SmsProvider(Protocol):
    def send_sms(self, to_phone: str, body: str) -> DeliveryResult: ...


class EmailProvider(Protocol):
    def send_email(self, to_email: str, subject: str, body: str) -> DeliveryResult: ...


# In-memory store useful for local inspection and automated tests
_SENT_MESSAGES: list[CapturedMessage] = []


def get_captured_messages() -> list[CapturedMessage]:
    return list(_SENT_MESSAGES)


def clear_captured_messages() -> None:
    _SENT_MESSAGES.clear()


class ConsoleSmsProvider:
    """Development/test SMS provider that logs and records messages locally."""

    def send_sms(self, to_phone: str, body: str) -> DeliveryResult:
        msg_id = f"console-sms-{uuid.uuid4().hex[:12]}"
        _SENT_MESSAGES.append(
            CapturedMessage(
                channel="sms",
                recipient=to_phone,
                subject=None,
                body=body,
                message_id=msg_id,
            )
        )
        logger.info("SMS [console] -> %s | %s", to_phone, body)
        return DeliveryResult(ok=True, provider_message_id=msg_id)


class ConsoleEmailProvider:
    """Development/test email provider that logs and records messages locally."""

    def send_email(self, to_email: str, subject: str, body: str) -> DeliveryResult:
        msg_id = f"console-email-{uuid.uuid4().hex[:12]}"
        _SENT_MESSAGES.append(
            CapturedMessage(
                channel="email",
                recipient=to_email,
                subject=subject,
                body=body,
                message_id=msg_id,
            )
        )
        logger.info("EMAIL [console] -> %s | %s | %s", to_email, subject, body)
        return DeliveryResult(ok=True, provider_message_id=msg_id)


def get_sms_provider() -> SmsProvider:
    provider = get_settings().SMS_PROVIDER.lower()
    if provider == "console":
        return ConsoleSmsProvider()
    raise ValueError(f"Unsupported SMS_PROVIDER: {provider}")


def get_email_provider() -> EmailProvider:
    provider = get_settings().EMAIL_PROVIDER.lower()
    if provider == "console":
        return ConsoleEmailProvider()
    raise ValueError(f"Unsupported EMAIL_PROVIDER: {provider}")


def send_magic_link_email(to_email: str, raw_token: str, otp_code: str) -> DeliveryResult:
    settings = get_settings()
    verify_url = f"{settings.PUBLIC_BASE_URL}/api/auth/magic-link/verify?token={raw_token}"
    subject = f"Your {settings.APP_NAME} sign-in code: {otp_code}"
    body = (
        f"Use code {otp_code} to sign in to {settings.APP_NAME}, or open this link:\n"
        f"{verify_url}\n\n"
        f"This link and code expire in {settings.MAGIC_LINK_TTL_MINUTES} minutes."
    )
    return get_email_provider().send_email(to_email=to_email, subject=subject, body=body)


def send_contact_verification_notice(
    contact_name: str,
    owner_profile_name: str,
    verify_token: str,
    phone: str | None,
    email: str | None,
) -> None:
    """Notify an emergency contact that they were added, with verify and opt-out links."""
    settings = get_settings()
    verify_url = f"{settings.PUBLIC_BASE_URL}/api/contacts/verify/{verify_token}"
    opt_out_url = f"{settings.PUBLIC_BASE_URL}/api/contacts/opt-out/{verify_token}"

    if phone:
        sms_body = (
            f"{settings.APP_NAME}: {owner_profile_name} added you ({contact_name}) "
            f"as an emergency contact. Confirm: {verify_url} | Opt out: {opt_out_url}"
        )
        get_sms_provider().send_sms(to_phone=phone, body=sms_body)

    if email:
        subject = f"{owner_profile_name} added you as an emergency contact on {settings.APP_NAME}"
        email_body = (
            f"Hi {contact_name},\n\n"
            f"{owner_profile_name} listed you as an emergency contact on {settings.APP_NAME}.\n"
            f"Confirm you agree to receive emergency alerts: {verify_url}\n"
            f"If you do not want to be listed, opt out anytime: {opt_out_url}\n"
        )
        get_email_provider().send_email(to_email=email, subject=subject, body=email_body)
