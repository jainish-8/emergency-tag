from collections.abc import Generator
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """SQLAlchemy declarative base for all database models."""


def enable_sqlite_foreign_keys(engine) -> None:
    """Ensure SQLite enforces ON DELETE CASCADE and foreign key constraints."""

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def build_engine(database_url: str | None = None):
    url = database_url or get_settings().DATABASE_URL
    is_sqlite = url.startswith("sqlite")
    connect_args = {"check_same_thread": False} if is_sqlite else {}
    eng = create_engine(url, pool_pre_ping=True, connect_args=connect_args)
    if is_sqlite:
        enable_sqlite_foreign_keys(eng)
    return eng


engine = build_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session]:
    """Yield a database session per request and close it afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_db_health(db: Session) -> bool:
    """Return True if database responds to a simple query."""
    db.execute(text("SELECT 1"))
    return True


_REQUIRED_CORE_TABLES = ("users", "profiles", "tags", "scan_events", "alerts", "sessions")
_ALEMBIC_INI_PATH = Path(__file__).resolve().parent.parent / "alembic.ini"


def _expected_alembic_heads() -> set[str]:
    cfg = Config(str(_ALEMBIC_INI_PATH))
    cfg.set_main_option(
        "script_location",
        str(Path(__file__).resolve().parent.parent / "alembic"),
    )
    script = ScriptDirectory.from_config(cfg)
    return set(script.get_heads())


def check_db_readiness(db: Session) -> dict[str, str]:
    """Verify DB connectivity and schema/Alembic head readiness."""
    check_db_health(db)
    bind = db.get_bind()
    inspector = inspect(bind)

    if inspector.has_table("alembic_version"):
        current_versions = {
            row[0] for row in db.execute(text("SELECT version_num FROM alembic_version")).fetchall()
        }
        expected_heads = _expected_alembic_heads()
        if not current_versions or current_versions != expected_heads:
            raise RuntimeError(
                f"Database migration mismatch: current={sorted(current_versions)}, "
                f"expected={sorted(expected_heads)}"
            )
        return {"database": "ok", "migrations": "ok"}

    missing_tables = [t for t in _REQUIRED_CORE_TABLES if not inspector.has_table(t)]
    if missing_tables:
        raise RuntimeError(f"Database missing required tables: {', '.join(missing_tables)}")
    return {"database": "ok", "migrations": "schema_ok"}
