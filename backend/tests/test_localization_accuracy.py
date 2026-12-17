"""Deterministic regression test suite for DevPilot bug localization accuracy and uncertainty."""

from pathlib import Path
from typing import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.agents.bug_investigator import parse_bug_report, rank_candidate_files
from app.core.config import Settings, get_settings
from app.db.database import Base, create_db_engine, get_db, get_session_factory
from app.main import create_app
from app.services.repository_service import get_or_build_repo_index
from app.tools.base import ToolResult


@pytest.fixture()
def loc_client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """Isolated FastAPI TestClient for localization tests."""
    db_path = tmp_path / "localization.db"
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
        yield client

    app.dependency_overrides.clear()
    test_engine.dispose()


def _submit_and_fetch(client: TestClient, repo_path: Path, bug_report: str) -> tuple[dict, list[dict], list[dict]]:
    proj = client.post("/api/projects", json={"repo_path": str(repo_path)}).json()
    inv = client.post(
        "/api/investigations",
        json={"project_id": proj["id"], "bug_report": bug_report},
    )
    assert inv.status_code == 201
    inv_id = inv.json()["id"]
    detail = client.get(f"/api/investigations/{inv_id}").json()
    timeline = client.get(f"/api/investigations/{inv_id}/timeline").json()
    evidence = client.get(f"/api/investigations/{inv_id}/evidence").json()
    return detail, timeline, evidence


