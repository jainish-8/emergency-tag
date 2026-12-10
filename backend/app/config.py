from functools import lru_cache
from pathlib import Path
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"

_DEV_SECRET_KEY = "dev-only-change-me-32-bytes-minimum-secret-key"
_DEV_DATA_ENCRYPTION_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
_DEV_HASH_SALT = "dev-only-change-me-hash-salt"


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=(_BACKEND_ENV_FILE, ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Emergency Tag"
    ENV: Literal["development", "staging", "production", "test"] = "development"
    DEBUG: bool = False
    PUBLIC_BASE_URL: str = Field(
        default="http://localhost:8000",
        validation_alias=AliasChoices("PUBLIC_BASE_URL", "BASE_URL"),
    )
    FRONTEND_URL: str = "http://localhost:5173"

    DATABASE_URL: str = (
        "postgresql+psycopg://resq:resq_dev_password@localhost:5432/resq_tag"
    )

    # Secrets — override all three in staging/production.
    # NEVER rotate SECRET_KEY or HASH_SALT once tags or user sessions exist:
    # rotating SECRET_KEY breaks all printed QR stickers, and rotating HASH_SALT
    # invalidates all stored token/session/IP hashes.
    SECRET_KEY: str = _DEV_SECRET_KEY
    # 32-byte URL-safe base64 key (or comma-separated list for MultiFernet rotation:
    # first key encrypts, all keys decrypt)
    DATA_ENCRYPTION_KEY: str = _DEV_DATA_ENCRYPTION_KEY
    DATA_ENCRYPTION_KEYS: str = ""
    HASH_SALT: str = _DEV_HASH_SALT

    # Auth & sessions
    SESSION_COOKIE_NAME: str = "resq_session"
    OAUTH_STATE_COOKIE_NAME: str = "resq_oauth_state"
    SESSION_TTL_DAYS: int = 30
    MAGIC_LINK_TTL_MINUTES: int = 10
    MAGIC_LINK_MAX_ATTEMPTS: int = 5
    MAGIC_LINK_PER_EMAIL_PER_HOUR: int = 5
    MAGIC_LINK_PER_IP_PER_HOUR: int = 20
    COOKIE_SECURE: bool = False
    TRUST_PROXY_HEADERS: bool = False

    # Google OAuth
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/api/auth/google/callback"

    # Notification providers
    SMS_PROVIDER: str = "console"
    SMS_WEBHOOK_URL: str = ""
    SMS_API_KEY: str = ""
    WHATSAPP_PROVIDER: str = "console"
    WHATSAPP_WEBHOOK_URL: str = ""
    WHATSAPP_API_KEY: str = ""
    EMAIL_PROVIDER: str = "console"
    EMAIL_WEBHOOK_URL: str = ""
    EMAIL_API_KEY: str = ""
    EMAIL_FROM: str = "alerts@resqtag.example"
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_USE_TLS: bool = True
    SMTP_USE_SSL: bool = False

    # Rate limits & caps
    alert_cooldown_seconds: int = Field(
        default=600,
        validation_alias=AliasChoices("ALERT_COOLDOWN_SECONDS", "alert_cooldown_seconds"),
    )
    daily_alert_cap: int = Field(
        default=10,
        validation_alias=AliasChoices("DAILY_ALERT_CAP", "daily_alert_cap"),
    )
    alert_only_verified: bool = Field(
        default=False,
        validation_alias=AliasChoices("ALERT_ONLY_VERIFIED", "alert_only_verified"),
    )
    MONTHLY_SMS_CAP: int = 1000
    DAILY_ACCOUNT_ALERT_CAP: int = 50
    SMS_KILL_SWITCH: bool = False
    WHATSAPP_KILL_SWITCH: bool = False
    ALERTS_KILL_SWITCH: bool = False
    SMS_COST_PER_MESSAGE: float = 0.25
    DAILY_SMS_SPEND_CAP: float = 250.0
    SMS_SPEND_ALARM_THRESHOLD: float = 0.8
    ALERT_RETRY_JITTER_RATIO: float = 0.2
    WORKER_HEARTBEAT_MAX_AGE_SECONDS: int = 120
    ALERT_BACKLOG_MAX_AGE_SECONDS: int = 60
    ALERT_BACKLOG_MAX_COUNT: int = 50
    OPS_ALERT_EMAIL: str = ""

    # Comma-separated admin emails
    ADMIN_EMAILS: str = ""

    @property
    def encryption_keys(self) -> list[str]:
        raw = self.DATA_ENCRYPTION_KEYS.strip() or self.DATA_ENCRYPTION_KEY.strip()
        return [item.strip() for item in raw.split(",") if item.strip()]

    @field_validator("PUBLIC_BASE_URL", "FRONTEND_URL")
    @classmethod
    def strip_trailing_slash(cls, v: str) -> str:
        return v.rstrip("/")

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        if self.ENV in ("production", "staging"):
            if (
                not self.SECRET_KEY
                or self.SECRET_KEY == _DEV_SECRET_KEY
                or len(self.SECRET_KEY) < 32
            ):
                raise ValueError(
                    "SECRET_KEY must be set to a unique >=32-char value in staging/production"
                )
            if not self.HASH_SALT or self.HASH_SALT == _DEV_HASH_SALT or len(self.HASH_SALT) < 16:
                raise ValueError(
                    "HASH_SALT must be set to a unique >=16-char value in staging/production"
                )
            keys = self.encryption_keys
            if not keys or any(k == _DEV_DATA_ENCRYPTION_KEY for k in keys):
                raise ValueError(
                    "DATA_ENCRYPTION_KEY must be set to unique Fernet key(s) in staging/production"
                )
            for key in keys:
                try:
                    Fernet(key.encode("utf-8"))
                except Exception as exc:
                    raise ValueError("DATA_ENCRYPTION_KEY must contain valid Fernet keys") from exc
        return self

    @property
    def base_url(self) -> str:
        return self.PUBLIC_BASE_URL

    @property
    def admin_email_set(self) -> set[str]:
        return {
            item.strip().lower()
            for item in self.ADMIN_EMAILS.split(",")
            if item.strip()
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
