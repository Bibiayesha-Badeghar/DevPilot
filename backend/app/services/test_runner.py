"""Controlled, allowlisted pytest discovery and execution service."""

import logging
import os
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.investigation import Investigation, TimelineEvent
from app.models.patch import ProposedPatch
from app.models.verification import TestExecution
from app.schemas.project import TreeNode
from app.schemas.verification import (
    InvestigationTestsResponse,
    TestExecutionResponse,
)
from app.security.path_guard import RepositoryPathError, resolve_safe_repo_path
from app.services.project_service import validate_project_root
from app.services.repository_service import build_directory_tree

logger = logging.getLogger(__name__)

_SAFE_ENV_KEYS = (
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "COMSPEC",
    "WINDIR",
    "TEMP",
    "TMP",
    "HOME",
    "USERPROFILE",
    "LANG",
    "LC_ALL",
)


def _flatten_pytest_files(node: TreeNode) -> list[str]:
    if node.type == "file":
        name = node.name.lower()
        parts = node.path.lower().split("/")
        in_test_dir = "tests" in parts or "test" in parts
        if name.endswith(".py") and (
            name.startswith("test_") or name.endswith("_test.py") or (in_test_dir and name != "__init__.py")
        ):
            return [node.path]
        return []
    files: list[str] = []
    for child in node.children or []:
        files.extend(_flatten_pytest_files(child))
    return files


def discover_pytest_files(
    project_id: str,
    repo_root: Path,
    settings: Settings,
) -> list[str]:
    """Discover Python test files inside repo_root using read-only exclusion rules."""
    tree = build_directory_tree(project_id=project_id, repo_root=repo_root, settings=settings)
    files = _flatten_pytest_files(tree.root)
    files.sort()
    return files


def _build_sanitized_env(repo_root: Path) -> dict[str, str]:
    """Construct a minimal subprocess environment without leaking DEVPILOT_* secrets."""
    env: dict[str, str] = {}
    for key in _SAFE_ENV_KEYS:
        if key in os.environ:
            env[key] = os.environ[key]

    pythonpath_entries: list[str] = []
    src_dir = repo_root / "src"
    if src_dir.is_dir() and not src_dir.is_symlink():
        pythonpath_entries.append(str(src_dir))
    pythonpath_entries.append(str(repo_root))
    env["PYTHONPATH"] = os.pathsep.join(pythonpath_entries)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _validate_test_paths(repo_root: Path, test_paths: list[str]) -> list[str]:
    """Strictly validate user-selected test paths against workspace bounds and allowlist."""
    validated: list[str] = []
    for raw_path in test_paths:
        cleaned = raw_path.strip().replace("\\", "/")
        if not cleaned or cleaned.startswith("-"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid or disallowed test path argument: '{raw_path}'.",
            )
        if any(ch in cleaned for ch in (";", "&", "|", "`", "$", "\n", "\r")):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Test path contains disallowed shell characters.",
            )
        if not cleaned.endswith(".py"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Only Python test files (.py) are permitted: '{cleaned}'.",
            )
        try:
            resolved = resolve_safe_repo_path(repo_root, cleaned)
        except RepositoryPathError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
        if not resolved.is_file():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Selected test path is not a file: '{cleaned}'.",
            )
        validated.append(resolved.relative_to(repo_root.resolve()).as_posix())
    return validated


def _parse_junit_xml(xml_path: Path) -> tuple[int, int, int, int, int]:
    """Parse pytest JUnit XML into (total, passed, failed, skipped, errors)."""
    if not xml_path.exists():
        return (0, 0, 0, 0, 0)
    try:
        root = ET.parse(xml_path).getroot()
    except ET.ParseError:
        return (0, 0, 0, 0, 0)

    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    total = failures = errors = skipped = 0
    for suite in suites:
        total += int(suite.attrib.get("tests", 0))
        failures += int(suite.attrib.get("failures", 0))
        errors += int(suite.attrib.get("errors", 0))
        skipped += int(suite.attrib.get("skipped", 0))
    passed = max(0, total - failures - errors - skipped)
    return (total, passed, failures, skipped, errors)


