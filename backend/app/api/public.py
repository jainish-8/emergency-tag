import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.db import get_db
from app.deps import get_client_ip, get_optional_user
from app.i18n import STRINGS, get_translator
from app.models import Profile, Tag, User
from app.security import hash_token
from app.services.public_view import build_public_view
from app.services.scans import record_scan

router = APIRouter(tags=["public"])

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# 1x1 transparent GIF for no-JS scan tracking fallback
TRANSPARENT_GIF = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!"
    b"\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01"
    b"\x00\x00\x02\x02D\x01\x00;"
)


def _apply_public_headers(response: Response, nonce: str) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"
    response.headers["Content-Security-Policy"] = (
        f"default-src 'none'; style-src 'nonce-{nonce}'; "
        f"script-src 'nonce-{nonce}'; img-src 'self'; connect-src 'self'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )


def _get_active_tag(db: Session, raw_token: str) -> Tag | None:
    token_digest = hash_token(raw_token)
    return db.scalar(
        select(Tag)
        .options(joinedload(Tag.profile).joinedload(Profile.contacts))
        .where(Tag.token_hash == token_digest, Tag.status == "active")
    )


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
