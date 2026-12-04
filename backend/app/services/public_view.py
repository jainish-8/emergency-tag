"""Builds the data shown on the public emergency page.

This is the single place that decides what a stranger can see. Every privacy rule
lives here and is covered by tests (tests/test_privacy.py).
"""
import re

from app.models import Profile
from app.security import decrypt_json

# Fields the owner may choose to make public.
ALLOWED_PUBLIC_FIELDS = {
    "age_band", "blood_group", "critical_flags", "allergies",
    "conditions", "medicines", "organ_donor", "preferred_hospital",
}
# Safe defaults for a new profile.
DEFAULT_PUBLIC_FIELDS = ["age_band", "blood_group", "critical_flags", "allergies"]


def _clean_phone(phone: str | None) -> str | None:
    if not phone:
        return None
    cleaned = re.sub(r"[^0-9+]", "", phone)
    return cleaned or None


def build_public_view(profile: Profile) -> dict:
    allowed = set(profile.public_fields or []) & ALLOWED_PUBLIC_FIELDS
    medical = decrypt_json(profile.medical_data_enc) if profile.medical_data_enc else {}

    raw_blood_group = (profile.blood_group or "").strip()
    blood_group = (
        raw_blood_group
        if "blood_group" in allowed and raw_blood_group and raw_blood_group.lower() != "unknown"
        else None
    )

    view: dict = {
        "first_name": profile.display_first_name,
        "last_verified": profile.last_verified_at,
        "age_band": profile.age_band if "age_band" in allowed else None,
        "blood_group": blood_group,
    }
    for key in ("critical_flags", "allergies", "conditions", "medicines", "preferred_hospital"):
        view[key] = medical.get(key) if key in allowed else None
    view["organ_donor"] = medical.get("organ_donor") if "organ_donor" in allowed else None

    # Contact numbers are shown only for contacts the owner explicitly enabled.
    view["contacts"] = [
        {"name": c.name, "relation": c.relation, "phone": _clean_phone(c.phone)}
        for c in profile.contacts
        if c.show_number_on_page and not c.opted_out and _clean_phone(c.phone)
    ]
    return view
