from pathlib import Path

from fastapi.testclient import TestClient

from app.db import get_db


def test_health_liveness_does_not_fail_when_db_check_fails(client, monkeypatch):
    def broken_db():
        raise RuntimeError("DB unreachable")

    client.app.dependency_overrides[get_db] = broken_db
    try:
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok"}
    finally:
        client.app.dependency_overrides.clear()


def test_ready_endpoint_returns_200_when_ready_and_503_when_unready(client, db, monkeypatch):
    ok = client.get("/ready")
    assert ok.status_code == 200
    body = ok.json()
    assert body["status"] == "ready"
    assert body["checks"]["database"] == "ok"

    def broken_check(_db):
        raise RuntimeError("connection refused")

    monkeypatch.setattr("app.main.check_db_readiness", broken_check)
    unready = client.get("/ready")
    assert unready.status_code == 503
    unready_body = unready.json()
    assert unready_body["status"] == "not_ready"
    assert unready_body["error_code"] == "SERVICE_UNAVAILABLE"


def test_ready_detects_alembic_version_mismatch(tmp_path):
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker

    from app.db import check_db_readiness

    db_file = tmp_path / "stale_migration.db"
    eng = create_engine(f"sqlite+pysqlite:///{db_file}")
    try:
        with eng.begin() as conn:
            conn.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
            conn.execute(text("INSERT INTO alembic_version (version_num) VALUES ('0001')"))
        SessionLocal = sessionmaker(bind=eng)
        with SessionLocal() as session:
            try:
                check_db_readiness(session)
            except RuntimeError as exc:
                assert "migration" in str(exc).lower()
            else:
                raise AssertionError("Expected RuntimeError when alembic_version is behind head")
    finally:
        eng.dispose()


def test_stable_error_codes_on_auth_csrf_validation_and_domain_errors(client):
    # Auth required
    unauth = client.get("/api/auth/me")
    assert unauth.status_code == 401
    assert unauth.json()["error_code"] == "AUTH_REQUIRED"
    assert "detail" in unauth.json()

    # Validation error (422)
    invalid = client.post("/api/auth/verify", json={"email": "not-an-email", "code": "123"})
    assert invalid.status_code == 422
    assert invalid.json()["error_code"] == "VALIDATION_ERROR"
    assert isinstance(invalid.json()["detail"], list)

    # CSRF Origin rejection (403)
    bad_origin = client.post(
        "/api/profiles",
        json={"display_first_name": "X", "age_band": "18-30"},
        headers={"Origin": "https://evil.example"},
    )
    assert bad_origin.status_code == 403
    assert bad_origin.json()["error_code"] == "CSRF_ORIGIN_REJECTED"

    # Unknown route (404)
    not_found = client.get("/api/does-not-exist")
    assert not_found.status_code == 404
    assert not_found.json()["error_code"] == "NOT_FOUND"

    # Domain error: missing profile
    from tests.conftest import authenticate_client

    authenticate_client(client, "errcodes@example.com")
    missing_profile = client.get("/api/profiles/00000000-0000-0000-0000-000000000001")
    assert missing_profile.status_code == 404
    assert missing_profile.json()["error_code"] == "PROFILE_NOT_FOUND"

    # Domain error: test alert without contacts
    prof = client.post(
        "/api/profiles",
        json={"display_first_name": "Riya", "age_band": "18-30", "blood_group": "O+"},
    ).json()
    no_contacts = client.post("/api/alerts/test", json={"profile_id": prof["id"]})
    assert no_contacts.status_code == 400
    assert no_contacts.json()["error_code"] == "NO_ACTIVE_CONTACTS"


