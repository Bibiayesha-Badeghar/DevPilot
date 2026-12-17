"""Phase 6 tests for controlled pytest execution, security validation, and final reports."""

from pathlib import Path
from typing import Any, Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.database import Base, create_db_engine, get_db, get_session_factory
from app.main import create_app


@pytest.fixture()
def checkout_repo(tmp_path: Path) -> Path:
    """Create a temporary src-layout checkout repo with failing & passing pytest cases."""
    repo = tmp_path / "checkout_repo"
    (repo / "src" / "checkout").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)

    (repo / "src" / "checkout" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "src" / "checkout" / "pricing.py").write_text(
        "def apply_percentage_discount(amount: float, discount_rate: float) -> float:\n"
        "    return round(amount * (1.0 - discount_rate), 2)\n",
        encoding="utf-8",
    )
    (repo / "src" / "checkout" / "calculator.py").write_text(
        "from checkout.pricing import apply_percentage_discount\n\n"
        "def calculate_order_total(subtotal: float, discount_rate: float, tax_rate: float) -> float:\n"
        "    discounted = apply_percentage_discount(subtotal, discount_rate)\n"
        "    discounted_again = apply_percentage_discount(discounted, discount_rate)\n"
        "    return round(discounted_again * (1.0 + tax_rate), 2)\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_calculator.py").write_text(
        "from checkout.calculator import calculate_order_total\n\n"
        "def test_no_discount() -> None:\n"
        "    assert calculate_order_total(100.0, 0.0, 0.10) == 110.0\n\n"
        "def test_with_discount() -> None:\n"
        "    assert calculate_order_total(100.0, 0.10, 0.10) == 99.0\n",
        encoding="utf-8",
    )
    return repo


def _make_client(
    tmp_path: Path,
    *,
    timeout_seconds: int = 30,
) -> tuple[TestClient, Any]:
    db_path = tmp_path / "test_phase6.db"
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

    def override_get_session_factory() -> sessionmaker[Session]:
        return TestingSessionLocal

    def override_get_settings() -> Settings:
        return Settings(
            database_url=f"sqlite:///{db_path.as_posix()}",
            test_timeout_seconds=timeout_seconds,
        )

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_session_factory] = override_get_session_factory
    app.dependency_overrides[get_settings] = override_get_settings
    return TestClient(app), test_engine


def test_e2e_reproduce_failure_apply_patch_verify_fix_and_report(
    tmp_path: Path, checkout_repo: Path
) -> None:
    client, test_engine = _make_client(tmp_path)
    with client:
        project = client.post("/api/projects", json={"repo_path": str(checkout_repo)}).json()
        inv = client.post(
            "/api/investigations",
            json={
                "project_id": project["id"],
                "bug_report": "calculate_order_total applies discount_rate twice. Expected 99.0 for 100.0.",
            },
        ).json()
        inv_id = inv["id"]

        # 1. Discover tests
        tests_list = client.get(f"/api/investigations/{inv_id}/tests")
        assert tests_list.status_code == 200
        assert tests_list.json()["available_test_files"] == ["tests/test_calculator.py"]

        # 2. Run pytest BEFORE approving patch -> reproduces failure (1 passed, 1 failed)
        pre_run = client.post(
            f"/api/investigations/{inv_id}/run-tests",
            json={"test_paths": ["tests/test_calculator.py"]},
        )
        assert pre_run.status_code == 200
        pre_data = pre_run.json()
        assert pre_data["status"] == "failed"
        assert pre_data["verification_status"] == "failure_reproduced"
        assert pre_data["patch_applied_at_run"] is False
        assert pre_data["passed_count"] == 1
        assert pre_data["failed_count"] == 1
        assert pre_data["exit_code"] == 1

        # Hypothesis must remain unverified prior to fix verification
        assert client.get(f"/api/investigations/{inv_id}").json()["hypothesis_verified"] is False

        # 3. Approve & apply patch
        approve_resp = client.post(f"/api/investigations/{inv_id}/approve")
        assert approve_resp.status_code == 200
        assert approve_resp.json()["status"] == "approved_applied"

        # 4. Run pytest AFTER applying patch -> verifies fix (2 passed, 0 failed)
        post_run = client.post(f"/api/investigations/{inv_id}/run-tests")
        assert post_run.status_code == 200
        post_data = post_run.json()
        assert post_data["status"] == "passed"
        assert post_data["verification_status"] == "verified_fixed"
        assert post_data["patch_applied_at_run"] is True
        assert post_data["passed_count"] == 2
        assert post_data["failed_count"] == 0
        assert post_data["exit_code"] == 0
        assert post_data["duration_ms"] >= 0

        # Investigation now reflects verified hypothesis
        assert client.get(f"/api/investigations/{inv_id}").json()["hypothesis_verified"] is True

        # 5. Final Investigation Report includes all sections and both test runs
        report_resp = client.get(f"/api/investigations/{inv_id}/report")
        assert report_resp.status_code == 200
        report = report_resp.json()
        assert report["verification_results"]["verification_status"] == "verified_fixed"
        assert report["verification_results"]["hypothesis_verified"] is True
        assert report["verification_results"]["total_test_runs"] == 2
        assert report["proposed_changes"]["status"] == "approved_applied"
        assert len(report["tests_executed"]) == 2
        assert len(report["observed_evidence"]["confirmed_facts"]) >= 1
        assert len(report["recommended_next_steps"]) >= 1

        timeline = client.get(f"/api/investigations/{inv_id}/timeline").json()
        event_types = [ev["event_type"] for ev in timeline]
        assert "tests_executed" in event_types
        assert "verification_recorded" in event_types

    test_engine.dispose()


