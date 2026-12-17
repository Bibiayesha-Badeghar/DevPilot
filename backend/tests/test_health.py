"""Phase 1 smoke tests for configuration, SQLite initialization, and health endpoint."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.database import check_db_connection, create_db_engine, init_db
from app.main import create_app


def test_default_settings_do_not_claim_llm_configured() -> None:
    """When no API key is configured, analysis mode must report deterministic_limited."""
    settings = Settings(llm_api_key="")
    assert settings.llm_configured is False
    assert settings.analysis_mode == "deterministic_limited"


def test_sqlite_initialization_creates_database_and_passes_query(tmp_path: Path) -> None:
    """SQLite engine initializes cleanly and responds to SELECT 1."""
    db_file = tmp_path / "nested" / "test_devpilot.db"
    test_engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")

    init_db(test_engine)

    assert db_file.exists()
    assert check_db_connection(test_engine) is True
    test_engine.dispose()


def test_health_endpoint_returns_ok_and_real_status() -> None:
    """GET /api/health returns 200 with connected database and valid schema fields."""
    app = create_app()
    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["app_name"] == "DevPilot"
    assert data["database"] == "connected"
    assert isinstance(data["llm_configured"], bool)
    assert data["analysis_mode"] in {"deterministic_limited", "llm_assisted"}
    assert "timestamp" in data
