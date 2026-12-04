"""Purge accounts soft-deleted >30 days ago and clean up expired challenges/sessions.

Usage: python -m scripts.purge_deleted_accounts
"""
from app.db import SessionLocal
from app.services.retention import (
    cleanup_expired_auth_and_sessions,
    purge_deleted_accounts,
)


def main() -> None:
    with SessionLocal() as db:
        purged_users = purge_deleted_accounts(db, retention_days=30)
        cleaned = cleanup_expired_auth_and_sessions(db, grace_hours=24)
        print(
            f"Hard-deleted {purged_users} expired account(s); "
            f"cleaned {cleaned['auth_challenges']} auth_challenge(s) and "
            f"{cleaned['sessions']} session(s)."
        )


if __name__ == "__main__":
    main()
