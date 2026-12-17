"""Targeted regression tests for feedback-to-retraining workflow, AST roles, and search parsing."""

from pathlib import Path
from typing import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.agents.bug_investigator import build_workflow_trace, parse_bug_report
from app.core.config import Settings, get_settings
from app.db.database import Base, create_db_engine, get_db, get_session_factory
from app.main import create_app
from app.tools.base import ToolResult
from app.tools.repo_tools import _analyze_frontend_asset, _analyze_python_ast


def _build_feedback_workflow_repo(base_dir: Path, *, training_reads_feedback: bool) -> Path:
    """Create a temporary Flask + ML repository with frontend feedback UI, Flask route, persistence, training, prediction, and tests."""
    repo = base_dir / ("fb_connected" if training_reads_feedback else "fb_disconnected")
    (repo / "templates").mkdir(parents=True)
    (repo / "static").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)

    (repo / "templates" / "index.html").write_text(
        "<html><body>\n"
        "<form id='feedback-form' action='/feedback' method='post'>\n"
        "  <input name='message' type='text' />\n"
        "  <button id='feedback-submit' type='submit'>Report Misclassification</button>\n"
        "</form>\n"
        "<script src='/static/feedback.js'></script>\n"
        "</body></html>\n",
        encoding="utf-8",
    )
    (repo / "static" / "feedback.js").write_text(
        "async function submitFeedback(payload) {\n"
        "  return fetch('/feedback', { method: 'POST', body: JSON.stringify(payload) });\n"
        "}\n",
        encoding="utf-8",
    )
    (repo / "feedback_store.py").write_text(
        "import sqlite3\n\n"
        "def save_feedback(message: str, label: str, db_path: str = 'feedback.db') -> None:\n"
        "    if not message.strip():\n"
        "        raise ValueError('Message required')\n"
        "    conn = sqlite3.connect(db_path)\n"
        "    cur = conn.cursor()\n"
        "    cur.execute('CREATE TABLE IF NOT EXISTS feedback (msg TEXT, label TEXT)')\n"
        "    cur.execute('INSERT INTO feedback VALUES (?, ?)', (message, label))\n"
        "    conn.commit()\n\n"
        "def load_feedback(db_path: str = 'feedback.db') -> list:\n"
        "    conn = sqlite3.connect(db_path)\n"
        "    return conn.execute('SELECT msg, label FROM feedback').fetchall()\n",
        encoding="utf-8",
    )

    if training_reads_feedback:
        train_code = (
            "import joblib\n"
            "from feedback_store import load_feedback\n\n"
            "def evaluate_model(model, X_test, y_test):\n"
            "    preds = model.predict(X_test)\n"
            "    return accuracy_score(y_test, preds)\n\n"
            "def train_model(dataset_path: str = 'dataset.csv'):\n"
            "    extra = load_feedback('feedback.db')\n"
            "    model = {'extra': len(extra)}\n"
            "    preds = model.predict(dataset_path)\n"
            "    score = accuracy_score([], preds)\n"
            "    joblib.dump(model, 'models/spam_model.pkl')\n"
            "    joblib.dump({'vocab': 1}, 'models/vectorizer.pkl')\n"
            "    return score\n"
        )
    else:
        train_code = (
            "import joblib\n\n"
            "def evaluate_model(model, X_test, y_test):\n"
            "    preds = model.predict(X_test)\n"
            "    return accuracy_score(y_test, preds)\n\n"
            "def train_model(dataset_path: str = 'dataset.csv'):\n"
            "    model = {'dataset': dataset_path}\n"
            "    preds = model.predict(dataset_path)\n"
            "    score = accuracy_score([], preds)\n"
            "    joblib.dump(model, 'models/spam_model.pkl')\n"
            "    joblib.dump({'vocab': 1}, 'models/vectorizer.pkl')\n"
            "    return score\n"
        )
    (repo / "train_model.py").write_text(train_code, encoding="utf-8")

    (repo / "predictor.py").write_text(
        "import joblib\n\n"
        "def load_artifacts():\n"
        "    model = joblib.load('models/spam_model.pkl')\n"
        "    vec = joblib.load('models/vectorizer.pkl')\n"
        "    return model, vec\n\n"
        "def predict_spam(text: str) -> str:\n"
        "    model, vec = load_artifacts()\n"
        "    return model.predict(vec.transform([text]))[0]\n",
        encoding="utf-8",
    )
    (repo / "app.py").write_text(
        "from flask import Flask, jsonify, render_template, request\n"
        "from feedback_store import save_feedback\n"
        "from predictor import predict_spam\n\n"
        "app = Flask(__name__)\n\n"
        "@app.route('/', methods=['GET'])\n"
        "def home():\n"
        "    return render_template('index.html')\n\n"
        "@app.route('/feedback', methods=['POST'])\n"
        "def submit_feedback_route():\n"
        "    data = request.get_json() or {}\n"
        "    save_feedback(data.get('message', ''), data.get('label', 'spam'))\n"
        "    return jsonify({'ok': True})\n\n"
        "@app.route('/predict', methods=['POST'])\n"
        "def predict_route():\n"
        "    text = (request.get_json() or {}).get('text', '')\n"
        "    return jsonify({'label': predict_spam(text)})\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_feedback_workflow.py").write_text(
        "from feedback_store import save_feedback\n"
        "from predictor import predict_spam\n\n"
        "def test_feedback_and_predict() -> None:\n"
        "    assert callable(save_feedback)\n"
        "    assert callable(predict_spam)\n",
        encoding="utf-8",
    )
    return repo


