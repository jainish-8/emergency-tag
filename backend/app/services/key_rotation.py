"""Encryption key rotation helpers for re-encrypting stored medical payloads."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Profile
from app.security import can_decrypt_with_primary, rotate_ciphertext


def reencrypt_profiles(
    db: Session,
    *,
    dry_run: bool = False,
    force: bool = False,
) -> dict[str, int]:
    """Re-encrypt Profile.medical_data_enc rows onto the primary Fernet key."""
    profiles = list(
        db.scalars(select(Profile).where(Profile.medical_data_enc != "")).all()
    )
    rotated = 0
    skipped = 0

    for profile in profiles:
        ciphertext = profile.medical_data_enc
        if not force and can_decrypt_with_primary(ciphertext):
            skipped += 1
            continue
        new_ciphertext = rotate_ciphertext(ciphertext)
        if not dry_run:
            profile.medical_data_enc = new_ciphertext
        rotated += 1

    counts = {"total": len(profiles), "rotated": rotated, "skipped": skipped}
    if not dry_run:
        db.add(
            AuditLog(
                actor_user_id=None,
                action="security.reencrypt_medical_data",
                target_type="profile_batch",
                target_id=None,
                metadata_json=counts,
            )
        )
        db.commit()
    return counts
