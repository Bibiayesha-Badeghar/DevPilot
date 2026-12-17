"""Phase 4 tests for LLM provider abstraction, tool selection, and fallback handling."""

from pathlib import Path
from typing import Any, Generator

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.database import Base, create_db_engine, get_db, get_session_factory
from app.main import create_app
from app.services.llm.base import (
    BaseLLMProvider,
    LLMProviderError,
    LLMStructuredOutput,
    LLMToolRequest,
    parse_structured_llm_json,
)
from app.services.llm.factory import create_llm_provider, get_llm_provider
from app.services.llm.providers import (
    AnthropicProvider,
    DeterministicFallbackProvider,
    GeminiProvider,
    OpenAICompatibleProvider,
)


class _ScriptedFakeLLMProvider(BaseLLMProvider):
    """Test double simulating multi-step LLM tool selection and conclusion."""

    provider_name = "mock_llm"
    model_name = "mock-debug-v1"

    def __init__(self, responses: list[LLMStructuredOutput | Exception]) -> None:
        self._responses = list(responses)
        self.calls = 0

    def is_available(self) -> bool:
        return True

    def step(self, prompt_context: dict[str, Any]) -> LLMStructuredOutput:
        self.calls += 1
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture()
def sample_bug_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "llm_repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "calculator.py").write_text(
        "def apply_percentage_discount(amount: float, rate: float) -> float:\n"
        "    return round(amount * (1.0 - rate), 2)\n\n"
        "def calculate_order_total(subtotal: float, discount_rate: float) -> float:\n"
        "    first = apply_percentage_discount(subtotal, discount_rate)\n"
        "    second = apply_percentage_discount(first, discount_rate)\n"
        "    return second\n",
        encoding="utf-8",
    )
    return repo


def _build_test_client(
    tmp_path: Path, provider: BaseLLMProvider
) -> tuple[TestClient, Any]:
    db_path = tmp_path / "test_phase4.db"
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
    app.dependency_overrides[get_llm_provider] = lambda: provider
    return TestClient(app), test_engine


def test_factory_selects_provider_or_deterministic_fallback() -> None:
    assert isinstance(create_llm_provider(Settings(llm_api_key="")), DeterministicFallbackProvider)
    assert isinstance(
        create_llm_provider(Settings(llm_api_key="k", llm_provider="gemini")),
        GeminiProvider,
    )
    assert isinstance(
        create_llm_provider(Settings(llm_api_key="k", llm_provider="anthropic")),
        AnthropicProvider,
    )
    assert isinstance(
        create_llm_provider(Settings(llm_api_key="k", llm_provider="openai_compatible")),
        OpenAICompatibleProvider,
    )


def test_parse_structured_llm_json_handles_fences_and_rejects_invalid() -> None:
    fenced = """```json
    {
      "action": "conclude",
      "hypothesis": "Duplicate discount call",
      "confidence_level": "medium",
      "confidence_explanation": "Observed two calls",
      "confirmed_facts": ["File exists"],
      "missing_information": ["Tests not run"],
      "relevant_files": ["src/calculator.py"]
    }
    ```"""
    parsed = parse_structured_llm_json(fenced)
    assert parsed.action == "conclude"
    assert parsed.confidence_level == "medium"

    with pytest.raises(LLMProviderError):
        parse_structured_llm_json("not json at all")

    with pytest.raises(LLMProviderError):
        parse_structured_llm_json('{"action": "unknown_action"}')


def test_gemini_503_transient_retry_and_error_classification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = GeminiProvider(api_key="test-key", model="gemini-2.5-flash")
    attempts = {"count": 0}

    class FakeResponse:
        def __init__(self, status_code: int, body: dict[str, Any]) -> None:
            self.status_code = status_code
            self._body = body
            self.text = str(body)

        def json(self) -> dict[str, Any]:
            return self._body

    def fake_post_recover(self: httpx.Client, url: str, **kwargs: Any) -> FakeResponse:
        attempts["count"] += 1
        if attempts["count"] == 1:
            return FakeResponse(503, {"error": "Model overloaded"})
        return FakeResponse(
            200,
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": '{"action": "conclude", "hypothesis": "Recovered", "confidence_level": "low"}'
                                }
                            ]
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx.Client, "post", fake_post_recover)
    monkeypatch.setattr("app.services.llm.providers.time.sleep", lambda _s: None)
    result = provider.step({"bug_report": "test"})
    assert result.hypothesis == "Recovered"
    assert attempts["count"] == 2

    def fake_post_always_503(self: httpx.Client, url: str, **kwargs: Any) -> FakeResponse:
        return FakeResponse(503, {"error": "Capacity exhausted"})

    monkeypatch.setattr(httpx.Client, "post", fake_post_always_503)
    with pytest.raises(LLMProviderError) as exc_info:
        provider.step({"bug_report": "test"})
    assert exc_info.value.is_transient is True
    assert exc_info.value.status_code == 503