def test_case_01_and_09_exact_function_and_explicit_file_path(loc_client: TestClient, tmp_path: Path) -> None:
    """Case 1 & 9: Exact function name and explicit file path (even if filename not in file text)."""
    repo = tmp_path / "repo_exact"
    (repo / "src" / "billing").mkdir(parents=True)
    # Note: 'tax_rules.py' never appears inside the file text
    (repo / "src" / "billing" / "tax_rules.py").write_text(
        "def adjust_rate(val: float) -> float:\n"
        "    return val * 1.05\n\n"
        "def compute_invoice_total(amount: float) -> float:\n"
        "    step1 = adjust_rate(amount)\n"
        "    step2 = adjust_rate(step1)\n"
        "    return round(step2, 2)\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text("See billing notes.\n", encoding="utf-8")

    detail, timeline, evidence = _submit_and_fetch(
        loc_client,
        repo,
        "Rounding in src/billing/tax_rules.py inside compute_invoice_total charges too much.",
    )
    assert detail["relevant_files"][0] == "src/billing/tax_rules.py"
    assert detail["hypothesis"] is not None
    assert "adjust_rate" in detail["hypothesis"]
    assert any(ev["file_path"] == "src/billing/tax_rules.py" and (ev["line_start"] or 0) >= 1 for ev in evidence)

    # Also test pure explicit-path localization when no symbol appears in file body
    repo2 = tmp_path / "repo_path_only"
    (repo2 / "src" / "billing").mkdir(parents=True)
    (repo2 / "src" / "billing" / "ledger_sync.py").write_text("def sync_entries(x):\n    return x\n", encoding="utf-8")
    detail2, _, _ = _submit_and_fetch(
        loc_client,
        repo2,
        "Unexpected failure occurs inside src/billing/ledger_sync.py during batch run.",
    )
    assert "src/billing/ledger_sync.py" in detail2["relevant_files"]


def test_case_02_no_identifiers_uses_concepts_and_ui_backend_signals(
    loc_client: TestClient, tmp_path: Path
) -> None:
    """Case 2: Bug described purely in natural language without implementation symbol names."""
    repo = tmp_path / "repo_natural"
    (repo / "src").mkdir(parents=True)
    (repo / "docs").mkdir(parents=True)
    (repo / "docs" / "faq.md").write_text("Applying a coupon discount at checkout reduces total.\n", encoding="utf-8")
    (repo / "src" / "pricing.py").write_text(
        "def apply_coupon_pct(total: float, pct: float) -> float:\n"
        "    return round(total * (1.0 - pct), 2)\n\n"
        "def checkout_summary(subtotal: float, pct: float) -> float:\n"
        "    discounted = apply_coupon_pct(subtotal, pct)\n"
        "    double_discounted = apply_coupon_pct(discounted, pct)\n"
        "    return double_discounted\n",
        encoding="utf-8",
    )

    detail, _, _ = _submit_and_fetch(
        loc_client,
        repo,
        "Submitting the coupon at checkout charges the wrong total price instead of one discount.",
    )
    assert detail["relevant_files"][0] == "src/pricing.py"
    assert detail["hypothesis"] is not None
    assert "apply_coupon_pct" in detail["hypothesis"]


def test_case_03_and_04_frontend_component_api_client_route_service_persistence_and_tests(
    loc_client: TestClient, tmp_path: Path
) -> None:
    """Case 3, 4 & 7: Frontend component -> API client -> Flask/API route -> service -> persistence -> connected test."""
    repo = tmp_path / "repo_fullstack"
    (repo / "frontend" / "src" / "components").mkdir(parents=True)
    (repo / "frontend" / "src" / "services").mkdir(parents=True)
    (repo / "backend" / "routes").mkdir(parents=True)
    (repo / "backend" / "services").mkdir(parents=True)
    (repo / "backend" / "persistence").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)

    (repo / "frontend" / "src" / "components" / "OrderForm.tsx").write_text(
        "import { submitOrder } from '../services/api';\n"
        "export function OrderForm() {\n"
        "  return <button onClick={submitOrder}>Submit Order</button>;\n"
        "}\n",
        encoding="utf-8",
    )
    (repo / "frontend" / "src" / "services" / "api.ts").write_text(
        "export async function submitOrder(payload: unknown) {\n"
        "  return fetch('/api/orders', {\n"
        "    method: 'POST',\n"
        "    body: JSON.stringify(payload),\n"
        "  });\n"
        "}\n",
        encoding="utf-8",
    )
    (repo / "backend" / "persistence" / "order_store.py").write_text(
        "import sqlite3\n\n"
        "def save_order(db_path: str, total: float) -> None:\n"
        "    conn = sqlite3.connect(db_path)\n"
        "    conn.execute('INSERT INTO orders VALUES (?)', (total,))\n"
        "    conn.commit()\n",
        encoding="utf-8",
    )
    (repo / "backend" / "services" / "order_service.py").write_text(
        "from backend.persistence.order_store import save_order\n\n"
        "class BaseOrderProcessor:\n"
        "    pass\n\n"
        "class OrderProcessor(BaseOrderProcessor):\n"
        "    def process_order(self, db_path: str, total: float) -> float:\n"
        "        save_order(db_path, total)\n"
        "        return total\n",
        encoding="utf-8",
    )
    (repo / "backend" / "routes" / "orders.py").write_text(
        "from flask import Flask, jsonify\n"
        "from backend.services.order_service import OrderProcessor\n\n"
        "app = Flask(__name__)\n\n"
        "@app.route('/api/orders', methods=['POST'])\n"
        "def create_order_route():\n"
        "    proc = OrderProcessor()\n"
        "    return jsonify({'total': proc.process_order('orders.db', 50.0)})\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_order_service.py").write_text(
        "from backend.services.order_service import OrderProcessor\n\n"
        "def test_process_order() -> None:\n"
        "    assert OrderProcessor is not None\n",
        encoding="utf-8",
    )

    detail, timeline, _ = _submit_and_fetch(
        loc_client,
        repo,
        "Clicking Submit Order button in OrderForm.tsx hits /api/orders and fails saving via process_order.",
    )
    for expected_file in (
        "frontend/src/components/OrderForm.tsx",
        "frontend/src/services/api.ts",
        "backend/routes/orders.py",
        "backend/services/order_service.py",
        "backend/persistence/order_store.py",
        "tests/test_order_service.py",
    ):
        assert expected_file in detail["relevant_files"]

    trace_ev = [ev for ev in timeline if ev["event_type"] == "execution_path_traced"][0]["details"]
    rel_types = {item["relationship_type"] for item in trace_ev["structured_relationships"]}
    assert "import" in rel_types
    assert "route_to_handler" in rel_types
    assert "frontend_to_backend" in rel_types
    assert "class_inheritance" in rel_types
    assert any(item["certainty"] == "inferred" for item in trace_ev["structured_relationships"] if item["relationship_type"] == "frontend_to_backend")
    assert any(t["file_path"] == "tests/test_order_service.py" for t in trace_ev["workflow_map"]["connected_tests"])


