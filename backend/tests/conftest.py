import os
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:")

os.environ["ENV"] = "test"
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["SECRET_KEY"] = "test-secret-key-at-least-32-bytes-long"
os.environ["DATA_ENCRYPTION_KEY"] = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
os.environ["HASH_SALT"] = "test-hash-salt"
os.environ["COOKIE_SECURE"] = "false"

from app.config import get_settings
from app.db import Base, enable_sqlite_foreign_keys, get_db
from app.main import create_app
from app.models import EmergencyContact, Profile, Tag, User, utcnow
from app.security import derive_token, encrypt_json, hash_token
from app.services.notifications import clear_captured_messages, get_captured_messages
from app.services.public_view import DEFAULT_PUBLIC_FIELDS

get_settings.cache_clear()

BROWSER_UA = (
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
)


@pytest.fixture(scope="session")
def test_engine():
    if TEST_DATABASE_URL.startswith("sqlite"):
        engine = create_engine(
            TEST_DATABASE_URL,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        enable_sqlite_foreign_keys(engine)
    else:
        engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
    yield engine
    engine.dispose()


@pytest.fixture()
def db(test_engine):
    clear_captured_messages()
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    testing_session = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    session = testing_session()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=test_engine)
        clear_captured_messages()


@pytest.fixture()
def db_session(db):
    return db


@pytest.fixture()
def client(db):
    clear_captured_messages()
    app = create_app()

    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, headers={"Origin": "http://localhost:5173"}) as test_client:
        yield test_client
    clear_captured_messages()


@pytest.fixture()
def make_tag(db):
    counter = 0

    def _make_tag(
        *,
        public_fields: list[str] | None = None,
        contacts: list[EmergencyContact] | None = None,
        status: str = "active",
    ) -> tuple[Tag, str]:
        nonlocal counter
        counter += 1
        user = User(email=f"tag-owner-{counter}@example.com", name="Test Owner")
        profile = Profile(
            user=user,
            display_first_name="Rohan",
            age_band="20-29",
            blood_group="B+",
            medical_data_enc=encrypt_json(
                {
                    "critical_flags": ["diabetic"],
                    "allergies": ["Penicillin"],
                    "conditions": ["Type 1 diabetes"],
                    "medicines": ["Metformin"],
                    "preferred_hospital": "City Hospital",
                    "organ_donor": True,
                }
            ),
            public_fields=(
                list(public_fields) if public_fields is not None else list(DEFAULT_PUBLIC_FIELDS)
            ),
            last_verified_at=utcnow(),
        )
        if contacts is None:
            profile.contacts = [
                EmergencyContact(
                    name="Mom",
                    relation="Mother",
                    phone="+919999900000",
                    email="mom@example.com",
                    priority=1,
                    show_number_on_page=False,
                    verified_at=utcnow(),
                )
            ]
        else:
            profile.contacts = contacts

        tag = Tag(
            profile=profile,
            label="Helmet",
            type="helmet",
            token_hash="pending",
            status=status,
        )
        db.add_all([user, profile, tag])
        db.flush()
        raw_token = derive_token(tag.id, tag.token_version)
        tag.token_hash = hash_token(raw_token)
        db.commit()
        db.refresh(tag)
        return tag, raw_token

    return _make_tag


def authenticate_client(test_client: TestClient, email: str) -> dict:
    """Helper to sign in a user via the OTP magic-link flow."""
    before = len(get_captured_messages())
    resp = test_client.post("/api/auth/magic-link", json={"email": email})
    assert resp.status_code == 200

    messages = get_captured_messages()[before:]
    email_msg = next(
        m for m in messages if m.channel == "email" and m.recipient == email.lower()
    )
    match = re.search(r"Use code (\d{6})", email_msg.body)
    assert match is not None
    code = match.group(1)

    verify_resp = test_client.post("/api/auth/verify", json={"email": email, "code": code})
    assert verify_resp.status_code == 200
    return verify_resp.json()
