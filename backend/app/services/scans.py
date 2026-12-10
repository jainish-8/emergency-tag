"""Scan handling: classify, rate-limit and queue alerts (outbox pattern)."""
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    DEFAULT_ALERT_CHANNELS,
    Alert,
    EmergencyContact,
    Profile,
    ScanEvent,
    Tag,
    new_id,
    utcnow,
)
from app.security import generate_random_token, hash_ip, hash_token

# Precise markers on purpose: a loose "bot" match could wrongly drop a real person's scan.
BOT_MARKERS = (
    "googlebot", "bingbot", "yandexbot", "baiduspider", "duckduckbot", "applebot",
    "facebookexternalhit", "facebot", "twitterbot", "slackbot", "telegrambot",
    "discordbot", "linkedinbot", "whatsapp", "skypeuripreview", "embedly",
    "pinterest", "curl/", "wget/", "python-requests", "python-httpx",
    "go-http-client", "headlesschrome", "lighthouse", "uptimerobot", "pingdom",
    "statuscake", "betteruptime",
)


def resolve_contact_channels(contact: EmergencyContact) -> list[str]:
    """Return the contact's enabled alert channels filtered by reachable endpoints."""
    raw = contact.alert_channels if contact.alert_channels else DEFAULT_ALERT_CHANNELS
    resolved: list[str] = []
    for channel in raw:
        normalized = str(channel).strip().lower()
        if normalized in ("sms", "whatsapp") and contact.phone and normalized not in resolved:
            resolved.append(normalized)
        elif normalized == "email" and contact.email and normalized not in resolved:
            resolved.append(normalized)
    return resolved


def classify_ua(user_agent: str | None) -> str:
    ua = (user_agent or "").strip().lower()
    if not ua:
        return "bot"
    return "bot" if any(m in ua for m in BOT_MARKERS) else "browser"


def record_scan(
    db: Session,
    tag: Tag,
    *,
    user_agent: str | None,
    ip: str | None,
    lat: float | None = None,
    lng: float | None = None,
    is_test: bool = False,
    now: datetime | None = None,
) -> ScanEvent:
    """Store the scan and, if allowed, queue one alert per contact and channel.

    Scan + alerts are written in ONE transaction, so an alert is never lost if the
    process dies right after the scan. A separate worker sends them.

    Locks the Tag row (SELECT ... FOR UPDATE on PostgreSQL) at the start so
    concurrent scans cannot both pass the cooldown check.
    """
    s = get_settings()
    now = now or utcnow()
    ua_class = classify_ua(user_agent)

    # Lock the tag row to serialize cooldown & daily-cap checks on PostgreSQL
    db.execute(select(Tag.id).where(Tag.id == tag.id).with_for_update())

    ev = ScanEvent(
        id=new_id(), tag_id=tag.id, scanned_at=now, is_bot=(ua_class == "bot"), is_test=is_test,
        ua_class=ua_class, ip_hash=hash_ip(ip, now.strftime("%Y-%m-%d")),
        shared_lat=lat, shared_lng=lng,
    )
    db.add(ev)

    if ev.is_bot:
        ev.suppressed_reason = "bot"
    elif is_test:
        ev.suppressed_reason = "test"
    else:
        cooldown_seconds = (
            tag.cooldown_seconds
            if tag.cooldown_seconds is not None
            else s.alert_cooldown_seconds
        )
        daily_alert_cap = (
            tag.daily_alert_cap if tag.daily_alert_cap is not None else s.daily_alert_cap
        )
        base = (ScanEvent.tag_id == tag.id, ScanEvent.alerts_queued.is_(True))
        in_cooldown = db.scalar(
            select(func.count()).select_from(ScanEvent).where(
                *base, ScanEvent.scanned_at >= now - timedelta(seconds=cooldown_seconds)
            )
        )
        today = db.scalar(
            select(func.count())
            .select_from(ScanEvent)
            .where(*base, ScanEvent.scanned_at >= now - timedelta(hours=24))
        )
        account_today = db.scalar(
            select(func.count())
            .select_from(ScanEvent)
            .join(Tag, ScanEvent.tag_id == Tag.id)
            .join(Profile, Tag.profile_id == Profile.id)
            .where(
                Profile.user_id == tag.profile.user_id,
                ScanEvent.alerts_queued.is_(True),
                ScanEvent.scanned_at >= now - timedelta(hours=24),
            )
        )
        if in_cooldown:
            ev.suppressed_reason = "cooldown"
        elif today >= daily_alert_cap:
            ev.suppressed_reason = "daily_cap"
        elif (account_today or 0) >= s.DAILY_ACCOUNT_ALERT_CAP:
            ev.suppressed_reason = "account_daily_cap"
        else:
            contacts = [
                c for c in tag.profile.contacts
                if not c.opted_out and (c.verified_at or not s.alert_only_verified)
            ]
            pending_targets: list[tuple] = []
            for c in contacts:
                for channel in resolve_contact_channels(c):
                    pending_targets.append((c.id, channel))
            if pending_targets:
                raw_alert_token = generate_random_token(24)
                ev.alert_token_hash = hash_token(raw_alert_token)
                ev.alert_token_expires_at = now + timedelta(hours=24)
                alert_context = {
                    "raw_alert_token": raw_alert_token,
                    "tag_label": tag.label,
                    "first_name": tag.profile.display_first_name,
                }
                alerts = [
                    Alert(
                        scan_event_id=ev.id,
                        contact_id=contact_id,
                        channel=channel,
                        payload=dict(alert_context),
                        next_attempt_at=now,
                        created_at=now,
                    )
                    for contact_id, channel in pending_targets
                ]
                ev.alerts_queued = True
                db.add_all(alerts)
            else:
                ev.suppressed_reason = "no_contacts"

    db.commit()
    return ev
