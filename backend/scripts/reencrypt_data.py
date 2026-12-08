"""Re-encrypt stored profile medical data onto the primary DATA_ENCRYPTION_KEY.

Usage:
    python -m scripts.reencrypt_data
    python -m scripts.reencrypt_data --dry-run
    python -m scripts.reencrypt_data --force
"""
import argparse

from app.db import SessionLocal
from app.services.key_rotation import reencrypt_profiles


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Re-encrypt all profile rows using MultiFernet.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report how many rows would be rotated without committing changes.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-encrypt every row even if already encrypted with the primary key.",
    )
    args = parser.parse_args(argv)
    with SessionLocal() as db:
        counts = reencrypt_profiles(db, dry_run=args.dry_run, force=args.force)
    mode = "Dry run" if args.dry_run else "Completed"
    print(
        f"{mode}: total={counts['total']} rotated={counts['rotated']} skipped={counts['skipped']}"
    )


if __name__ == "__main__":
    main()
