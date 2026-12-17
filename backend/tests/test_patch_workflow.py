"""Phase 5 tests for patch generation, unified diffs, approval, rejection, and rollback."""

from pathlib import Path
from typing import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.database import Base, create_db_engine, get_db, get_session_factory
from app.main import create_app


@pytest.fixture()
def patchable_repo(tmp_path: Path) -> Path:
    """Create a temporary Python repository with a duplicate helper call bug."""
    repo = tmp_path / "patch_repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "pricing.py").write_text(
        "def apply_percentage_discount(amount: float, rate: float) -> float:\n"
        "    return round(amount * (1.0 - rate), 2)\n",
        encoding="utf-8",
    )
    (repo / "src" / "calculator.py").write_text(
        "from src.pricing import apply_percentage_discount\n\n"
        "def calculate_order_total(subtotal: float, discount_rate: float, tax_rate: float) -> float:\n"
        "    discounted = apply_percentage_discount(subtotal, discount_rate)\n"
        "    discounted_again = apply_percentage_discount(discounted, discount_rate)\n"
        "    return round(discounted_again * (1.0 + tax_rate), 2)\n",
        encoding="utf-8",
    )
    return repo


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_path = tmp_path / "test_phase5.db"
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
        return Settings(database_url=f"sqlite:///{db_path.as_posix()}")

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_session_factory] = override_get_session_factory
    app.dependency_overrides[get_settings] = override_get_settings

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    test_engine.dispose()


def _create_completed_investigation(client: TestClient, repo_path: Path, bug_report: str) -> str:
    proj = client.post("/api/projects", json={"repo_path": str(repo_path)}).json()
    inv = client.post(
        "/api/investigations",
        json={"project_id": proj["id"], "bug_report": bug_report},
    ).json()
    return str(inv["id"])


def test_patch_generated_pending_approval_does_not_modify_disk(
    client: TestClient, patchable_repo: Path
) -> None:
    target_file = patchable_repo / "src" / "calculator.py"
    original_before = target_file.read_text(encoding="utf-8")

    inv_id = _create_completed_investigation(
        client,
        patchable_repo,
        "calculate_order_total applies discount_rate twice before tax.",
    )

    patch_resp = client.get(f"/api/investigations/{inv_id}/patch")
    assert patch_resp.status_code == 200
    patch = patch_resp.json()
    assert patch["status"] == "pending_approval"
    assert patch["file_path"] == "src/calculator.py"
    assert "--- a/src/calculator.py" in patch["unified_diff"]
    assert "+++ b/src/calculator.py" in patch["unified_diff"]
    assert "-    discounted_again = apply_percentage_discount(discounted, discount_rate)" in patch["unified_diff"]
    assert len(patch["supporting_evidence"]) >= 1
    assert len(patch["potential_risks"]) >= 1

    # Disk must remain completely untouched prior to explicit approval
    assert target_file.read_text(encoding="utf-8") == original_before

    timeline = client.get(f"/api/investigations/{inv_id}/timeline").json()
    types = [ev["event_type"] for ev in timeline]
    assert "patch_generated" in types
    assert "user_approval_requested" in types


def test_approve_applies_patch_with_backup_and_rollback_restores_original(
    client: TestClient, patchable_repo: Path
) -> None:
    target_file = patchable_repo / "src" / "calculator.py"
    original_before = target_file.read_text(encoding="utf-8")

    inv_id = _create_completed_investigation(
        client,
        patchable_repo,
        "calculate_order_total applies discount_rate twice before tax.",
    )

    approve_resp = client.post(
        f"/api/investigations/{inv_id}/approve",
        json={"note": "Looks safe to apply"},
    )
    assert approve_resp.status_code == 200
    applied = approve_resp.json()
    assert applied["status"] == "approved_applied"
    assert applied["backup_available"] is True
    assert applied["decision_note"] == "Looks safe to apply"

    updated_disk = target_file.read_text(encoding="utf-8")
    assert updated_disk != original_before
    assert "discounted_again" not in updated_disk
    assert "return round(discounted * (1.0 + tax_rate), 2)" in updated_disk

    # Re-approving an already applied patch returns 409 Conflict
    assert client.post(f"/api/investigations/{inv_id}/approve").status_code == 409

    # Rollback restores exact pre-patch content
    rollback_resp = client.post(
        f"/api/investigations/{inv_id}/rollback",
        json={"note": "Reverting for verification"},
    )
    assert rollback_resp.status_code == 200
    rolled = rollback_resp.json()
    assert rolled["status"] == "rolled_back"
    assert target_file.read_text(encoding="utf-8") == original_before

    timeline = client.get(f"/api/investigations/{inv_id}/timeline").json()
    types = [ev["event_type"] for ev in timeline]
    assert "patch_applied" in types
    assert "patch_rolled_back" in types


def test_reject_patch_leaves_file_untouched_and_allows_regenerate(
    client: TestClient, patchable_repo: Path
) -> None:
    target_file = patchable_repo / "src" / "calculator.py"
    original_before = target_file.read_text(encoding="utf-8")

    inv_id = _create_completed_investigation(
        client,
        patchable_repo,
        "calculate_order_total returns wrong discounted subtotal.",
    )

    reject_resp = client.post(
        f"/api/investigations/{inv_id}/reject",
        json={"note": "Want manual edit instead"},
    )
    assert reject_resp.status_code == 200
    rejected = reject_resp.json()
    assert rejected["status"] == "rejected"
    assert rejected["decision_note"] == "Want manual edit instead"
    assert target_file.read_text(encoding="utf-8") == original_before

    # Can regenerate after rejection
    regen_resp = client.post(f"/api/investigations/{inv_id}/patch/generate")
    assert regen_resp.status_code == 200
    assert regen_resp.json()["status"] == "pending_approval"


def test_approve_refuses_to_overwrite_externally_modified_file(
    client: TestClient, patchable_repo: Path
) -> None:
    target_file = patchable_repo / "src" / "calculator.py"
    inv_id = _create_completed_investigation(
        client,
        patchable_repo,
        "calculate_order_total applies discount_rate twice.",
    )

    # Simulate external edit on disk after patch generation
    modified_content = target_file.read_text(encoding="utf-8") + "\n# external edit\n"
    target_file.write_text(modified_content, encoding="utf-8")

    approve_resp = client.post(f"/api/investigations/{inv_id}/approve")
    assert approve_resp.status_code == 409
    assert target_file.read_text(encoding="utf-8") == modified_content


def test_insufficient_evidence_records_not_available_patch(
    client: TestClient, patchable_repo: Path
) -> None:
    inv_id = _create_completed_investigation(
        client,
        patchable_repo,
        "nonexistent_hyperdrive_module crashes with plasma_underflow.",
    )

    patch_resp = client.get(f"/api/investigations/{inv_id}/patch")
    assert patch_resp.status_code == 200
    patch = patch_resp.json()
    assert patch["status"] == "not_available"
    assert patch["unified_diff"] == ""
    assert client.post(f"/api/investigations/{inv_id}/approve").status_code == 404
