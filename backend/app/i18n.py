"""Tiny translation layer for the public pages.

V1 plan: English + Hindi. Hindi strings are added in the "public page" milestone;
until then every lookup falls back to English.
"""
STRINGS = {
    "en": {
        "page_title": "Emergency information",
        "banner": "EMERGENCY INFORMATION",
        "age": "Age",
        "blood_group": "Blood group",
        "critical": "Critical conditions",
        "allergies": "Allergies",
        "conditions": "Medical conditions",
        "medicines": "Medicines",
        "organ_donor": "Organ donor",
        "yes": "Yes",
        "no": "No",
        "preferred_hospital": "Preferred hospital",
        "notes": "Emergency notes",
        "hidden_name": "Emergency Tag Holder",
        "call_112": "Call 112 (emergency services)",
        "call_108": "Call 108 (ambulance, where available)",
        "call_contact": "Call",
        "last_verified": "Information last verified",
        "disclaimer": (
            "Information entered by the owner. Not medical advice. "
            "In an emergency always call 112."
        ),
        "inactive_title": "This tag is not active",
        "inactive_text": "If this is an emergency, call 112.",
        "flag_diabetic": "Diabetic",
        "flag_epilepsy": "Epilepsy",
        "flag_heart_condition": "Heart condition",
        "flag_asthma": "Asthma",
        "flag_blood_thinners": "On blood thinners",
        "flag_pacemaker": "Pacemaker",
        "flag_pregnancy": "Pregnant",
    },
    "hi": {},  # added in the public-page milestone
}
SUPPORTED = tuple(STRINGS)


def get_translator(lang: str):
    lang = lang if lang in SUPPORTED else "en"

    def t(key: str) -> str:
        return STRINGS.get(lang, {}).get(key) or STRINGS["en"].get(key, key)

    return t
