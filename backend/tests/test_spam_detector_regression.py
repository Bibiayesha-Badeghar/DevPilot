"""Regression tests modeled on real-world Spam Detector Flask/ML repository patterns."""

from pathlib import Path
from typing import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.agents.bug_investigator import parse_bug_report
from app.core.config import Settings, get_settings
from app.db.database import Base, create_db_engine, get_db, get_session_factory
from app.main import create_app


def _build_spam_detector_repo(base_dir: Path, *, artifact_mismatch: bool = False) -> Path:
    """Create a temporary Flask + ML Spam Detector repository."""
    repo = base_dir / ("spam_detector_mismatch" if artifact_mismatch else "spam_detector_clean")
    (repo / "spam_detector").mkdir(parents=True)
    (repo / "templates").mkdir(parents=True)
    (repo / "static").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)

    (repo / "README.md").write_text(
        "# Spam Detector\nSpam prediction workflow using Flask, spam classifier, and SQLite.\n",
        encoding="utf-8",
    )

    # Incidental HTML/CSS saturated with generic domain words ("spam", "predict", "classifier")
    (repo / "templates" / "index.html").write_text(
        "<html><body>\n"
        "<h1>Spam Detector</h1>\n"
        "<p>Spam prediction workflow for spam email detection.</p>\n"
        "<p>Submit text to predict spam or ham using the spam classifier.</p>\n"
        "<p>Spam result appears below after spam prediction completes.</p>\n"
        "<form action='/predict' method='post'><textarea name='message'></textarea></form>\n"
        "</body></html>\n",
        encoding="utf-8",
    )
    (repo / "static" / "style.css").write_text(
        "/* spam detector prediction UI styles */\n"
        ".spam-badge { color: red; } /* spam */\n"
        ".spam-form { margin: 1rem; } /* predict spam */\n",
        encoding="utf-8",
    )

    train_artifact = "models/spam_v2.pkl" if artifact_mismatch else "models/spam_model.pkl"
    load_artifact = "models/legacy_classifier.pkl" if artifact_mismatch else "models/spam_model.pkl"

    (repo / "spam_detector" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "spam_detector" / "model_store.py").write_text(
        "import joblib\n\n"
        "def load_spam_model():\n"
        f"    return joblib.load('{load_artifact}')\n",
        encoding="utf-8",
    )
    (repo / "spam_detector" / "train.py").write_text(
        "import joblib\n\n"
        "def train_classifier(samples, labels):\n"
        "    model = {'samples': len(samples)}\n"
        f"    joblib.dump(model, '{train_artifact}')\n"
        "    return model\n",
        encoding="utf-8",
    )
    (repo / "spam_detector" / "persistence.py").write_text(
        "import sqlite3\n\n"
        "def record_prediction(db_path: str, text: str, label: str) -> list:\n"
        "    conn = sqlite3.connect(db_path)\n"
        "    cur = conn.cursor()\n"
        "    cur.execute('CREATE TABLE IF NOT EXISTS logs (msg TEXT, label TEXT)')\n"
        "    cur.execute('INSERT INTO logs VALUES (?, ?)', (text, label))\n"
        "    conn.commit()\n"
        "    return [text, label]\n",
        encoding="utf-8",
    )
    (repo / "spam_detector" / "predictor.py").write_text(
        "from spam_detector.model_store import load_spam_model\n"
        "from spam_detector.persistence import record_prediction\n\n"
        "def clean_text(raw: str) -> str:\n"
        "    return ' '.join(raw.strip().lower().split())\n\n"
        "def predict_spam(subject: str, body: str, db_path: str = 'logs.db') -> str:\n"
        "    # Legitimate repeated calls on independent inputs\n"
        "    norm_subject = clean_text(subject)\n"
        "    norm_body = clean_text(body)\n"
        "    model = load_spam_model()\n"
        "    label = 'spam' if 'free' in f'{norm_subject} {norm_body}' else 'ham'\n"
        "    record_prediction(db_path, norm_body, label)\n"
        "    return label\n",
        encoding="utf-8",
    )
    (repo / "app.py").write_text(
        "from flask import Flask, render_template, request\n"
        "from spam_detector.predictor import predict_spam\n\n"
        "app = Flask(__name__)\n\n"
        "@app.route('/predict', methods=['POST'])\n"
        "def predict_route():\n"
        "    subject = request.form.get('subject', '')\n"
        "    body = request.form.get('body', '')\n"
        "    if not body:\n"
        "        return render_template('index.html', error='Empty message')\n"
        "    result = predict_spam(subject, body)\n"
        "    return render_template('index.html', prediction=result)\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_predictor.py").write_text(
        "from spam_detector.predictor import predict_spam\n\n"
        "def test_predict_spam_classifies_ham() -> None:\n"
        "    assert predict_spam('Meeting', 'Agenda attached') == 'ham'\n",
        encoding="utf-8",
    )
    return repo


@pytest.fixture()
def test_client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_path = tmp_path / "spam_regression.db"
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


