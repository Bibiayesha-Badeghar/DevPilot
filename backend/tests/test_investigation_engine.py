"""Phase 3 tests for investigation orchestration, tool registry, evidence, and timeline."""

import shutil
from pathlib import Path
from typing import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.database import Base, create_db_engine, get_db, get_session_factory
from app.main import create_app
from app.tools.base import ToolExecutionContext, UnregisteredToolError
from app.tools.repo_tools import create_default_tool_registry


@pytest.fixture()
def buggy_repo(tmp_path: Path) -> Path:
    """Create a temporary Python repository with a realistic duplicate discount bug."""
    repo = tmp_path / "buggy_checkout"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)

    (repo / "README.md").write_text("# Buggy Checkout\n", encoding="utf-8")
    (repo / "src" / "pricing.py").write_text(
        "def apply_percentage_discount(amount: float, rate: float) -> float:\n"
        "    return round(amount * (1.0 - rate), 2)\n",
        encoding="utf-8",
    )
    (repo / "src" / "calculator.py").write_text(
        "from pricing import apply_percentage_discount\n\n"
        "def calculate_order_total(subtotal: float, discount_rate: float, tax_rate: float) -> float:\n"
        "    discounted = apply_percentage_discount(subtotal, discount_rate)\n"
        "    discounted_again = apply_percentage_discount(discounted, discount_rate)\n"
        "    return round(discounted_again * (1.0 + tax_rate), 2)\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_calculator.py").write_text(
        "from src.calculator import calculate_order_total\n\n"
        "def test_discount() -> None:\n"
        "    assert calculate_order_total(100.0, 0.10, 0.10) == 99.0\n",
        encoding="utf-8",
    )
    return repo


@pytest.fixture()
def phase3_env(tmp_path: Path) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    """Provide TestClient and session factory backed by an isolated SQLite database."""
    db_path = tmp_path / "test_phase3.db"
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

    with TestClient(app) as client:
        yield client, TestingSessionLocal

    app.dependency_overrides.clear()
    test_engine.dispose()


def test_tool_registry_enforces_registered_allowlist(tmp_path: Path) -> None:
    registry = create_default_tool_registry()
    assert set(registry.list_tools()) == {"analyze_repository", "inspect_code", "search_code"}

    ctx = ToolExecutionContext(project_id="p1", repo_root=tmp_path, settings=Settings())
    with pytest.raises(UnregisteredToolError):
        registry.invoke("execute_arbitrary_shell", ctx, cmd="whoami")


def test_submit_and_complete_investigation_with_timeline_and_evidence(
    phase3_env: tuple[TestClient, sessionmaker[Session]],
    buggy_repo: Path,
) -> None:
    client, _ = phase3_env
    project = client.post("/api/projects", json={"repo_path": str(buggy_repo)}).json()

    resp = client.post(
        "/api/investigations",
        json={
            "project_id": project["id"],
            "bug_report": (
                "calculate_order_total returns a smaller amount than expected when discount_rate is 0.10. "
                "Expected 99.0 for subtotal 100.0."
            ),
        },
    )
    assert resp.status_code == 201
    created = resp.json()
    inv_id = created["id"]

    # BackgroundTasks executes before TestClient finishes; check persisted final state
    detail = client.get(f"/api/investigations/{inv_id}")
    assert detail.status_code == 200
    data = detail.json()
    assert data["status"] == "completed"
    assert data["progress_percent"] == 100
    assert data["analysis_mode"] == "deterministic_limited"
    assert data["hypothesis_verified"] is False
    assert "src/calculator.py" in data["relevant_files"]
    assert data["hypothesis"] is not None
    assert "apply_percentage_discount" in data["hypothesis"]
    assert data["confidence_level"] == "medium"
    assert len(data["confirmed_facts"]) >= 2
    assert len(data["missing_information"]) >= 1

    # Verify chronological timeline events
    timeline_resp = client.get(f"/api/investigations/{inv_id}/timeline")
    assert timeline_resp.status_code == 200
    timeline = timeline_resp.json()
    assert len(timeline) >= 6
    seq_numbers = [event["sequence_number"] for event in timeline]
    assert seq_numbers == sorted(seq_numbers)
    event_types = [event["event_type"] for event in timeline]
    assert event_types[0] == "investigation_created"
    assert "bug_report_parsed" in event_types
    assert "tool_call" in event_types
    assert "execution_path_traced" in event_types
    assert "hypothesis_generated" in event_types
    assert event_types[-1] == "investigation_completed"

    # Verify evidence records distinguish confirmed_fact and observed_evidence
    evidence_resp = client.get(f"/api/investigations/{inv_id}/evidence")
    assert evidence_resp.status_code == 200
    evidence = evidence_resp.json()
    categories = {item["epistemic_category"] for item in evidence}
    assert "confirmed_fact" in categories
    assert "observed_evidence" in categories
    assert any(
        item["file_path"] == "src/calculator.py" and item["line_start"] is not None
        for item in evidence
    )

    # Verify investigation history listing
    history_resp = client.get("/api/investigations", params={"project_id": project["id"]})
    assert history_resp.status_code == 200
    assert len(history_resp.json()) == 1


