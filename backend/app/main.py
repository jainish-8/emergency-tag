import logging
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api import account, auth, contacts, profiles, public, scans, tags
from app.config import get_settings
from app.db import check_db_health, get_db
from app.redaction import configure_redacting_logging, redact_secrets

MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
DEFAULT_REACT_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' data: blob:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)


def _extract_origin(url: str | None) -> str | None:
    if not url:
        return None
    parsed = urlparse(url.strip())
    if not parsed.scheme or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def create_app() -> FastAPI:
    settings = get_settings()
    if settings.ENV == "development":
        resq_logger = logging.getLogger("resq")
        resq_logger.setLevel(logging.INFO)
        if not resq_logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter("%(levelname)s: %(name)s: %(message)s"))
            resq_logger.addHandler(handler)
    configure_redacting_logging()
    app_logger = logging.getLogger("resq.app")
    allowed_origins = {
        origin
        for origin in (
            _extract_origin(settings.PUBLIC_BASE_URL),
            _extract_origin(settings.FRONTEND_URL),
        )
        if origin is not None
    }

    app = FastAPI(
        title=settings.APP_NAME,
        version="1.0.0",
        docs_url="/docs" if settings.ENV != "production" else None,
        redoc_url=None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.FRONTEND_URL],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def csrf_origin_and_security_headers(request: Request, call_next):
        is_public_unauthenticated_path = request.url.path.startswith(("/t/", "/a/"))
        if request.method in MUTATING_METHODS and not is_public_unauthenticated_path:
            origin = request.headers.get("origin")
            if origin is not None:
                normalized = _extract_origin(origin)
                if normalized is None or normalized not in allowed_origins:
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "Cross-origin request rejected"},
                    )
            elif settings.SESSION_COOKIE_NAME in request.cookies:
                referer_origin = _extract_origin(request.headers.get("referer"))
                if referer_origin is None or referer_origin not in allowed_origins:
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "Missing or invalid Origin/Referer header"},
                    )

        try:
            response: Response = await call_next(request)
        except Exception as exc:
            app_logger.error(
                "Unhandled error on %s %s: %s",
                request.method,
                redact_secrets(request.url.path),
                redact_secrets(str(exc)),
            )
            raise

        is_scan_page = request.url.path.startswith("/t/") and not request.url.path.endswith(
            ("/scan", "/p.gif")
        )
        permissions_policy = (
            "geolocation=(self), camera=(), microphone=(), payment=()"
            if is_scan_page
            else "geolocation=(), camera=(), microphone=(), payment=()"
        )

        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
        response.headers.setdefault("Content-Security-Policy", DEFAULT_REACT_CSP)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", permissions_policy)
        if request.url.path.startswith(("/t/", "/a/", "/c/")):
            response.headers.setdefault("X-Robots-Tag", "noindex")
        return response

    @app.get("/health", tags=["ops"])
    def health(db: Session = Depends(get_db)) -> dict[str, str]:
        check_db_health(db)
        return {"status": "ok"}

    app.include_router(auth.router)
    app.include_router(profiles.router)
    app.include_router(contacts.router)
    app.include_router(tags.router)
    app.include_router(scans.router)
    app.include_router(account.router)
    app.include_router(public.router)

    return app


app = create_app()
