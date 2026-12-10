import logging
import smtplib
import uuid
from dataclasses import dataclass
from email.message import EmailMessage as MimeEmailMessage
from typing import Any, Protocol

import httpx

from app.config import get_settings
from app.redaction import redact_secrets
from app.security import sign_payload

logger = logging.getLogger("resq.notifications")


@dataclass(slots=True)
class DeliveryResult:
    ok: bool
    provider_message_id: str | None = None
    error: str | None = None


@dataclass(slots=True)
class CapturedMessage:
    channel: str  # "sms" | "whatsapp" | "email"
    recipient: str
    subject: str | None
    body: str
    message_id: str


class SmsProvider(Protocol):
    def send_sms(self, to_phone: str, body: str) -> DeliveryResult: ...


class WhatsAppProvider(Protocol):
    def send_whatsapp(self, to_phone: str, body: str) -> DeliveryResult: ...


class EmailProvider(Protocol):
    def send_email(self, to_email: str, subject: str, body: str) -> DeliveryResult: ...


# In-memory store useful for local inspection and automated tests
_SENT_MESSAGES: list[CapturedMessage] = []


def get_captured_messages() -> list[CapturedMessage]:
    return list(_SENT_MESSAGES)


def clear_captured_messages() -> None:
    _SENT_MESSAGES.clear()


def _record_console_message(
    channel: str, recipient: str, body: str, subject: str | None = None
) -> DeliveryResult:
    msg_id = f"console-{channel}-{uuid.uuid4().hex[:12]}"
    _SENT_MESSAGES.append(
        CapturedMessage(
            channel=channel,
            recipient=recipient,
            subject=subject,
            body=body,
            message_id=msg_id,
        )
    )
    if subject:
        logger.info(
            "%s [console] -> %s | %s | id=%s",
            channel.upper(),
            redact_secrets(recipient),
            redact_secrets(subject),
            msg_id,
        )
        if get_settings().ENV == "development":
            print(
                f"\n[DEV {channel.upper()}] To: {recipient}\nSubject: {subject}\n{body}\n",
                flush=True,
            )
    else:
        logger.info(
            "%s [console] -> %s | id=%s",
            channel.upper(),
            redact_secrets(recipient),
            msg_id,
        )
        if get_settings().ENV == "development":
            print(f"\n[DEV {channel.upper()}] To: {recipient}\n{body}\n", flush=True)
    return DeliveryResult(ok=True, provider_message_id=msg_id)


def _post_http_delivery(
    url: str,
    api_key: str,
    payload: dict[str, Any],
    *,
    channel: str,
) -> DeliveryResult:
    if not url:
        return DeliveryResult(ok=False, error=f"{channel.upper()} webhook URL is not configured")

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(url, json=payload, headers=headers)
    except httpx.HTTPError as exc:
        err = redact_secrets(str(exc))
        return DeliveryResult(ok=False, error=f"{channel} HTTP error: {err}"[:500])

    if 200 <= resp.status_code < 300:
        msg_id: str | None = None
        try:
            data = resp.json()
            if isinstance(data, dict):
                raw_id = data.get("id") or data.get("message_id")
                if raw_id is not None:
                    msg_id = str(raw_id)
        except ValueError:
            pass
        return DeliveryResult(
            ok=True,
            provider_message_id=msg_id or f"http-{channel}-{uuid.uuid4().hex[:12]}",
        )

    return DeliveryResult(
        ok=False,
        error=f"{channel} provider HTTP {resp.status_code}: {resp.text[:300]}"[:500],
    )


class ConsoleSmsProvider:
    """Development/test SMS provider that logs and records messages locally."""

    def send_sms(self, to_phone: str, body: str) -> DeliveryResult:
        if get_settings().SMS_KILL_SWITCH:
            logger.warning("Global SMS kill switch enabled; blocking SMS send")
            return DeliveryResult(ok=False, error="SMS delivery disabled by global kill switch")
        return _record_console_message("sms", to_phone, body)


