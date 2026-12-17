"""SQLite database engine, session factory, and initialization helpers."""

from pathlib import Path
from typing import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def _ensure_sqlite_parent_dir(database_url: str) -> None:
    """Create parent directory for file-backed SQLite databases if needed."""
    prefix = "sqlite:///"
    if not database_url.startswith(prefix):
        return
    raw_path = database_url[len(prefix):]
    if raw_path == ":memory:" or raw_path.startswith("file::memory:"):
        return
    db_path = Path(raw_path)
    if not db_path.is_absolute():
        db_path = Path.cwd() / db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)


def create_db_engine(database_url: str) -> Engine:
    """Create a configured SQLAlchemy engine."""
    _ensure_sqlite_parent_dir(database_url)
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return create_engine(database_url, connect_args=connect_args, future=True)


settings = get_settings()
engine = create_db_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def _migrate_sqlite_columns(active_engine: Engine) -> None:
    """Apply lightweight idempotent column additions for existing local SQLite databases."""
    if not str(active_engine.url).startswith("sqlite"):
        return
    with active_engine.begin() as conn:
        existing_cols = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(investigations)")).fetchall()
        }
        if existing_cols:
            if "llm_provider" not in existing_cols:
                conn.execute(text("ALTER TABLE investigations ADD COLUMN llm_provider VARCHAR(64)"))
            if "llm_model" not in existing_cols:
                conn.execute(text("ALTER TABLE investigations ADD COLUMN llm_model VARCHAR(128)"))


def init_db(target_engine: Engine | None = None) -> None:
    """Initialize SQLite schema and verify database readiness."""
    # Ensure ORM models are registered on Base.metadata before create_all.
    import app.models  # noqa: F401

    active_engine = target_engine or engine
    Base.metadata.create_all(bind=active_engine)
    _migrate_sqlite_columns(active_engine)
    with active_engine.connect() as conn:
        conn.execute(text("SELECT 1"))


def check_db_connection(target_engine: Engine | None = None) -> bool:
    """Execute a lightweight query to verify live database connectivity."""
    active_engine = target_engine or engine
    try:
        with active_engine.connect() as conn:
            result = conn.execute(text("SELECT 1")).scalar()
            return result == 1
    except Exception:
        return False


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_session_factory() -> sessionmaker[Session]:
    """Return the SQLAlchemy session factory (overridable in tests)."""
    return SessionLocal