def test_insufficient_evidence_sets_insufficient_confidence_without_guessing(
    phase3_env: tuple[TestClient, sessionmaker[Session]],
    buggy_repo: Path,
) -> None:
    client, _ = phase3_env
    project = client.post("/api/projects", json={"repo_path": str(buggy_repo)}).json()

    resp = client.post(
        "/api/investigations",
        json={
            "project_id": project["id"],
            "bug_report": "quantum_flux_capacitor throws telemetry_overflow during hyperdrive sync.",
        },
    )
    assert resp.status_code == 201
    inv_id = resp.json()["id"]

    data = client.get(f"/api/investigations/{inv_id}").json()
    assert data["status"] == "completed"
    assert data["hypothesis"] is None
    assert data["confidence_level"] == "insufficient"
    assert "Insufficient evidence" in data["confidence_explanation"]
    assert len(data["missing_information"]) >= 2

    timeline = client.get(f"/api/investigations/{inv_id}/timeline").json()
    assert any(ev["event_type"] == "insufficient_evidence_recorded" for ev in timeline)


def test_investigation_failure_records_failed_status_and_timeline_event(
    phase3_env: tuple[TestClient, sessionmaker[Session]],
    tmp_path: Path,
) -> None:
    from app.agents.orchestrator import InvestigationOrchestrator
    from app.models.investigation import Investigation
    from app.models.project import Project

    client, SessionFactory = phase3_env
    ephemeral_repo = tmp_path / "ephemeral_repo"
    ephemeral_repo.mkdir()
    (ephemeral_repo / "app.py").write_text("x = 1\n", encoding="utf-8")

    project = client.post("/api/projects", json={"repo_path": str(ephemeral_repo)}).json()

    # Create investigation record directly and delete repo before running orchestrator
    with SessionFactory() as db:
        proj_row = db.get(Project, project["id"])
        assert proj_row is not None
        inv = Investigation(
            project_id=proj_row.id,
            title="Deleted repo test",
            bug_report="calculate_total fails when folder disappears.",
            status="pending",
        )
        db.add(inv)
        db.commit()
        db.refresh(inv)
        inv_id = inv.id

        shutil.rmtree(ephemeral_repo)

        orchestrator = InvestigationOrchestrator(
            db=db,
            registry=create_default_tool_registry(),
            settings=Settings(),
        )
        orchestrator.run(inv_id, str(ephemeral_repo))

    failed_data = client.get(f"/api/investigations/{inv_id}").json()
    assert failed_data["status"] == "failed"
    assert failed_data["error_message"] is not None
    timeline = client.get(f"/api/investigations/{inv_id}/timeline").json()
    assert any(
        ev["event_type"] == "investigation_failed" and ev["status"] == "failed"
        for ev in timeline
    )


def test_investigation_validation_and_not_found_responses(
    phase3_env: tuple[TestClient, sessionmaker[Session]],
    buggy_repo: Path,
) -> None:
    client, _ = phase3_env
    project = client.post("/api/projects", json={"repo_path": str(buggy_repo)}).json()

    # Unknown project returns 404
    missing_proj = client.post(
        "/api/investigations",
        json={"project_id": "non-existent", "bug_report": "Something failed in module x."},
    )
    assert missing_proj.status_code == 404

    # Whitespace-only bug report rejected with 400
    blank_report = client.post(
        "/api/investigations",
        json={"project_id": project["id"], "bug_report": "     "},
    )
    assert blank_report.status_code == 400

    # Missing investigation endpoints return 404
    assert client.get("/api/investigations/missing-id").status_code == 404
    assert client.get("/api/investigations/missing-id/timeline").status_code == 404
    assert client.get("/api/investigations/missing-id/evidence").status_code == 404
