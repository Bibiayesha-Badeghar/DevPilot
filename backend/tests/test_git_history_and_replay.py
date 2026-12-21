"""Tests for read-only Git commit history inspection during bug replay."""

import subprocess
from pathlib import Path
from typing import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.database import Base, create_db_engine, get_db, get_session_factory
from app.main import create_app
from app.services.git_history_service import _filter_safe_relative_paths


@pytest.fixture()
def replay_client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """Provide an isolated FastAPI test client backed by a fresh SQLite database."""
    db_file = tmp_path / "replay_test.db"
    settings = Settings(database_url=f"sqlite:///{db_file.as_posix()}", llm_api_key="")
    engine = create_db_engine(settings.database_url)
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal: sessionmaker[Session] = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, future=True
    )

    app = create_app()

    def _override_db() -> Generator[Session, None, None]:
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_session_factory] = lambda: TestingSessionLocal
    app.dependency_overrides[get_settings] = lambda: settings

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.clear()
    engine.dispose()


def test_filter_safe_relative_paths_blocks_traversal_and_secrets(tmp_path: Path) -> None:
    """Path filtering drops traversal, absolute, and secret paths before git invocation."""
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
    (repo / ".env").write_text("API_KEY=secret\n", encoding="utf-8")

    safe = _filter_safe_relative_paths(
        repo,
        ["src/app.py", "../outside.py", "/etc/passwd", ".env", "src/app.py"],
    )
    assert safe == ["src/app.py"]


def test_git_history_handles_non_git_directory_gracefully(
    replay_client: TestClient, tmp_path: Path
) -> None:
    """A registered non-Git repository returns git_available=False cleanly."""
    repo = tmp_path / "plain_repo"
    repo.mkdir()
    (repo / "calculator.py").write_text(
        "def calculate_total(x):\n    return x\n", encoding="utf-8"
    )

    project = replay_client.post("/api/projects", json={"repo_path": str(repo)}).json()
    inv = replay_client.post(
        "/api/investigations",
        json={
            "project_id": project["id"],
            "bug_report": "calculate_total returns wrong result.",
        },
    ).json()

    resp = replay_client.get(f"/api/investigations/{inv['id']}/git-history")
    assert resp.status_code == 200
    data = resp.json()
    assert data["investigation_id"] == inv["id"]
    assert data["git_available"] is False
    assert data["commits"] == []
    assert "Git" in data["note"]


def test_git_history_returns_commits_for_localized_files(
    replay_client: TestClient, tmp_path: Path
) -> None:
    """A real Git repository exposes bounded read-only commit history for localized files."""
    repo = tmp_path / "git_repo"
    (repo / "src").mkdir(parents=True)
    target = repo / "src" / "calculator.py"
    target.write_text("def calculate_total(x):\n    return x\n", encoding="utf-8")

    def _git(*args: str) -> None:
        subprocess.run(
            ["git", "-C", str(repo), *args],
            shell=False,
            check=True,
            capture_output=True,
            text=True,
        )

    _git("init", "-b", "main")
    _git("config", "user.name", "Test User")
    _git("config", "user.email", "test@example.com")
    _git("add", "src/calculator.py")
    _git("commit", "-m", "feat: initial calculator")

    target.write_text("def calculate_total(x):\n    return x * 0.8\n", encoding="utf-8")
    _git("add", "src/calculator.py")
    _git("commit", "-m", "fix: introduce test discount change")

    project = replay_client.post("/api/projects", json={"repo_path": str(repo)}).json()
    inv = replay_client.post(
        "/api/investigations",
        json={
            "project_id": project["id"],
            "bug_report": "calculate_total returns discounted value.",
        },
    ).json()

    resp = replay_client.get(f"/api/investigations/{inv['id']}/git-history")
    assert resp.status_code == 200
    data = resp.json()
    assert data["git_available"] is True
    assert len(data["commits"]) >= 2
    subjects = [c["subject"] for c in data["commits"]]
    assert "fix: introduce test discount change" in subjects
    assert "feat: initial calculator" in subjects
    assert all(c["short_hash"] for c in data["commits"])


def test_git_history_returns_404_for_missing_investigation(replay_client: TestClient) -> None:
    """Requesting git-history for an unknown investigation returns 404."""
    resp = replay_client.get("/api/investigations/missing-id/git-history")
    assert resp.status_code == 404