class ConsoleWhatsAppProvider:
    """Development/test WhatsApp provider that logs and records messages locally."""

    def send_whatsapp(self, to_phone: str, body: str) -> DeliveryResult:
        if get_settings().WHATSAPP_KILL_SWITCH:
            logger.warning("Global WhatsApp kill switch enabled; blocking WhatsApp send")
            return DeliveryResult(
                ok=False, error="WhatsApp delivery disabled by global kill switch"
            )
        return _record_console_message("whatsapp", to_phone, body)


class ConsoleEmailProvider:
    """Development/test email provider that logs and records messages locally."""

    def send_email(self, to_email: str, subject: str, body: str) -> DeliveryResult:
        return _record_console_message("email", to_email, body, subject=subject)


class HttpSmsProvider:
    """Real HTTP gateway adapter for SMS delivery."""

    def __init__(self, url: str, api_key: str = "") -> None:
        self.url = url
        self.api_key = api_key

    def send_sms(self, to_phone: str, body: str) -> DeliveryResult:
        if get_settings().SMS_KILL_SWITCH:
            logger.warning("Global SMS kill switch enabled; blocking SMS send")
            return DeliveryResult(ok=False, error="SMS delivery disabled by global kill switch")
        return _post_http_delivery(
            self.url,
            self.api_key,
            {"to": to_phone, "body": body},
            channel="sms",
        )


class HttpWhatsAppProvider:
    """Real HTTP gateway adapter for WhatsApp delivery."""

    def __init__(self, url: str, api_key: str = "") -> None:
        self.url = url
        self.api_key = api_key

    def send_whatsapp(self, to_phone: str, body: str) -> DeliveryResult:
        if get_settings().WHATSAPP_KILL_SWITCH:
            logger.warning("Global WhatsApp kill switch enabled; blocking WhatsApp send")
            return DeliveryResult(
                ok=False, error="WhatsApp delivery disabled by global kill switch"
            )
        return _post_http_delivery(
            self.url,
            self.api_key,
            {"to": to_phone, "body": body},
            channel="whatsapp",
        )


class HttpEmailProvider:
    """Real HTTP gateway adapter for transactional email delivery."""

    def __init__(self, url: str, api_key: str = "", email_from: str = "") -> None:
        self.url = url
        self.api_key = api_key
        self.email_from = email_from

    def send_email(self, to_email: str, subject: str, body: str) -> DeliveryResult:
        return _post_http_delivery(
            self.url,
            self.api_key,
            {
                "from": self.email_from,
                "to": to_email,
                "subject": subject,
                "text": body,
            },
            channel="email",
        )


class SmtpEmailProvider:
    """SMTP adapter (e.g., Gmail App Password, Brevo, Mailtrap) for real email delivery."""

    def __init__(
        self,
        *,
        host: str,
        port: int = 587,
        username: str = "",
        password: str = "",
        email_from: str = "",
        use_tls: bool = True,
        use_ssl: bool = False,
    ) -> None:
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.email_from = email_from or username
        self.use_tls = use_tls
        self.use_ssl = use_ssl

    def send_email(self, to_email: str, subject: str, body: str) -> DeliveryResult:
        if not self.host:
            return DeliveryResult(ok=False, error="SMTP_HOST is not configured")

        msg = MimeEmailMessage()
        msg["From"] = self.email_from
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.set_content(body)

        try:
            smtp_cls = smtplib.SMTP_SSL if self.use_ssl else smtplib.SMTP
            with smtp_cls(self.host, self.port, timeout=15) as server:
                server.ehlo()
                if self.use_tls and not self.use_ssl:
                    server.starttls()
                    server.ehlo()
                if self.username:
                    server.login(self.username, self.password)
                server.send_message(msg)
            return DeliveryResult(
                ok=True,
                provider_message_id=f"smtp-{uuid.uuid4().hex[:12]}",
            )
        except (smtplib.SMTPException, OSError) as exc:
            return DeliveryResult(
                ok=False, error=f"smtp error: {redact_secrets(str(exc))}"[:500]
            )