def test_openapi_export_matches_committed_contract_and_includes_error_schema(client):
    from scripts.export_openapi import check_openapi_file

    schema = client.app.openapi()
    assert "/ready" in schema["paths"]
    assert "/health" in schema["paths"]
    assert "/api/auth/sessions" in schema["paths"]
    assert "ErrorResponse" in schema["components"]["schemas"]
    assert "ErrorCode" in schema["components"]["schemas"]

    repo_root = Path(__file__).resolve().parents[2]
    openapi_path = repo_root / "web" / "openapi.json"
    assert check_openapi_file(openapi_path) is True


def test_openapi_breaking_change_detector():
    from scripts.check_openapi_breaking import find_breaking_changes

    base = {
        "openapi": "3.1.0",
        "paths": {
            "/api/items": {
                "get": {
                    "parameters": [
                        {
                            "name": "limit",
                            "in": "query",
                            "required": False,
                            "schema": {"type": "integer"},
                        }
                    ],
                    "responses": {
                        "200": {
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/Item"}
                                }
                            }
                        }
                    },
                },
                "post": {
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/ItemCreate"}
                            }
                        },
                    },
                    "responses": {"201": {"description": "Created"}},
                },
            }
        },
        "components": {
            "schemas": {
                "Item": {
                    "type": "object",
                    "required": ["id", "name"],
                    "properties": {"id": {"type": "string"}, "name": {"type": "string"}},
                },
                "ItemCreate": {
                    "type": "object",
                    "required": ["name"],
                    "properties": {"name": {"type": "string"}},
                },
            }
        },
    }

    # Additive non-breaking change passes
    additive = {
        "openapi": "3.1.0",
        "paths": {
            **base["paths"],
            "/api/health-extra": {"get": {"responses": {"200": {"description": "OK"}}}},
        },
        "components": {
            "schemas": {
                "Item": {
                    "type": "object",
                    "required": ["id", "name"],
                    "properties": {
                        "id": {"type": "string"},
                        "name": {"type": "string"},
                        "label": {"type": "string"},
                    },
                },
                "ItemCreate": {
                    "type": "object",
                    "required": ["name"],
                    "properties": {
                        "name": {"type": "string"},
                        "nickname": {"type": "string"},
                    },
                },
            }
        },
    }
    assert find_breaking_changes(base, additive) == []

    # Breaking: removed endpoint
    removed_path = {"openapi": "3.1.0", "paths": {}, "components": base["components"]}
    assert any("removed path" in msg.lower() for msg in find_breaking_changes(base, removed_path))

    # Breaking: new required request field
    req_added = {
        **base,
        "components": {
            **base["components"],
            "schemas": {
                **base["components"]["schemas"],
                "ItemCreate": {
                    "type": "object",
                    "required": ["name", "age"],
                    "properties": {"name": {"type": "string"}, "age": {"type": "integer"}},
                },
            },
        },
    }
    assert any("required" in msg.lower() for msg in find_breaking_changes(base, req_added))

    # Breaking: removed response property
    resp_removed = {
        **base,
        "components": {
            **base["components"],
            "schemas": {
                **base["components"]["schemas"],
                "Item": {
                    "type": "object",
                    "required": ["id"],
                    "properties": {"id": {"type": "string"}},
                },
            },
        },
    }
    assert any("removed" in msg.lower() for msg in find_breaking_changes(base, resp_removed))

    # Breaking: type changed incompatibly
    type_changed = {
        **base,
        "components": {
            **base["components"],
            "schemas": {
                **base["components"]["schemas"],
                "Item": {
                    "type": "object",
                    "required": ["id", "name"],
                    "properties": {"id": {"type": "integer"}, "name": {"type": "string"}},
                },
            },
        },
    }
    assert any("type" in msg.lower() for msg in find_breaking_changes(base, type_changed))


def test_ci_workflow_runs_alembic_check_and_openapi_breaking_check():
    ci_path = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml"
    content = ci_path.read_text(encoding="utf-8")
    assert "alembic check" in content
    assert "scripts.export_openapi --check" in content
    assert "scripts.check_openapi_breaking" in content
    assert "gen:api" in content
    assert TestClient is not None
