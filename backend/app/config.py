from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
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

    # Secrets — override all three in staging/production
    SECRET_KEY: str = "dev-only-change-me-32-bytes-minimum-secret-key"
    # 32-byte URL-safe base64 key for Fernet
    DATA_ENCRYPTION_KEY: str = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
    HASH_SALT: str = "dev-only-change-me-hash-salt"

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
    EMAIL_PROVIDER: str = "console"
    EMAIL_FROM: str = "alerts@resqtag.example"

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

    # Comma-separated admin emails
    ADMIN_EMAILS: str = ""

    @field_validator("PUBLIC_BASE_URL", "FRONTEND_URL")
    @classmethod
    def strip_trailing_slash(cls, v: str) -> str:
        return v.rstrip("/")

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