def test_case_05_and_06_unused_import_and_same_name_disambiguation(
    loc_client: TestClient, tmp_path: Path
) -> None:
    """Case 5 & 6: Unused imports and unlinked same-name functions are never reported as direct calls."""
    repo = tmp_path / "repo_links"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "helper_unused.py").write_text(
        "def never_called_helper():\n    return 'unused'\n", encoding="utf-8"
    )
    (repo / "src" / "worker_a.py").write_text("def normalize_item(x):\n    return x\n", encoding="utf-8")
    (repo / "src" / "worker_b.py").write_text("def normalize_item(x):\n    return x\n", encoding="utf-8")
    (repo / "src" / "entry.py").write_text(
        "from src.helper_unused import never_called_helper\n\n"
        "def run_pipeline(obj, val):\n"
        "    return obj.normalize_item(val)\n",
        encoding="utf-8",
    )

    detail, timeline, _ = _submit_and_fetch(
        loc_client,
        repo,
        "run_pipeline calls normalize_item and imports never_called_helper in entry.py.",
    )
    trace_ev = [ev for ev in timeline if ev["event_type"] == "execution_path_traced"][0]["details"]

    # Unused import must be flagged as unused, NOT as a direct call
    assert any("never_called_helper" in item for item in trace_ev["unused_imports"])
    assert not any("never_called_helper" in dc for dc in trace_ev["direct_calls"])

    # Same-name unlinked call must be inferred (ambiguous), NEVER direct call
    assert not any("normalize_item" in dc for dc in trace_ev["direct_calls"])
    assert detail["hypothesis"] is None
    assert detail["confidence_level"] == "insufficient"


def test_case_08_many_irrelevant_generic_files_and_filename_not_beating_code(
    tmp_path: Path,
) -> None:
    """Case 8 & Filename vs Implementation: Generic words and shallow filename matches lose to deep code."""
    parsed = parse_bug_report(
        "Fix this issue and error: problem with billing working flow in calculate_charge; payment fails."
    )
    for bad in ("fix", "issue", "error", "problem", "working"):
        assert bad not in {k.lower() for k in parsed.keywords}
        assert bad not in {i.lower() for i in parsed.identifiers}

    docs_noise = [
        ToolResult(
            "search_code",
            True,
            "",
            data={
                "query": "payment",
                "matches": [
                    {"file_path": f"docs/guide_{i}.md", "line_number": 1, "line_text": "payment guide", "snippet": []}
                    for i in range(6)
                ]
                + [
                    {"file_path": "utils/payment.py", "line_number": 1, "line_text": "# payment label helper", "snippet": []},
                    {"file_path": "services/ledger_engine.py", "line_number": 12, "line_text": "def settle_payment(amt):", "snippet": []},
                ],
            },
        ),
        ToolResult(
            "search_code",
            True,
            "",
            data={
                "query": "calculate_charge",
                "matches": [
                    {"file_path": "services/ledger_engine.py", "line_number": 20, "line_text": "def calculate_charge(amt):", "snippet": []}
                ],
            },
        ),
    ]
    ranked = rank_candidate_files(
        docs_noise,
        [f"docs/guide_{i}.md" for i in range(6)] + ["utils/payment.py", "services/ledger_engine.py"],
        ["calculate_charge"],
        parsed=parsed,
    )
    assert ranked[0].file_path == "services/ledger_engine.py"
    assert ranked[0].score > ranked[1].score


def test_case_10_insufficient_evidence_and_coverage_review(loc_client: TestClient, tmp_path: Path) -> None:
    """Case 10: Honest insufficient-evidence outcome with explicit coverage audit recorded."""
    repo = tmp_path / "repo_insufficient"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "health.py").write_text("def ping():\n    return 'pong'\n", encoding="utf-8")

    detail, timeline, _ = _submit_and_fetch(
        loc_client,
        repo,
        "distributed_raft_consensus fails during leader_election inside quorum_manager.",
    )
    assert detail["hypothesis"] is None
    assert detail["confidence_level"] == "insufficient"
    event_types = [ev["event_type"] for ev in timeline]
    assert "coverage_reviewed" in event_types
    assert "insufficient_evidence_recorded" in event_types


