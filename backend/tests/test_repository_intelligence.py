"""Phase 2 tests for repository intelligence, search, and security boundaries."""

from pathlib import Path
from typing import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.database import Base, create_db_engine, get_db
from app.main import create_app
from app.security.path_guard import RepositoryPathError, resolve_safe_repo_path, validate_repo_root


@pytest.fixture()
def sample_repo(tmp_path: Path) -> Path:
    """Create an isolated temporary repository with normal, excluded, binary, and secret files."""
    repo = tmp_path / "sample_repo"
    repo.mkdir()

    (repo / "README.md").write_text("# Sample Repo\nUsed for testing.\n", encoding="utf-8")
    (repo / "pyproject.toml").write_text("[project]\nname = 'sample'\n", encoding="utf-8")
    (repo / "requirements.txt").write_text("pytest==8.3.5\n", encoding="utf-8")
    (repo / "package.json").write_text('{"name": "sample-ui"}\n', encoding="utf-8")

    src_dir = repo / "src"
    src_dir.mkdir()
    (src_dir / "calculator.py").write_text(
        "def compute_total(amount: float) -> float:\n"
        "    # Apply single discount\n"
        "    discounted = amount * 0.9\n"
        "    return round(discounted, 2)\n",
        encoding="utf-8",
    )
    (src_dir / "widget.ts").write_text(
        "export function formatTotal(value: number): string {\n"
        "  return `$${value.toFixed(2)}`;\n"
        "}\n",
        encoding="utf-8",
    )

    # Inline credential pattern inside a source file to test redaction
    (src_dir / "config_example.py").write_text(
        'API_KEY = "sk-1234567890abcdef1234567890"\n',
        encoding="utf-8",
    )

    # Excluded directories that must never appear in tree, overview, or search
    for excluded in (
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        "dist",
        "build",
    ):
        d = repo / excluded
        d.mkdir()
        (d / "ignored_marker.py").write_text(
            "def compute_total():\n    return 'EXCLUDED_SECRET_MARKER'\n",
            encoding="utf-8",
        )

    # Secret files that must be excluded from tree, overview, search, and file reads
    (repo / ".env").write_text("SUPER_SECRET_TOKEN=top_secret_env_value\n", encoding="utf-8")
    (repo / ".env.local").write_text("LOCAL_SECRET=hidden_local_value\n", encoding="utf-8")
    (repo / "secrets.json").write_text('{"secret": "hidden_json_secret"}\n', encoding="utf-8")
    (repo / "private.pem").write_text("-----BEGIN RSA PRIVATE KEY-----\nabc\n", encoding="utf-8")
    (repo / "deploy.key").write_text("raw-key-material\n", encoding="utf-8")

    # Binary files (by extension and by null bytes)
    (repo / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRcompute_total")
    (repo / "raw.dat").write_bytes(b"binary_header\x00compute_total\x00tail")

    # Oversized text file (> 2 KB in test settings override)
    (src_dir / "oversized.py").write_text("compute_total = 1\n" * 400, encoding="utf-8")

    return repo


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to an isolated SQLite database and small size cap."""
    db_path = tmp_path / "test_phase2.db"
    test_engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=test_engine)
    TestingSessionLocal = sessionmaker(bind=test_engine, autoflush=False, autocommit=False, future=True)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    def override_get_settings() -> Settings:
        return Settings(
            database_url=f"sqlite:///{db_path.as_posix()}",
            max_file_size_bytes=2048,
            max_search_results=20,
        )

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = override_get_settings

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    test_engine.dispose()


def test_register_valid_repository_and_detect_languages(
    client: TestClient, sample_repo: Path
) -> None:
    response = client.post(
        "/api/projects",
        json={"repo_path": str(sample_repo), "name": "Checkout Sample"},
    )
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Checkout Sample"
    assert data["repo_path"] == str(sample_repo.resolve())
    assert data["read_only"] is True

    languages = {item["language"]: item["file_count"] for item in data["detected_languages"]}
    assert languages["Python"] >= 2
    assert languages["TypeScript"] == 1
    assert languages["Markdown"] == 1
    assert languages["JSON"] == 1

    important = set(data["important_files"])
    assert {"README.md", "pyproject.toml", "requirements.txt", "package.json"}.issubset(important)
    assert ".env" not in important
    assert "secrets.json" not in important

    list_resp = client.get("/api/projects")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1

    # Duplicate registration returns 409
    dup_resp = client.post("/api/projects", json={"repo_path": str(sample_repo)})
    assert dup_resp.status_code == 409


def test_invalid_and_inaccessible_repository_paths(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Relative path rejected
    rel_resp = client.post("/api/projects", json={"repo_path": "relative/folder"})
    assert rel_resp.status_code == 400

    # Non-existent absolute path rejected
    missing_resp = client.post("/api/projects", json={"repo_path": str(tmp_path / "does_not_exist")})
    assert missing_resp.status_code == 400

    # File path instead of directory rejected
    file_path = tmp_path / "single_file.txt"
    file_path.write_text("not a dir", encoding="utf-8")
    file_resp = client.post("/api/projects", json={"repo_path": str(file_path)})
    assert file_resp.status_code == 400

    # PermissionError during directory access returns 403
    locked_dir = tmp_path / "locked_dir"
    locked_dir.mkdir()

    def raise_perm(_path: Path):
        raise PermissionError("Access denied")

    monkeypatch.setattr("app.security.path_guard.os.scandir", raise_perm)
    with pytest.raises(RepositoryPathError) as exc_info:
        validate_repo_root(str(locked_dir))
    assert exc_info.value.status_code == 403


def test_directory_tree_excludes_generated_and_secret_entries(
    client: TestClient, sample_repo: Path
) -> None:
    created = client.post("/api/projects", json={"repo_path": str(sample_repo)}).json()
    project_id = created["id"]

    tree_resp = client.get(f"/api/projects/{project_id}/files")
    assert tree_resp.status_code == 200
    tree = tree_resp.json()

    top_names = {child["name"] for child in tree["root"]["children"]}
    for excluded in (
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        "dist",
        "build",
        ".env",
        ".env.local",
        "secrets.json",
        "private.pem",
        "deploy.key",
    ):
        assert excluded not in top_names

    assert "src" in top_names
    assert "README.md" in top_names


def test_search_returns_line_numbers_snippets_and_skips_secrets_binaries_oversized(
    client: TestClient, sample_repo: Path
) -> None:
    created = client.post("/api/projects", json={"repo_path": str(sample_repo)}).json()
    project_id = created["id"]

    # Search for symbol present in src/calculator.py, excluded dirs, binaries, and oversized.py
    resp = client.get(f"/api/projects/{project_id}/search", params={"q": "compute_total"})
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["total_matches"] == 1
    match = payload["matches"][0]
    assert match["file_path"] == "src/calculator.py"
    assert match["line_number"] == 1
    assert any(line["is_match"] and line["line_number"] == 1 for line in match["snippet"])

    matched_files = {m["file_path"] for m in payload["matches"]}
    assert "src/oversized.py" not in matched_files
    assert "logo.png" not in matched_files
    assert "raw.dat" not in matched_files
    assert ".git/ignored_marker.py" not in matched_files

    # Secret files must never return matches
    secret_resp = client.get(f"/api/projects/{project_id}/search", params={"q": "top_secret_env_value"})
    assert secret_resp.status_code == 200
    assert secret_resp.json()["total_matches"] == 0

    hidden_json_resp = client.get(f"/api/projects/{project_id}/search", params={"q": "hidden_json_secret"})
    assert hidden_json_resp.status_code == 200
    assert hidden_json_resp.json()["total_matches"] == 0

    # Inline credential values inside inspected source files should be redacted
    redact_resp = client.get(f"/api/projects/{project_id}/search", params={"q": "API_KEY"})
    assert redact_resp.status_code == 200
    assert redact_resp.json()["total_matches"] == 1
    assert "1234567890abcdef" not in redact_resp.json()["matches"][0]["line_text"]
    assert "[REDACTED" in redact_resp.json()["matches"][0]["line_text"]


def test_path_traversal_and_protected_file_reads_blocked(
    client: TestClient, sample_repo: Path, tmp_path: Path
) -> None:
    outside_file = tmp_path / "outside_secret.txt"
    outside_file.write_text("DO_NOT_READ", encoding="utf-8")

    # Direct unit test on path guard
    with pytest.raises(RepositoryPathError) as traversal_err:
        resolve_safe_repo_path(sample_repo, "../outside_secret.txt")
    assert traversal_err.value.status_code == 403

    with pytest.raises(RepositoryPathError) as abs_err:
        resolve_safe_repo_path(sample_repo, str(outside_file))
    assert abs_err.value.status_code == 403

    created = client.post("/api/projects", json={"repo_path": str(sample_repo)}).json()
    project_id = created["id"]

    # API endpoint blocks traversal, secret files, binary files, and oversized files
    assert client.get(f"/api/projects/{project_id}/file", params={"path": "../outside_secret.txt"}).status_code == 403
    assert client.get(f"/api/projects/{project_id}/file", params={"path": ".env"}).status_code == 403
    assert client.get(f"/api/projects/{project_id}/file", params={"path": "secrets.json"}).status_code == 403
    assert client.get(f"/api/projects/{project_id}/file", params={"path": "logo.png"}).status_code == 415
    assert client.get(f"/api/projects/{project_id}/file", params={"path": "src/oversized.py"}).status_code == 413

    # Valid file read succeeds with line numbers
    ok_resp = client.get(f"/api/projects/{project_id}/file", params={"path": "src/calculator.py"})
    assert ok_resp.status_code == 200
    excerpt = ok_resp.json()
    assert excerpt["file_path"] == "src/calculator.py"
    assert excerpt["lines"][0]["line_number"] == 1
    assert "def compute_total" in excerpt["lines"][0]["content"]
