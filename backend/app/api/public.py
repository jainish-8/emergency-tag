import secrets
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload

from app.db import get_db
from app.deps import get_client_ip, get_optional_user
from app.i18n import STRINGS, get_translator
from app.models import Profile, ScanEvent, Tag, User
from app.security import hash_token
from app.services.public_view import _clean_phone, build_public_view
from app.services.scans import record_scan

router = APIRouter(tags=["public"])

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
IST_ZONE = ZoneInfo("Asia/Kolkata")

# 1x1 transparent GIF for no-JS scan tracking fallback
TRANSPARENT_GIF = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!"
    b"\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01"
    b"\x00\x00\x02\x02D\x01\x00;"
)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _format_ist_utc(dt: datetime) -> tuple[str, str]:
    utc_dt = _as_utc(dt)
    ist_dt = utc_dt.astimezone(IST_ZONE)
    return (
        ist_dt.strftime("%d %b %Y, %I:%M %p IST"),
        utc_dt.strftime("%d %b %Y, %H:%M UTC"),
    )


def _apply_public_headers(response: Response, nonce: str) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"
    response.headers["Content-Security-Policy"] = (
        f"default-src 'none'; style-src 'nonce-{nonce}'; "
        f"script-src 'nonce-{nonce}'; img-src 'self'; connect-src 'self'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )


def _apply_family_alert_headers(response: Response, nonce: str) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        f"default-src 'none'; style-src 'nonce-{nonce}'; "
        "img-src 'self' data:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    )


def _get_active_tag(db: Session, raw_token: str) -> Tag | None:
    token_digest = hash_token(raw_token)
    return db.scalar(
        select(Tag)
        .options(joinedload(Tag.profile).joinedload(Profile.contacts))
        .where(Tag.token_hash == token_digest, Tag.status == "active")
    )


def _get_valid_alert_scan(db: Session, raw_alert_token: str) -> ScanEvent | None:
    token_digest = hash_token(raw_alert_token)
    scan = db.scalar(
        select(ScanEvent)
        .options(
            joinedload(ScanEvent.tag)
            .joinedload(Tag.profile)
            .joinedload(Profile.contacts)
        )
        .where(ScanEvent.alert_token_hash == token_digest)
    )
    if scan is None or scan.alert_token_expires_at is None:
        return None
    if _as_utc(scan.alert_token_expires_at) <= datetime.now(UTC):
        return None
    return scan


@router.get("/t/{token}", response_class=HTMLResponse)
def view_emergency_tag(
    token: str,
    request: Request,
    lang: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    nonce = secrets.token_urlsafe(16)
    tag = _get_active_tag(db, token)
    chosen_lang = lang or (tag.profile.language if tag is not None else "en")
    t = get_translator(chosen_lang)

    if tag is None:
        resp = templates.TemplateResponse(
            request=request,
            name="inactive.html",
            context={"lang": chosen_lang, "t": t, "nonce": nonce},
            status_code=404,
        )
        _apply_public_headers(resp, nonce)
        return resp

    view = build_public_view(tag.profile)
    resp = templates.TemplateResponse(
        request=request,
        name="emergency.html",
        context={
            "lang": chosen_lang,
            "t": t,
            "v": view,
            "nonce": nonce,
            "all_keys": set(STRINGS["en"].keys()),
            "scan_url": f"/t/{token}/scan",
            "pixel_url": f"/t/{token}/p.gif",
        },
        status_code=200,
    )
    _apply_public_headers(resp, nonce)
    return resp


@router.post("/t/{token}/scan", status_code=204)
def scan_beacon(
    token: str,
    request: Request,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    tag = _get_active_tag(db, token)
    if tag is not None:
        is_owner = current_user is not None and tag.profile.user_id == current_user.id
        record_scan(
            db,
            tag,
            user_agent=request.headers.get("user-agent"),
            ip=get_client_ip(request),
            is_test=is_owner,
        )
    return Response(status_code=204)


@router.get("/t/{token}/p.gif")
def scan_pixel(
    token: str,
    request: Request,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Response:
    tag = _get_active_tag(db, token)
    if tag is not None:
        is_owner = current_user is not None and tag.profile.user_id == current_user.id
        record_scan(
            db,
            tag,
            user_agent=request.headers.get("user-agent"),
            ip=get_client_ip(request),
            is_test=is_owner,
        )
    return Response(
        content=TRANSPARENT_GIF,
        media_type="image/gif",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/a/{alert_token}", response_class=HTMLResponse)
def view_family_alert(
    alert_token: str,
    request: Request,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    nonce = secrets.token_urlsafe(16)
    scan = _get_valid_alert_scan(db, alert_token)
    if scan is None:
        t = get_translator("en")
        resp = templates.TemplateResponse(
            request=request,
            name="inactive.html",
            context={"lang": "en", "t": t, "nonce": nonce},
            status_code=404,
        )
        _apply_family_alert_headers(resp, nonce)
        return resp

    profile = scan.tag.profile
    view = build_public_view(profile)
    scan_ist, scan_utc = _format_ist_utc(scan.scanned_at)
    ack_ist, ack_utc = (
        _format_ist_utc(scan.acknowledged_at) if scan.acknowledged_at is not None else (None, None)
    )
    map_url = (
        f"https://maps.google.com/?q={scan.shared_lat:.4f},{scan.shared_lng:.4f}"
        if scan.shared_lat is not None and scan.shared_lng is not None
        else None
    )
    family_contacts = [
        {
            "name": c.name,
            "relation": c.relation,
            "phone": _clean_phone(c.phone),
            "email": c.email,
        }
        for c in profile.contacts
        if not c.opted_out
    ]

    resp = templates.TemplateResponse(
        request=request,
        name="family_alert.html",
        context={
            "v": view,
            "holder_name": profile.display_first_name,
            "t": get_translator("en"),
            "all_keys": set(STRINGS["en"].keys()),
            "nonce": nonce,
            "alert_token": alert_token,
            "tag_label": scan.tag.label,
            "scan_ist": scan_ist,
            "scan_utc": scan_utc,
            "acknowledged_at": scan.acknowledged_at,
            "ack_ist": ack_ist,
            "ack_utc": ack_utc,
            "map_url": map_url,
            "family_contacts": family_contacts,
        },
        status_code=200,
    )
    _apply_family_alert_headers(resp, nonce)
    return resp


@router.post("/a/{alert_token}/ack")
def acknowledge_family_alert(
    alert_token: str,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    scan = _get_valid_alert_scan(db, alert_token)
    if scan is None:
        nonce = secrets.token_urlsafe(16)
        resp = templates.TemplateResponse(
            request=request,
            name="inactive.html",
            context={"lang": "en", "t": get_translator("en"), "nonce": nonce},
            status_code=404,
        )
        _apply_family_alert_headers(resp, nonce)
        return resp

    now = datetime.now(UTC)
    db.execute(
        update(ScanEvent)
        .where(ScanEvent.id == scan.id, ScanEvent.acknowledged_at.is_(None))
        .values(acknowledged_at=now),
        execution_options={"synchronize_session": False},
    )
    db.commit()
    return RedirectResponse(url=f"/a/{alert_token}", status_code=303)
