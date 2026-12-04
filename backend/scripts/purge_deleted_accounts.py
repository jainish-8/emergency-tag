"""Purge accounts soft-deleted more than 30 days ago.

Usage: python -m scripts.purge_deleted_accounts
"""
from app.db import SessionLocal
from app.services.retention import purge_deleted_accounts


def main() -> None:
    with SessionLocal() as db:
        count = purge_deleted_accounts(db, retention_days=30)
        print(f"Hard-deleted {count} expired account(s).")


if __name__ == "__main__":
    main()