def test_run_tests_blocks_disallowed_flags_and_path_traversal(
    tmp_path: Path, checkout_repo: Path
) -> None:
    client, test_engine = _make_client(tmp_path)
    with client:
        project = client.post("/api/projects", json={"repo_path": str(checkout_repo)}).json()
        inv = client.post(
            "/api/investigations",
            json={"project_id": project["id"], "bug_report": "calculate_order_total bug."},
        ).json()
        inv_id = inv["id"]

        assert (
            client.post(f"/api/investigations/{inv_id}/run-tests", json={"test_paths": ["-k", "foo"]}).status_code
            == 400
        )
        assert (
            client.post(
                f"/api/investigations/{inv_id}/run-tests", json={"test_paths": ["../outside_test.py"]}
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/investigations/{inv_id}/run-tests",
                json={"test_paths": ["tests/test_calculator.py; echo pwned"]},
            ).status_code
            == 400
        )
        assert (
            client.post(
                f"/api/investigations/{inv_id}/run-tests",
                json={"test_paths": ["src/checkout/calculator.txt"]},
            ).status_code
            == 400
        )

    test_engine.dispose()


def test_run_tests_handles_timeout_and_sanitizes_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "env_and_timeout_repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests" / "test_env.py").write_text(
        "import os\n\n"
        "def test_secret_not_leaked() -> None:\n"
        "    assert 'DEVPILOT_LLM_API_KEY' not in os.environ\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_slow.py").write_text(
        "import time\n\n"
        "def test_sleep() -> None:\n"
        "    time.sleep(5)\n",
        encoding="utf-8",
    )

    # First verify env sanitization with normal timeout
    client_env, engine_env = _make_client(tmp_path / "env_db", timeout_seconds=15)
    with client_env:
        project = client_env.post("/api/projects", json={"repo_path": str(repo)}).json()
        inv = client_env.post(
            "/api/investigations",
            json={"project_id": project["id"], "bug_report": "test_secret_not_leaked check."},
        ).json()
        monkeypatch.setenv("DEVPILOT_LLM_API_KEY", "super-secret-host-key")
        env_run = client_env.post(
            f"/api/investigations/{inv['id']}/run-tests",
            json={"test_paths": ["tests/test_env.py"]},
        )
        assert env_run.status_code == 200
        assert env_run.json()["status"] == "passed"
    engine_env.dispose()

    # Then verify timeout handling cleanly with 2s timeout vs 5s sleep
    monkeypatch.delenv("DEVPILOT_LLM_API_KEY", raising=False)
    client_timeout, engine_timeout = _make_client(tmp_path / "timeout_db", timeout_seconds=2)
    with client_timeout:
        project = client_timeout.post("/api/projects", json={"repo_path": str(repo)}).json()
        inv = client_timeout.post(
            "/api/investigations",
            json={"project_id": project["id"], "bug_report": "test_sleep hangs."},
        ).json()
        slow_run = client_timeout.post(
            f"/api/investigations/{inv['id']}/run-tests",
            json={"test_paths": ["tests/test_slow.py"]},
        )
        assert slow_run.status_code == 200
        slow_data = slow_run.json()
        assert slow_data["status"] == "timed_out"
        assert slow_data["timed_out"] is True
        assert "timed out" in slow_data["stderr"].lower()
    engine_timeout.dispose()