@pytest.fixture()
def test_client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_path = tmp_path / "feedback_regression.db"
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


def test_search_parser_ignores_capitalized_instruction_words() -> None:
    prompt = (
        "Latest task: Evaluate the Current feedback workflow, Modify nothing yet, "
        "and Actually verify whether `train_model` in `train_model.py`, `SpamClassifier`, "
        "`/feedback`, and ValueError work properly."
    )
    parsed = parse_bug_report(prompt)

    lowered_kw = {kw.lower() for kw in parsed.keywords}
    lowered_id = {ident.lower() for ident in parsed.identifiers}

    for word in ("latest", "evaluate", "current", "modify", "actually"):
        assert word not in lowered_kw
        assert word not in lowered_id

    assert "train_model" in parsed.identifiers
    assert "SpamClassifier" in parsed.identifiers
    assert "train_model.py" in parsed.filenames
    assert "/feedback" in parsed.routes
    assert "ValueError" in parsed.error_messages


def test_ast_role_classification_separates_training_evaluation_loading_and_prediction() -> None:
    code = (
        "def train_model(X, y):\n"
        "    model.fit(X, y)\n"
        "    preds = model.predict(X)\n"
        "    acc = accuracy_score(y, preds)\n"
        "    joblib.dump(model, 'model.pkl')\n"
        "    return acc\n\n"
        "def evaluate_model(model, X_test, y_test):\n"
        "    preds = model.predict(X_test)\n"
        "    return accuracy_score(y_test, preds)\n\n"
        "def load_artifacts():\n"
        "    return joblib.load('model.pkl')\n\n"
        "def predict_spam(text):\n"
        "    return model.predict([text])[0]\n"
    )
    ast_info = _analyze_python_ast(code, file_path="pipeline.py")
    roles = {fn["name"]: fn["workflow_role"] for fn in ast_info["functions"]}

    assert roles["train_model"] == "model_training"
    assert roles["evaluate_model"] == "model_evaluation"
    assert roles["load_artifacts"] == "model_loading"
    assert roles["predict_spam"] == "prediction"


def test_feedback_to_retraining_workflow_map_detects_disconnect_and_builds_complete_trace(
    test_client: TestClient, tmp_path: Path
) -> None:
    repo = _build_feedback_workflow_repo(tmp_path, training_reads_feedback=False)
    project = test_client.post("/api/projects", json={"repo_path": str(repo)}).json()

    resp = test_client.post(
        "/api/investigations",
        json={
            "project_id": project["id"],
            "bug_report": (
                "Latest issue: Evaluate why `/feedback` submissions do not update `train_model` "
                "or `predict_spam` in the Current repository."
            ),
        },
    )
    assert resp.status_code == 201
    inv_id = resp.json()["id"]

    timeline = test_client.get(f"/api/investigations/{inv_id}/timeline").json()
    trace_events = [ev for ev in timeline if ev["event_type"] == "execution_path_traced"]
    assert trace_events
    details = trace_events[0]["details"]
    wf_map = details["workflow_map"]

    # Epistemic separation in trace details
    assert len(details["imports"]) >= 1
    assert len(details["direct_calls"]) >= 1
    assert len(details["inferred_relationships"]) >= 1
    assert len(details["unverified_assumptions"]) >= 1

    # Complete workflow stages verified
    assert any(item.get("target_url") == "/feedback" for item in wf_map["frontend_submission"])
    assert any("/feedback" in item.get("routes", []) for item in wf_map["backend_routes"])
    assert any(item.get("function") == "save_feedback" for item in wf_map["validation_and_persistence"])
    assert wf_map["feedback_to_training_link"]["connected"] is False
    assert any(
        "spam_model.pkl" in " ".join(item.get("artifacts", []))
        for item in wf_map["model_and_vectorizer_saving"]
    )
    assert any(
        "vectorizer.pkl" in " ".join(item.get("artifacts", []))
        for item in wf_map["prediction_loading"]
    )
    assert any(item.get("file_path") == "tests/test_feedback_workflow.py" for item in wf_map["connected_tests"])