def test_bug_report_parser_excludes_instruction_words_and_preserves_technical_tokens() -> None:
    report = (
        "Investigate the complete spam prediction workflow in the following repository. "
        "Check why `predict_spam` in `app.py` via `/predict` raises ValueError "
        "and should classify promotional emails as spam."
    )
    parsed = parse_bug_report(report)

    lowered_kw = {kw.lower() for kw in parsed.keywords}
    for generic_word in ("investigate", "complete", "following", "repository", "check", "workflow"):
        assert generic_word not in lowered_kw

    assert "predict_spam" in parsed.identifiers
    assert "app.py" in parsed.filenames
    assert "/predict" in parsed.routes
    assert "ValueError" in parsed.error_messages
    assert parsed.expected_behavior is not None


def test_html_css_matches_do_not_outrank_python_and_benign_repeats_not_flagged_as_bugs(
    test_client: TestClient, tmp_path: Path
) -> None:
    repo = _build_spam_detector_repo(tmp_path, artifact_mismatch=False)
    project = test_client.post("/api/projects", json={"repo_path": str(repo)}).json()

    resp = test_client.post(
        "/api/investigations",
        json={
            "project_id": project["id"],
            "bug_report": (
                "Investigate the complete spam prediction workflow in the following repository. "
                "Check why predict_route on /predict returns unexpected spam classification."
            ),
        },
    )
    assert resp.status_code == 201
    inv_id = resp.json()["id"]

    detail = test_client.get(f"/api/investigations/{inv_id}").json()
    assert detail["status"] == "completed"

    # Python implementation files must outrank HTML/CSS templates
    assert detail["relevant_files"][0].endswith(".py")
    assert "app.py" in detail["relevant_files"]
    if "templates/index.html" in detail["relevant_files"]:
        assert detail["relevant_files"].index("app.py") < detail["relevant_files"].index("templates/index.html")

    # Cross-file workflow tracing followed imports into predictor/model_store/persistence/tests
    assert "spam_detector/predictor.py" in detail["relevant_files"]

    # Clean code with legitimate repeated calls (clean_text x2, cur.execute x2, render_template x2)
    # must NOT be classified as a bug -> insufficient evidence rather than fabricated root cause
    assert detail["hypothesis"] is None
    assert detail["confidence_level"] == "insufficient"

    timeline = test_client.get(f"/api/investigations/{inv_id}/timeline").json()

    rel_events = [ev for ev in timeline if ev["event_type"] == "relevant_files_identified"]
    assert rel_events
    candidates = rel_events[0]["details"]["ranked_candidates"]
    assert all("selection_reason" in cand and cand["selection_reason"] for cand in candidates)

    trace_events = [ev for ev in timeline if ev["event_type"] == "execution_path_traced"]
    assert trace_events
    trace_details = trace_events[0]["details"]
    assert len(trace_details["direct_calls"]) >= 1
    assert any(
        "Static AST" in note and "not executed" in note
        for note in trace_details["unverified_assumptions"]
    )

    # Verify benign repeated calls are explicitly separated from suspicious chained calls
    ast_by_file = {item["file_path"]: item for item in trace_details["ast_summaries"]}
    assert ast_by_file["spam_detector/predictor.py"]["repeated_calls"] == []
    assert any(
        item["callee"] == "clean_text"
        for item in ast_by_file["spam_detector/predictor.py"]["benign_repeated_calls"]
    )

    # Evidence records retain accurate file paths and line numbers without duplicate line spam
    evidence = test_client.get(f"/api/investigations/{inv_id}/evidence").json()
    observed_search = [
        ev for ev in evidence if ev["epistemic_category"] == "observed_evidence" and ev["file_path"]
    ]
    assert len(observed_search) >= 1
    assert all(ev["line_start"] is not None and ev["line_start"] >= 1 for ev in observed_search)


def test_cross_file_artifact_mismatch_produces_cited_hypothesis_with_alternatives(
    test_client: TestClient, tmp_path: Path
) -> None:
    repo = _build_spam_detector_repo(tmp_path, artifact_mismatch=True)
    project = test_client.post("/api/projects", json={"repo_path": str(repo)}).json()

    resp = test_client.post(
        "/api/investigations",
        json={
            "project_id": project["id"],
            "bug_report": (
                "Investigate predict_spam and train_classifier in the repository: "
                "new model training does not change /predict classification results."
            ),
        },
    )
    assert resp.status_code == 201
    inv_id = resp.json()["id"]

    detail = test_client.get(f"/api/investigations/{inv_id}").json()
    assert detail["status"] == "completed"
    assert detail["confidence_level"] == "medium"
    assert detail["hypothesis"] is not None
    assert "spam_v2.pkl" in detail["hypothesis"]
    assert "legacy_classifier.pkl" in detail["hypothesis"]
    assert "Alternative explanation" in detail["hypothesis"]
    assert detail["hypothesis_verified"] is False