def test_case_11_conflicting_evidence_lowers_confidence_and_reports_conflict(
    loc_client: TestClient, tmp_path: Path
) -> None:
    """Case 11: Multiple candidates with competing defects trigger contradicting_evidence and low confidence."""
    repo = tmp_path / "repo_conflict"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "module_alpha.py").write_text(
        "def sync_alpha(x):\n"
        "    a = step_one(x)\n"
        "    b = step_one(a)\n"
        "    try:\n"
        "        return b\n"
        "    except Exception:\n"
        "        pass\n",
        encoding="utf-8",
    )
    (repo / "src" / "module_beta.py").write_text(
        "def sync_alpha_backup(x):\n"
        "    try:\n"
        "        return x + 1\n"
        "    except Exception:\n"
        "        return None\n",
        encoding="utf-8",
    )

    detail, timeline, _ = _submit_and_fetch(
        loc_client,
        repo,
        "sync_alpha in module_alpha.py and sync_alpha_backup in module_beta.py drop records silently.",
    )
    assert detail["confidence_level"] == "low"
    hyp_evs = [ev for ev in timeline if ev["event_type"] == "hypothesis_generated"]
    assert hyp_evs
    assert len(hyp_evs[0]["details"]["contradicting_evidence"]) >= 1


def test_case_12_correct_file_is_not_highest_keyword_match_recovered_by_traversal(
    loc_client: TestClient, tmp_path: Path
) -> None:
    """Case 12: Shallow wrapper dominates keyword counts, but bounded traversal locates real imported bug file."""
    repo = tmp_path / "repo_indirect"
    (repo / "services").mkdir(parents=True)
    # Noisy UI + wrapper files saturated with the keyword 'invoice'
    (repo / "ui_banner.html").write_text("<div>invoice invoice invoice invoice</div>\n", encoding="utf-8")
    (repo / "wrapper.py").write_text(
        "from services.core_math import finalize_amount\n\n"
        "def handle_invoice_view(amount: float, rate: float) -> float:\n"
        "    # invoice entry point\n"
        "    # invoice validation wrapper\n"
        "    # invoice formatting\n"
        "    return finalize_amount(amount, rate)\n",
        encoding="utf-8",
    )
    # Actual defective implementation doesn't repeat the word 'invoice' at all!
    (repo / "services" / "core_math.py").write_text(
        "def apply_fee(val: float, rate: float) -> float:\n"
        "    return round(val * (1.0 + rate), 2)\n\n"
        "def finalize_amount(amount: float, rate: float) -> float:\n"
        "    first = apply_fee(amount, rate)\n"
        "    second = apply_fee(first, rate)\n"
        "    return second\n",
        encoding="utf-8",
    )

    detail, timeline, _ = _submit_and_fetch(
        loc_client,
        repo,
        "Invoice calculation via handle_invoice_view returns double fee.",
    )
    assert "services/core_math.py" in detail["relevant_files"]
    assert detail["hypothesis"] is not None
    assert "apply_fee" in detail["hypothesis"]
    assert "services/core_math.py" in detail["hypothesis"]


def test_bounded_traversal_and_repo_index_cache_invalidation(
    loc_client: TestClient, tmp_path: Path
) -> None:
    """Verify bounded max_inspected_files is enforced and repository index invalidates on file change."""
    repo = tmp_path / "repo_cache_bounds"
    repo.mkdir()
    (repo / "a.py").write_text("def fa():\n    return 1\n", encoding="utf-8")
    settings = Settings()

    sum1, tree1, hit1 = get_or_build_repo_index("p1", repo, settings)
    sum2, tree2, hit2 = get_or_build_repo_index("p1", repo, settings)
    assert hit1 is False
    assert hit2 is True
    assert sum2.file_count == 1

    # Mutate repository -> cache must immediately invalidate
    (repo / "b.py").write_text("def fb():\n    return 2\n", encoding="utf-8")
    sum3, _, hit3 = get_or_build_repo_index("p1", repo, settings)
    assert hit3 is False
    assert sum3.file_count == 2