def _truncate_output(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return f"{text[:max_chars]}\n...[output truncated at {max_chars} chars]"


def _record_timeline_event(
    db: Session,
    investigation_id: str,
    *,
    event_type: str,
    event_status: str,
    description: str,
    file_path: str | None = None,
    details: dict[str, object] | None = None,
) -> None:
    max_seq = db.scalar(
        select(func.max(TimelineEvent.sequence_number)).where(
            TimelineEvent.investigation_id == investigation_id
        )
    )
    event = TimelineEvent(
        investigation_id=investigation_id,
        sequence_number=int(max_seq or 0) + 1,
        event_type=event_type,
        status=event_status,
        description=description,
        file_path=file_path,
        details=details or {},
    )
    db.add(event)
    db.commit()


def to_test_execution_response(row: TestExecution) -> TestExecutionResponse:
    """Convert TestExecution ORM row to Pydantic response."""
    return TestExecutionResponse(
        id=row.id,
        investigation_id=row.investigation_id,
        patch_id=row.patch_id,
        patch_applied_at_run=row.patch_applied_at_run,
        command_display=row.command_display,
        selected_tests=list(row.selected_tests or []),
        status=row.status,  # type: ignore[arg-type]
        verification_status=row.verification_status,  # type: ignore[arg-type]
        exit_code=row.exit_code,
        duration_ms=row.duration_ms,
        total_count=row.total_count,
        passed_count=row.passed_count,
        failed_count=row.failed_count,
        skipped_count=row.skipped_count,
        error_count=row.error_count,
        stdout=row.stdout,
        stderr=row.stderr,
        timed_out=row.timed_out,
        created_at=row.created_at,
    )


def list_investigation_tests(
    db: Session,
    investigation_id: str,
    settings: Settings,
) -> InvestigationTestsResponse:
    """Discover available pytest files and return historical executions."""
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Investigation not found.")

    _, repo_root = validate_project_root(db, inv.project_id)
    discovered = discover_pytest_files(inv.project_id, repo_root, settings)
    rows = db.scalars(
        select(TestExecution)
        .where(TestExecution.investigation_id == investigation_id)
        .order_by(TestExecution.created_at.desc())
    ).all()
    return InvestigationTestsResponse(
        investigation_id=investigation_id,
        available_test_files=discovered,
        executions=[to_test_execution_response(row) for row in rows],
    )


def run_controlled_pytest(
    db: Session,
    investigation_id: str,
    settings: Settings,
    requested_test_paths: list[str] | None = None,
) -> TestExecutionResponse:
    """Execute allowlisted pytest inside the validated repository with timeout and output capture."""
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Investigation not found.")

    _, repo_root = validate_project_root(db, inv.project_id)
    validated_paths = _validate_test_paths(repo_root, requested_test_paths or [])

    latest_patch = db.scalar(
        select(ProposedPatch)
        .where(ProposedPatch.investigation_id == investigation_id)
        .order_by(ProposedPatch.created_at.desc())
    )
    patch_applied = latest_patch is not None and latest_patch.status == "approved_applied"

    command_display = "python -m pytest" + (
        f" {' '.join(validated_paths)}" if validated_paths else ""
    )

    with tempfile.TemporaryDirectory() as tmp_dir:
        xml_path = Path(tmp_dir) / "junit.xml"
        cmd = [
            sys.executable,
            "-m",
            "pytest",
            "--tb=short",
            f"--junitxml={xml_path}",
            *validated_paths,
        ]
        env = _build_sanitized_env(repo_root)

        start_ts = time.perf_counter()
        timed_out = False
        exit_code: int | None = None
        raw_stdout = ""
        raw_stderr = ""

        try:
            proc = subprocess.run(
                cmd,
                cwd=repo_root,
                env=env,
                capture_output=True,
                text=True,
                shell=False,
                timeout=settings.test_timeout_seconds,
                check=False,
            )
            exit_code = proc.returncode
            raw_stdout = proc.stdout or ""
            raw_stderr = proc.stderr or ""
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            raw_stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            raw_stderr = (
                (exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or ""))
                + f"\nTest execution timed out after {settings.test_timeout_seconds} seconds."
            ).strip()
        except OSError as exc:
            raw_stderr = f"Failed to start pytest subprocess: {exc}"

        duration_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)
        total, passed, failed, skipped, errors = _parse_junit_xml(xml_path)

    if timed_out:
        run_status = "timed_out"
    elif exit_code == 5 or (exit_code == 0 and total == 0):
        run_status = "no_tests_collected"
    elif exit_code == 0 and failed == 0 and errors == 0:
        run_status = "passed"
    elif exit_code is None or exit_code >= 3 or (exit_code == 2 and failed == 0):
        run_status = "error"
    else:
        run_status = "failed"

    if patch_applied:
        if run_status == "passed" and passed > 0:
            verification_status = "verified_fixed"
        else:
            verification_status = "fix_failed"
    else:
        if run_status in ("failed", "error"):
            verification_status = "failure_reproduced"
        else:
            verification_status = "unverified"

    execution = TestExecution(
        investigation_id=inv.id,
        patch_id=latest_patch.id if latest_patch else None,
        patch_applied_at_run=patch_applied,
        command_display=command_display,
        selected_tests=validated_paths,
        status=run_status,
        verification_status=verification_status,
        exit_code=exit_code,
        duration_ms=duration_ms,
        total_count=total,
        passed_count=passed,
        failed_count=failed,
        skipped_count=skipped,
        error_count=errors,
        stdout=_truncate_output(raw_stdout, settings.max_test_output_chars),
        stderr=_truncate_output(raw_stderr, settings.max_test_output_chars),
        timed_out=timed_out,
    )
    db.add(execution)
    db.commit()
    db.refresh(execution)

    _record_timeline_event(
        db,
        inv.id,
        event_type="tests_executed",
        event_status="completed" if run_status in ("passed", "no_tests_collected") else "failed",
        description=(
            f"Executed `{command_display}`: {passed} passed, {failed} failed, "
            f"{skipped} skipped, {errors} errors (exit_code={exit_code}, {duration_ms} ms)."
        ),
        file_path=validated_paths[0] if validated_paths else None,
        details={
            "execution_id": execution.id,
            "status": run_status,
            "exit_code": exit_code,
            "duration_ms": duration_ms,
            "counts": {
                "total": total,
                "passed": passed,
                "failed": failed,
                "skipped": skipped,
                "errors": errors,
            },
            "patch_applied_at_run": patch_applied,
        },
    )

    _record_timeline_event(
        db,
        inv.id,
        event_type="verification_recorded",
        event_status="completed",
        description=f"Verification outcome recorded: '{verification_status}'.",
        details={
            "execution_id": execution.id,
            "verification_status": verification_status,
            "patch_applied_at_run": patch_applied,
        },
    )

    logger.info(
        "Executed pytest for investigation '%s': status=%s verification=%s (%d/%d passed)",
        inv.id,
        run_status,
        verification_status,
        passed,
        total,
    )
    return to_test_execution_response(execution)