def get_sms_provider() -> SmsProvider:
    settings = get_settings()
    provider = settings.SMS_PROVIDER.lower()
    if settings.ENV == "development" or provider == "console":
        return ConsoleSmsProvider()
    if provider == "http":
        return HttpSmsProvider(url=settings.SMS_WEBHOOK_URL, api_key=settings.SMS_API_KEY)
    raise ValueError(f"Unsupported SMS_PROVIDER: {provider}")


def get_whatsapp_provider() -> WhatsAppProvider:
    settings = get_settings()
    provider = settings.WHATSAPP_PROVIDER.lower()
    if settings.ENV == "development" or provider == "console":
        return ConsoleWhatsAppProvider()
    if provider == "http":
        return HttpWhatsAppProvider(
            url=settings.WHATSAPP_WEBHOOK_URL, api_key=settings.WHATSAPP_API_KEY
        )
    raise ValueError(f"Unsupported WHATSAPP_PROVIDER: {provider}")


def get_email_provider() -> EmailProvider:
    settings = get_settings()
    provider = settings.EMAIL_PROVIDER.lower()
    if provider == "smtp" and settings.SMTP_HOST:
        sender = (
            settings.SMTP_USERNAME
            if settings.EMAIL_FROM == "alerts@resqtag.example" and settings.SMTP_USERNAME
            else settings.EMAIL_FROM
        )
        return SmtpEmailProvider(
            host=settings.SMTP_HOST,
            port=settings.SMTP_PORT,
            username=settings.SMTP_USERNAME,
            password=settings.SMTP_PASSWORD,
            email_from=sender,
            use_tls=settings.SMTP_USE_TLS,
            use_ssl=settings.SMTP_USE_SSL,
        )
    if settings.ENV == "development" or provider == "console":
        return ConsoleEmailProvider()
    if provider == "http":
        return HttpEmailProvider(
            url=settings.EMAIL_WEBHOOK_URL,
            api_key=settings.EMAIL_API_KEY,
            email_from=settings.EMAIL_FROM,
        )
    raise ValueError(f"Unsupported EMAIL_PROVIDER: {provider}")


def format_scan_alert_message(
    *,
    display_first_name: str | None,
    raw_alert_token: str,
    shared_lat: float | None = None,
    shared_lng: float | None = None,
) -> tuple[str, str]:
    """Build privacy-safe (subject, body) for scan alerts.

    Strict privacy: NEVER include blood group, allergies, medications, or raw IP addresses—
    only display name (or 'Emergency Tag Holder'), approximate location link if shared, and
    the /a/{alert_token} URL.
    """
    settings = get_settings()
    holder_name = (display_first_name or "").strip() or "Emergency Tag Holder"
    alert_url = f"{settings.PUBLIC_BASE_URL}/a/{raw_alert_token}"

    location_clause = ""
    if shared_lat is not None and shared_lng is not None:
        location_clause = f" Location: https://maps.google.com/?q={shared_lat:.4f},{shared_lng:.4f}"

    subject = f"Emergency Alert: {holder_name}'s tag was scanned"
    body = (
        f"ALERT: {holder_name}'s emergency tag was scanned.{location_clause} "
        f"Details & updates: {alert_url}"
    )
    return subject, body


def send_scan_alert(
    channel: str,
    *,
    recipient: str,
    display_first_name: str | None,
    raw_alert_token: str,
    shared_lat: float | None = None,
    shared_lng: float | None = None,
) -> DeliveryResult:
    """Send a privacy-safe emergency scan alert via sms, whatsapp, or email."""
    subject, body = format_scan_alert_message(
        display_first_name=display_first_name,
        raw_alert_token=raw_alert_token,
        shared_lat=shared_lat,
        shared_lng=shared_lng,
    )
    settings = get_settings()
    if settings.ALERTS_KILL_SWITCH:
        logger.warning("Global alerts kill switch enabled; blocking scan alert (%s)", channel)
        return DeliveryResult(ok=False, error="All emergency alerts disabled by global kill switch")
    normalized = channel.lower()
    if normalized == "sms":
        if settings.SMS_KILL_SWITCH:
            logger.warning("Global SMS kill switch enabled; blocking scan alert SMS")
            return DeliveryResult(ok=False, error="SMS delivery disabled by global kill switch")
        return get_sms_provider().send_sms(to_phone=recipient, body=body)
    if normalized == "whatsapp":
        if settings.WHATSAPP_KILL_SWITCH:
            logger.warning("Global WhatsApp kill switch enabled; blocking scan alert WhatsApp")
            return DeliveryResult(
                ok=False, error="WhatsApp delivery disabled by global kill switch"
            )
        return get_whatsapp_provider().send_whatsapp(to_phone=recipient, body=body)
    if normalized == "email":
        return get_email_provider().send_email(to_email=recipient, subject=subject, body=body)
    return DeliveryResult(ok=False, error=f"Unsupported alert channel: {channel}")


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


