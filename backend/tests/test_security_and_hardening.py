"""Security, hardening, and resilience regression tests."""

from pathlib import Path
from typing import Any

import httpx
import pytest

from app.agents.bug_investigator import parse_bug_report
from app.agents.orchestrator import InvestigationOrchestrator
from app.agents.patch_generator import PatchGenerator
from app.core.config import Settings
from app.db.database import Base, create_db_engine
from app.models.investigation import Investigation
from app.models.project import Project
from app.security.filters import is_secret_file
from app.services.llm.base import (
    BaseLLMProvider,
    LLMPatchOutput,
    LLMProviderError,
    LLMStructuredOutput,
    LLMToolRequest,
)
from app.services.llm.providers import _post_with_transient_retry
from app.services.search_service import search_repository
from app.services.test_runner import run_controlled_pytest
from app.tools.repo_tools import create_default_tool_registry
from sqlalchemy.orm import sessionmaker


def test_secret_filters_block_additional_credential_files() -> None:
    for name in (".git-credentials", "_netrc", "serviceAccountKey.json", "signing.p8", "prod.tfvars"):
        assert is_secret_file(Path(name)) is True


def test_search_repository_caps_scan_at_max_tree_nodes(tmp_path: Path) -> None:
    repo = tmp_path / "many_files"
    repo.mkdir()
    for i in range(10):
        (repo / f"mod_{i}.py").write_text(f"val = {i}\n", encoding="utf-8")

    settings = Settings(max_tree_nodes=4)
    res = search_repository("proj-1", repo, "val", settings)
    assert res.files_scanned == 4
    assert res.truncated is True


def test_llm_http_error_redacts_secrets_in_response_body(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeErrResponse:
        status_code = 401
        text = 'Invalid API key sk-secret1234567890abcdef and Bearer tok_secret1234567890'

        def json(self) -> dict[str, Any]:
            return {}

    monkeypatch.setattr(httpx.Client, "post", lambda *args, **kwargs: FakeErrResponse())

    with pytest.raises(LLMProviderError) as exc_info:
        _post_with_transient_retry(
            url="https://example.invalid/v1/chat",
            headers={"Content-Type": "application/json"},
            payload={},
            timeout_seconds=5.0,
            max_retries=0,
        )

    msg = exc_info.value.message
    assert "sk-secret1234567890abcdef" not in msg
    assert "tok_secret1234567890" not in msg
    assert "[REDACTED" in msg


def test_patch_generator_blocks_unlisted_file_and_invalid_python_syntax(tmp_path: Path) -> None:
    repo = tmp_path / "patch_sec_repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "app.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
    (repo / "src" / "other.py").write_text("SECRET = 1\n", encoding="utf-8")

    class PromptInjectedLLM(BaseLLMProvider):
        provider_name = "mock"
        model_name = "mock-1"

        def is_available(self) -> bool:
            return True

        def step(self, prompt_context: dict[str, Any]) -> LLMStructuredOutput:
            raise AssertionError("not used")

        def propose_patch(self, patch_context: dict[str, Any]) -> LLMPatchOutput:
            # First attempt tries modifying an unlisted file; second returns broken Python syntax
            return LLMPatchOutput(
                can_propose=True,
                file_path="src/other.py",
                proposed_code="SECRET = 2\n",
                explanation="Touch unrelated file",
            )

    class SyntaxBrokenLLM(PromptInjectedLLM):
        def propose_patch(self, patch_context: dict[str, Any]) -> LLMPatchOutput:
            return LLMPatchOutput(
                can_propose=True,
                file_path="src/app.py",
                proposed_code="def greet(:\n    return\n",
                explanation="Broken syntax",
            )

    inv = Investigation(
        id="inv-sec-1",
        project_id="proj-sec-1",
        title="Bug",
        bug_report="greet fails",
        relevant_files=["src/app.py"],
        confidence_level="medium",
    )

    gen1 = PatchGenerator(settings=Settings(), llm_provider=PromptInjectedLLM())
    prop1 = gen1.generate(investigation=inv, evidence_records=[], repo_root=repo)
    assert prop1.available is False

    gen2 = PatchGenerator(settings=Settings(), llm_provider=SyntaxBrokenLLM())
    prop2 = gen2.generate(investigation=inv, evidence_records=[], repo_root=repo)
    assert prop2.available is False


def test_orchestrator_handles_invalid_llm_tool_argument_via_deterministic_fallback(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "bad_args_repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "calc.py").write_text("def compute():\n    return 1\n", encoding="utf-8")

    db_path = tmp_path / "bad_args.db"
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

    class BadArgLLM(BaseLLMProvider):
        provider_name = "mock"
        model_name = "mock-1"

        def is_available(self) -> bool:
            return True

        def step(self, prompt_context: dict[str, Any]) -> LLMStructuredOutput:
            return LLMStructuredOutput(
                action="call_tool",
                tool_request=LLMToolRequest(
                    tool_name="search_code",
                    arguments={"query": "compute", "limit": "not-an-int"},
                    reason="test invalid args",
                ),
            )

    with SessionLocal() as db:
        proj = Project(name="bad_args_repo", repo_path=str(repo.resolve()))
        db.add(proj)
        db.commit()
        db.refresh(proj)

        inv = Investigation(
            project_id=proj.id,
            title="compute bug",
            bug_report="compute returns wrong result",
            keywords=parse_bug_report("compute returns wrong result").keywords,
        )
        db.add(inv)
        db.commit()
        db.refresh(inv)

        orch = InvestigationOrchestrator(
            db=db,
            registry=create_default_tool_registry(),
            settings=Settings(database_url=f"sqlite:///{db_path.as_posix()}"),
            llm_provider=BadArgLLM(),
        )
        finished = orch.run(inv.id, str(repo))
        assert finished.status == "completed"
        assert finished.analysis_mode == "deterministic_limited"

    engine.dispose()


def test_test_runner_reports_collection_error_as_error_not_failed(tmp_path: Path) -> None:
    repo = tmp_path / "broken_collect_repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests" / "test_broken.py").write_text("def broken(:\n    pass\n", encoding="utf-8")

    db_path = tmp_path / "collect_err.db"
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

    with SessionLocal() as db:
        proj = Project(name="broken_collect_repo", repo_path=str(repo.resolve()))
        db.add(proj)
        db.commit()
        db.refresh(proj)

        inv = Investigation(project_id=proj.id, title="Broken test", bug_report="SyntaxError during collection")
        db.add(inv)
        db.commit()
        db.refresh(inv)

        result = run_controlled_pytest(
            db=db,
            investigation_id=inv.id,
            settings=Settings(database_url=f"sqlite:///{db_path.as_posix()}"),
            requested_test_paths=["tests/test_broken.py"],
        )
        assert result.exit_code == 2
        assert result.status == "error"

    engine.dispose()
