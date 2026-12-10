import logging
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Request, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic.json_schema import models_json_schema
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import account, auth, contacts, profiles, public, scans, tags
from app.config import get_settings
from app.db import check_db_readiness, get_db
from app.errors import AppError, ErrorCode, infer_error_code
from app.redaction import configure_redacting_logging, redact_secrets
from app.schemas import ErrorResponse, ReadyResponse, WorkerHealthResponse
from app.workers.alert_worker import check_worker_health_and_backlog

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
                        content={
                            "error_code": ErrorCode.CSRF_ORIGIN_REJECTED,
                            "detail": "Cross-origin request rejected",
                        },
                    )
            elif settings.SESSION_COOKIE_NAME in request.cookies:
                referer_origin = _extract_origin(request.headers.get("referer"))
                if referer_origin is None or referer_origin not in allowed_origins:
                    return JSONResponse(
                        status_code=403,
                        content={
                            "error_code": ErrorCode.CSRF_ORIGIN_REJECTED,
                            "detail": "Missing or invalid Origin/Referer header",
                        },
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

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error_code": exc.error_code, "detail": exc.detail},
            headers=exc.headers,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        _request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error_code": infer_error_code(exc.status_code),
                "detail": exc.detail,
            },
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error_code": ErrorCode.VALIDATION_ERROR,
                "detail": jsonable_encoder(exc.errors()),
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        app_logger.error(
            "Unhandled exception on %s %s: %s",
            request.method,
            redact_secrets(request.url.path),
            redact_secrets(str(exc)),
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error_code": ErrorCode.INTERNAL_ERROR,
                "detail": "Internal server error",
            },
        )

    @app.get("/health", tags=["ops"])
    def health() -> dict[str, str]:
        """Liveness check: confirms the API process is up and handling HTTP requests."""
        return {"status": "ok"}

    @app.get(
        "/ready",
        tags=["ops"],
        response_model=ReadyResponse,
        responses={503: {"model": ErrorResponse}},
    )
    def ready(db: Session = Depends(get_db)):
        """Readiness check: confirms database connectivity and schema/Alembic head."""
        try:
            checks = check_db_readiness(db)
        except Exception as exc:
            app_logger.error("Readiness check failed: %s", redact_secrets(str(exc)))
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "error_code": ErrorCode.SERVICE_UNAVAILABLE,
                    "status": "not_ready",
                    "detail": "Database or migrations are not ready",
                    "checks": {"database": "error"},
                },
            )
        return ReadyResponse(status="ready", checks=checks)

    @app.get(
        "/health/worker",
        tags=["ops"],
        response_model=WorkerHealthResponse,
        responses={503: {"model": ErrorResponse}},
    )
    def worker_health(db: Session = Depends(get_db)):
        """Worker liveness & backlog check: returns 503 if heartbeat is stale or backlog grows."""
        report = check_worker_health_and_backlog(db)
        if not report["healthy"]:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "error_code": ErrorCode.SERVICE_UNAVAILABLE,
                    "status": "degraded",
                    "detail": "Alert worker heartbeat stale or backlog threshold exceeded",
                    "worker_alive": report["worker_alive"],
                    "heartbeat_age_seconds": report["heartbeat_age_seconds"],
                    "pending_count": report["pending_count"],
                    "oldest_pending_age_seconds": report["oldest_pending_age_seconds"],
                },
            )
        return WorkerHealthResponse(
            status="ok",
            worker_alive=report["worker_alive"],
            heartbeat_age_seconds=report["heartbeat_age_seconds"],
            pending_count=report["pending_count"],
            oldest_pending_age_seconds=report["oldest_pending_age_seconds"],
        )

    app.include_router(auth.router)
    app.include_router(profiles.router)
    app.include_router(contacts.router)
    app.include_router(tags.router)
    app.include_router(scans.router)
    app.include_router(account.router)
    app.include_router(public.router)

    original_openapi = app.openapi

    def custom_openapi():
        if app.openapi_schema is not None:
            return app.openapi_schema
        schema = original_openapi()
        components = schema.setdefault("components", {})
        schemas = components.setdefault("schemas", {})
        _, defs = models_json_schema(
            [(ErrorResponse, "validation")],
            ref_template="#/components/schemas/{model}",
        )
        for name, model_schema in defs.get("$defs", {}).items():
            schemas.setdefault(name, model_schema)
        app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = custom_openapi  # type: ignore[method-assign]
    return app


app = create_app()