def test_llm_assisted_investigation_records_tools_and_blocks_unregistered(
    tmp_path: Path, sample_bug_repo: Path
) -> None:
    fake_provider = _ScriptedFakeLLMProvider(
        [
            LLMStructuredOutput(
                action="call_tool",
                tool_request=LLMToolRequest(
                    tool_name="search_code",
                    arguments={"query": "calculate_order_total", "limit": 10},
                    reason="Locate target calculation function",
                ),
            ),
            LLMStructuredOutput(
                action="call_tool",
                tool_request=LLMToolRequest(
                    tool_name="run_shell",
                    arguments={"command": "echo pwned"},
                    reason="Attempt disallowed shell tool",
                ),
            ),
            LLMStructuredOutput(
                action="call_tool",
                tool_request=LLMToolRequest(
                    tool_name="inspect_code",
                    arguments={"file_path": "src/calculator.py", "start_line": 1, "end_line": 50},
                    reason="Inspect function body",
                ),
            ),
            LLMStructuredOutput(
                action="conclude",
                hypothesis="calculate_order_total calls apply_percentage_discount twice sequentially.",
                confidence_level="medium",
                confidence_explanation="Directly observed in AST and source lines 5-6.",
                confirmed_facts=["src/calculator.py defines calculate_order_total."],
                missing_information=["Pytest execution has not yet confirmed the fix."],
                relevant_files=["src/calculator.py", "nonexistent/hallucinated.py"],
            ),
        ]
    )

    client, test_engine = _build_test_client(tmp_path, fake_provider)
    with client:
        project = client.post("/api/projects", json={"repo_path": str(sample_bug_repo)}).json()
        resp = client.post(
            "/api/investigations",
            json={
                "project_id": project["id"],
                "bug_report": "calculate_order_total applies discount twice.",
            },
        )
        assert resp.status_code == 201
        inv_id = resp.json()["id"]

        detail = client.get(f"/api/investigations/{inv_id}").json()
        assert detail["status"] == "completed"
        assert detail["analysis_mode"] == "llm_assisted"
        assert detail["llm_provider"] == "mock_llm"
        assert detail["llm_model"] == "mock-debug-v1"
        assert detail["hypothesis_verified"] is False
        # Hallucinated path must be filtered out
        assert detail["relevant_files"] == ["src/calculator.py"]

        timeline = client.get(f"/api/investigations/{inv_id}/timeline").json()
        event_types = [ev["event_type"] for ev in timeline]
        assert "analysis_mode_selected" in event_types
        assert "llm_tool_selected" in event_types
        assert "tool_call_rejected" in event_types
        assert "execution_path_traced" in event_types
        assert event_types[-1] == "investigation_completed"

        rejected = [ev for ev in timeline if ev["event_type"] == "tool_call_rejected"]
        assert rejected[0]["status"] == "failed"
        assert "run_shell" in rejected[0]["description"]

    test_engine.dispose()


def test_llm_transient_failure_falls_back_honestly_to_deterministic_mode(
    tmp_path: Path, sample_bug_repo: Path
) -> None:
    failing_provider = _ScriptedFakeLLMProvider(
        [
            LLMProviderError(
                "Transient model capacity/availability error (HTTP 503).",
                is_transient=True,
                status_code=503,
            )
        ]
    )

    client, test_engine = _build_test_client(tmp_path, failing_provider)
    with client:
        project = client.post("/api/projects", json={"repo_path": str(sample_bug_repo)}).json()
        resp = client.post(
            "/api/investigations",
            json={
                "project_id": project["id"],
                "bug_report": "calculate_order_total returns wrong total with discount.",
            },
        )
        assert resp.status_code == 201
        inv_id = resp.json()["id"]

        detail = client.get(f"/api/investigations/{inv_id}").json()
        assert detail["status"] == "completed"
        assert detail["analysis_mode"] == "deterministic_limited"
        assert detail["llm_provider"] == "deterministic"
        assert any("HTTP 503" in item for item in detail["missing_information"])

        timeline = client.get(f"/api/investigations/{inv_id}/timeline").json()
        event_types = [ev["event_type"] for ev in timeline]
        assert "llm_call_failed" in event_types
        assert "llm_fallback_activated" in event_types
        assert "investigation_completed" in event_types

    test_engine.dispose()