def send_security_notification_email(
    *,
    to_email: str,
    subject: str,
    summary: str,
    revoke_all_token: str,
    details: str | None = None,
) -> DeliveryResult:
    """Send a security alert email to the account owner with a 'This was not me' link."""
    settings = get_settings()
    revoke_url = f"{settings.PUBLIC_BASE_URL}/api/auth/security/revoke-all?token={revoke_all_token}"
    detail_line = f"\nDetails: {details}\n" if details else "\n"
    body = (
        f"{summary}\n"
        f"{detail_line}\n"
        f"If you recognize this activity, no action is needed.\n"
        f"This was not me (sign out all active sessions immediately):\n"
        f"{revoke_url}\n"
    )
    return get_email_provider().send_email(
        to_email=to_email,
        subject=f"{settings.APP_NAME} security alert: {subject}",
        body=body,
    )


def notify_owner_security_event(
    *,
    user_id: Any,
    to_email: str,
    subject: str,
    summary: str,
    details: str | None = None,
) -> None:
    """Send an owner security notification email containing a 'This was not me' link."""
    try:
        revoke_token = sign_payload(
            {"purpose": "security_revoke_all", "user_id": str(user_id)},
            expires_in_seconds=7 * 86400,
        )
        result = send_security_notification_email(
            to_email=to_email,
            subject=subject,
            summary=summary,
            revoke_all_token=revoke_token,
            details=details,
        )
        if not result.ok:
            logger.error(
                "Security email delivery failed for %s: %s",
                redact_secrets(to_email),
                redact_secrets(result.error or ""),
            )
    except Exception:
        logger.exception("Unexpected error sending security email to %s", redact_secrets(to_email))


def send_ops_alarm_email(*, subject: str, body: str) -> list[DeliveryResult]:
    """Send an operational alarm email to OPS_ALERT_EMAIL or ADMIN_EMAILS if configured."""
    settings = get_settings()
    recipients: list[str] = []
    if settings.OPS_ALERT_EMAIL.strip():
        recipients.append(settings.OPS_ALERT_EMAIL.strip().lower())
    for admin_email in sorted(settings.admin_email_set):
        if admin_email not in recipients:
            recipients.append(admin_email)
    provider = get_email_provider()
    return [provider.send_email(to_email=r, subject=subject, body=body) for r in recipients]


def send_alert_delivery_failure_notice(
    *,
    to_email: str,
    holder_name: str,
    contact_name: str,
    channel: str,
    reason: str,
) -> DeliveryResult:
    """Notify the tag owner when an emergency alert permanently fails after max retries."""
    settings = get_settings()
    safe_reason = redact_secrets(reason)
    subject = (
        f"{settings.APP_NAME}: Emergency {channel.upper()} alert delivery failed "
        f"for {holder_name}"
    )
    body = (
        f"An emergency {channel.upper()} alert to {contact_name} for {holder_name} "
        f"permanently failed after retries were exhausted.\n\n"
        f"Reason: {safe_reason}\n"
        f"Please verify your emergency contact's phone number/email and channels in "
        f"{settings.FRONTEND_URL}/dashboard.\n"
    )
    return get_email_provider().send_email(to_email=to_email, subject=subject, body=body)
