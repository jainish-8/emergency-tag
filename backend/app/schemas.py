import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.errors import ErrorCode
from app.models import (
    ALLOWED_ALERT_CHANNELS,
    ALLOWED_PUBLIC_FIELDS,
    DEFAULT_PUBLIC_FIELDS,
)

AgeBand = Literal["0-12", "13-17", "18-30", "31-45", "46-60", "60+", "20-29"]
BloodGroup = Literal["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-", "unknown"]
LanguageCode = Literal["en", "hi"]
AlertMode = Literal["instant", "owner_first"]
AlertChannel = Literal["sms", "whatsapp", "email"]
TagType = Literal["helmet", "phone", "wallet", "bag"]
TagStatus = Literal["active", "paused", "revoked"]

CRITICAL_FLAG_OPTIONS: tuple[str, ...] = (
    "diabetic",
    "epilepsy",
    "heart_condition",
    "asthma",
    "blood_thinners",
    "pacemaker",
    "pregnancy",
    "kidney_disease",
    "severe_allergy",
)

ALLERGY_OPTIONS: tuple[str, ...] = (
    "penicillin",
    "sulfa",
    "aspirin_nsaid",
    "latex",
    "peanuts_nuts",
    "shellfish",
    "dairy",
    "bee_sting",
    "contrast_dye",
)

CONDITION_OPTIONS: tuple[str, ...] = (
    "hypertension",
    "diabetes_type_1",
    "diabetes_type_2",
    "epilepsy",
    "asthma",
    "coronary_artery_disease",
    "thyroid_disorder",
    "bleeding_disorder",
)

PHONE_RE = re.compile(r"^\+?[1-9]\d{7,14}$")


def normalize_phone(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"[\s\-()]+", "", value.strip())
    if not cleaned:
        return None
    if re.fullmatch(r"[6-9]\d{9}", cleaned):
        cleaned = f"+91{cleaned}"
    if not PHONE_RE.fullmatch(cleaned):
        raise ValueError("Phone number must be valid E.164 or 10-digit Indian mobile number")
    return cleaned


def _coerce_str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    raise ValueError("Expected a list of strings")


def _coerce_public_fields(value: Any) -> list[str]:
    if value is None:
        return list(DEFAULT_PUBLIC_FIELDS)
    if isinstance(value, dict):
        selected = [k for k, enabled in value.items() if enabled and k in ALLOWED_PUBLIC_FIELDS]
        return selected
    if isinstance(value, list):
        return [str(k) for k in value if str(k) in ALLOWED_PUBLIC_FIELDS]
    raise ValueError("public_fields must be a list of field names or a boolean map")


# --- Auth Schemas ---


class MagicLinkRequest(BaseModel):
    email: EmailStr


class MagicLinkResponse(BaseModel):
    message: str


class VerifyOtpRequest(BaseModel):
    email: EmailStr
    code: str = Field(min_length=6, max_length=6)


class UserResponse(BaseModel):
    id: uuid.UUID
    email: EmailStr
    name: str | None = None
    is_admin: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class ErrorResponse(BaseModel):
    error_code: ErrorCode
    detail: str | list[dict[str, Any]]


class ReadyResponse(BaseModel):
    status: str
    checks: dict[str, str]


class WorkerHealthResponse(BaseModel):
    status: str
    worker_alive: bool
    heartbeat_age_seconds: float | None = None
    pending_count: int
    oldest_pending_age_seconds: float | None = None


class SessionResponse(BaseModel):
    id: uuid.UUID
    device: str
    rough_location: str | None = None
    created_at: datetime
    last_active_at: datetime
    expires_at: datetime
    is_current: bool = False


# --- Profile & Medical Schemas ---


class MedicalDataPayload(BaseModel):
    critical_flags: list[str] = Field(default_factory=list, max_length=20)
    allergies: list[str] = Field(default_factory=list, max_length=20)
    conditions: list[str] = Field(default_factory=list, max_length=20)
    medicines: list[str] = Field(default_factory=list, max_length=20)
    organ_donor: bool = False
    preferred_hospital: str | None = Field(default=None, max_length=160)
    notes: str | None = Field(default=None, max_length=300)

    @field_validator("critical_flags", "allergies", "conditions", "medicines", mode="before")
    @classmethod
    def coerce_lists(cls, v: Any) -> list[str]:
        return _coerce_str_list(v)


class ProfileCreate(BaseModel):
    display_first_name: str = Field(min_length=1, max_length=80)
    age_band: AgeBand
    blood_group: BloodGroup = "unknown"
    language: LanguageCode = "en"
    alert_mode: AlertMode = "instant"
    medical_data: MedicalDataPayload = Field(default_factory=MedicalDataPayload)
    public_fields: list[str] = Field(default_factory=lambda: list(DEFAULT_PUBLIC_FIELDS))

    @field_validator("public_fields", mode="before")
    @classmethod
    def normalize_public_fields(cls, v: Any) -> list[str]:
        return _coerce_public_fields(v)


class ProfileUpdate(BaseModel):
    display_first_name: str | None = Field(default=None, min_length=1, max_length=80)
    age_band: AgeBand | None = None
    blood_group: BloodGroup | None = None
    language: LanguageCode | None = None
    alert_mode: AlertMode | None = None
    medical_data: MedicalDataPayload | None = None
    public_fields: list[str] | None = None

    @field_validator("public_fields", mode="before")
    @classmethod
    def normalize_public_fields(cls, v: Any) -> list[str] | None:
        if v is None:
            return None
        return _coerce_public_fields(v)


class ProfileResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    display_first_name: str
    age_band: str
    blood_group: str
    language: str
    alert_mode: str
    medical_data: MedicalDataPayload
    public_fields: list[str]
    last_verified_at: datetime
    created_at: datetime
    updated_at: datetime


# --- Emergency Contact Schemas ---


def normalize_alert_channels(channels: list[str] | None) -> list[str]:
    if not channels:
        return []
    seen: list[str] = []
    for ch in channels:
        normalized = str(ch).strip().lower()
        if normalized in ALLOWED_ALERT_CHANNELS and normalized not in seen:
            seen.append(normalized)
    return seen


def default_channels_for_endpoints(phone: str | None, email: str | None) -> list[str]:
    channels: list[str] = []
    if phone:
        channels.append("sms")
    if email:
        channels.append("email")
    return channels


class ContactCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    relation: str = Field(min_length=1, max_length=60)
    phone: str | None = Field(default=None, max_length=32)
    email: EmailStr | None = None
    priority: int = Field(default=1, ge=1, le=3)
    alert_channels: list[AlertChannel] | None = None
    show_number_on_page: bool = False

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str | None) -> str | None:
        return normalize_phone(v)

    @model_validator(mode="after")
    def require_phone_or_email_and_valid_channels(self) -> "ContactCreate":
        if not self.phone and not self.email:
            raise ValueError("At least one of phone or email is required")
        if self.alert_channels is None:
            self.alert_channels = default_channels_for_endpoints(self.phone, self.email)  # type: ignore[assignment]
            return self
        normalized = normalize_alert_channels(self.alert_channels)
        if not normalized:
            raise ValueError("Select at least one alert channel")
        if any(ch in ("sms", "whatsapp") for ch in normalized) and not self.phone:
            raise ValueError("Phone number is required for SMS or WhatsApp alerts")
        if "email" in normalized and not self.email:
            raise ValueError("Email address is required for Email alerts")
        self.alert_channels = normalized  # type: ignore[assignment]
        return self


class ContactUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    relation: str | None = Field(default=None, min_length=1, max_length=60)
    phone: str | None = Field(default=None, max_length=32)
    email: EmailStr | None = None
    priority: int | None = Field(default=None, ge=1, le=3)
    alert_channels: list[AlertChannel] | None = None
    show_number_on_page: bool | None = None

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str | None) -> str | None:
        return normalize_phone(v)

    @field_validator("alert_channels")
    @classmethod
    def validate_channels(cls, v: list[AlertChannel] | None) -> list[AlertChannel] | None:
        if v is None:
            return None
        normalized = normalize_alert_channels(v)
        if not normalized:
            raise ValueError("Select at least one alert channel")
        return normalized  # type: ignore[return-value]


class ContactResponse(BaseModel):
    id: uuid.UUID
    profile_id: uuid.UUID
    name: str
    relation: str
    phone: str | None
    email: str | None
    priority: int
    alert_channels: list[str]
    verified_at: datetime | None
    opted_out: bool
    opted_out_at: datetime | None
    show_number_on_page: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# --- Tag Schemas ---


class TagCreate(BaseModel):
    profile_id: uuid.UUID
    label: str = Field(min_length=1, max_length=100)
    tag_type: TagType = "helmet"
    cooldown_seconds: int | None = Field(default=None, ge=30, le=86400)
    daily_alert_cap: int | None = Field(default=None, ge=1, le=100)


class TagUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=100)
    tag_type: TagType | None = None
    status: TagStatus | None = None
    cooldown_seconds: int | None = Field(default=None, ge=30, le=86400)
    daily_alert_cap: int | None = Field(default=None, ge=1, le=100)


class TagResponse(BaseModel):
    id: uuid.UUID
    profile_id: uuid.UUID
    label: str
    tag_type: str
    token_version: int
    status: TagStatus
    cooldown_seconds: int
    daily_alert_cap: int
    public_url: str | None = None
    created_at: datetime


# --- Consent & Account Schemas ---


class ConsentCreate(BaseModel):
    consent_type: Literal["terms", "privacy", "medical_disclaimer", "minor_guardian"]
    version: str = Field(min_length=1, max_length=24)


class ConsentResponse(BaseModel):
    id: uuid.UUID
    consent_type: str
    version: str
    accepted_at: datetime

    model_config = {"from_attributes": True}


class AccountExportResponse(BaseModel):
    exported_at: datetime
    user: UserResponse
    profiles: list[ProfileResponse]
    contacts: list[ContactResponse]
    tags: list[TagResponse]
    consents: list[ConsentResponse]
    scan_events: list[dict[str, Any]]


# --- Scan History & Test Alert Schemas ---


class ScanAlertStatusItem(BaseModel):
    id: uuid.UUID
    contact_name: str
    channel: str
    status: str
    attempt_count: int
    sent_at: datetime | None
    last_error: str | None


class ScanHistoryItem(BaseModel):
    id: uuid.UUID
    tag_id: uuid.UUID
    tag_label: str
    profile_id: uuid.UUID
    profile_name: str
    scanned_at: datetime
    is_bot: bool
    is_test: bool
    alerts_queued: bool
    suppressed_reason: str | None
    acknowledged_at: datetime | None
    shared_lat: float | None
    shared_lng: float | None
    alerts: list[ScanAlertStatusItem]


class TestAlertRequest(BaseModel):
    profile_id: uuid.UUID


class TestAlertResponse(BaseModel):
    scan_event_id: uuid.UUID
    queued_count: int
    sent_count: int
    failed_count: int
    alert_url: str