def test_feedback_connected_to_training_produces_workflow_map_even_with_insufficient_hypothesis(
    test_client: TestClient, tmp_path: Path
) -> None:
    repo = _build_feedback_workflow_repo(tmp_path, training_reads_feedback=True)
    project = test_client.post("/api/projects", json={"repo_path": str(repo)}).json()

    resp = test_client.post(
        "/api/investigations",
        json={
            "project_id": project["id"],
            "bug_report": "Evaluate the `/feedback` to `train_model` and `predict_spam` workflow.",
        },
    )
    assert resp.status_code == 201
    inv_id = resp.json()["id"]

    detail = test_client.get(f"/api/investigations/{inv_id}").json()
    # Exploratory clean workflow -> no speculative root cause, insufficient confidence
    assert detail["hypothesis"] is None
    assert detail["confidence_level"] == "insufficient"

    # Workflow map is STILL produced and confirms static feedback connection in train_model.py
    timeline = test_client.get(f"/api/investigations/{inv_id}/timeline").json()
    trace_events = [ev for ev in timeline if ev["event_type"] == "execution_path_traced"]
    assert trace_events
    wf_map = trace_events[0]["details"]["workflow_map"]
    assert wf_map["feedback_to_training_link"]["connected"] is True
    assert any("load_feedback" in item for item in wf_map["feedback_to_training_link"]["evidence"])


def test_ast_distinguishes_json_dump_feedback_eval_and_multiline_post() -> None:
    app_code = (
        "import os, json, pickle\n"
        "FEEDBACK_FILE = os.environ.get('FEEDBACK_FILE', 'user_feedback.json')\n\n"
        "def is_retrain_authorized():\n"
        "    return True\n\n"
        "def save_feedback(msg):\n"
        "    with open(FEEDBACK_FILE, 'w') as f:\n"
        "        json.dump([{'text': msg}], f)\n"
    )
    eval_code = (
        "import json\n"
        "def evaluate_model(model, X_test, y_test):\n"
        "    preds = model.predict(X_test)\n"
        "    with open('model_metrics.json', 'w') as f:\n"
        "        json.dump({'acc': 1.0}, f)\n"
        "    return preds\n"
    )
    train_code = (
        "import json, pickle\n"
        "def train_model():\n"
        "    with open('user_feedback.json', 'r') as f:\n"
        "        fb = json.load(f)\n"
        "    print('Model saved: spam_detector_model.pkl')\n"
        "    with open('spam_detector_model.pkl', 'wb') as f:\n"
        "        pickle.dump({}, f)\n"
    )
    html_code = (
        "<script>\n"
        "  fetch('/feedback', {\n"
        "    method: 'POST',\n"
        "    headers: {'Content-Type': 'application/json'}\n"
        "  });\n"
        "</script>\n"
    )

    app_ast = _analyze_python_ast(app_code, file_path="app.py")
    eval_ast = _analyze_python_ast(eval_code, file_path="model_evaluation.py")
    train_ast = _analyze_python_ast(train_code, file_path="train_model.py")
    html_sig = _analyze_frontend_asset(html_code, file_path="templates/result.html")

    app_roles = {fn["name"]: fn["workflow_role"] for fn in app_ast["functions"]}
    eval_roles = {fn["name"]: fn["workflow_role"] for fn in eval_ast["functions"]}
    train_roles = {fn["name"]: fn["workflow_role"] for fn in train_ast["functions"]}

    assert app_roles["is_retrain_authorized"] == "helper"
    assert app_roles["save_feedback"] == "persistence"
    assert "user_feedback.json" in app_ast["artifact_literals"]
    assert eval_roles["evaluate_model"] == "model_evaluation"
    assert train_roles["train_model"] == "model_training"
    assert "spam_detector_model.pkl" in train_ast["artifact_literals"]
    assert "Model saved: spam_detector_model.pkl" not in train_ast["artifact_literals"]
    assert html_sig["requests"] == [
        {"line": 2, "url": "/feedback", "method": "POST", "client": "fetch"}
    ]

    trace = build_workflow_trace(
        [
            ToolResult("inspect_code", True, "", file_path="app.py", data={"ast": app_ast, "frontend_signals": {"parsed": False}}),
            ToolResult("inspect_code", True, "", file_path="train_model.py", data={"ast": train_ast, "frontend_signals": {"parsed": False}}),
        ]
    )
    assert trace.workflow_map["feedback_to_training_link"]["connected"] is True
