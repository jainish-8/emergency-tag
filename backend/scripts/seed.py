"""Create demo data and print the sticker URL. Usage: python -m scripts.seed"""
from pathlib import Path

from app.db import SessionLocal, engine
from app.models import Base, EmergencyContact, Profile, Tag, User, utcnow
from app.security import derive_token, encrypt_json, hash_token
from app.services.public_view import DEFAULT_PUBLIC_FIELDS
from app.services.qr import make_qr_svg, tag_url


def main() -> None:
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        user = User(email="demo@example.com", name="Demo User")
        profile = Profile(
            user=user, display_first_name="Rohan", age_band="20-29", blood_group="B+",
            medical_data_enc=encrypt_json({
                "critical_flags": ["diabetic"], "allergies": ["Penicillin"],
                "conditions": ["Type 1 diabetes"], "medicines": ["Insulin"],
            }),
            public_fields=DEFAULT_PUBLIC_FIELDS, last_verified_at=utcnow(),
        )
        profile.contacts = [
            EmergencyContact(
                name="Mom",
                relation="Mother",
                phone="+919876500001",
                email="mom@example.com",
                priority=1,
                show_number_on_page=True,
                verified_at=utcnow(),
            ),
            EmergencyContact(name="Dad", relation="Father", phone="+919876500002", priority=2),
        ]
        tag = Tag(profile=profile, label="Rohan's helmet", type="helmet", token_hash="pending")
        db.add_all([user, profile, tag])
        db.flush()
        tag.token_hash = hash_token(derive_token(tag.id, tag.token_version))
        db.commit()

        url = tag_url(tag.id, tag.token_version)
        out = Path("out")
        out.mkdir(exist_ok=True)
        (out / "demo_tag_qr.svg").write_bytes(make_qr_svg(url))
        print("Demo tag URL :", url)
        print("QR written to:", out / "demo_tag_qr.svg")


if __name__ == "__main__":
    main()
