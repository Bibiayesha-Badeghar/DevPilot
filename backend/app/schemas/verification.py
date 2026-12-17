"""Pydantic schemas for controlled test execution and final investigation reports."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

TestRunStatus = Literal["passed", "failed", "timed_out", "error", "no_tests_collected"]
VerificationStatus = Literal[
    "unverified",
    "failure_reproduced",
    "verified_fixed",
    "fix_failed",
]


class TestRunRequest(BaseModel):
    """Request payload for running allowlisted pytest tests."""

    test_paths: list[str] = Field(default_factory=list, max_length=50)


class TestExecutionResponse(BaseModel):
    """Captured pytest execution outcome and verification status."""

    id: str
    investigation_id: str
    patch_id: str | None = None
    patch_applied_at_run: bool
    command_display: str
    selected_tests: list[str]
    status: TestRunStatus
    verification_status: VerificationStatus
    exit_code: int | None = None
    duration_ms: float
    total_count: int
    passed_count: int
    failed_count: int
    skipped_count: int
    error_count: int
    stdout: str
    stderr: str
    timed_out: bool
    isolation_note: str = (
        "Executed via allowlisted `python -m pytest` subprocess with working-directory pinning, "
        "sanitized environment variables, and timeout; not an OS/container VM sandbox."
    )
    created_at: datetime


class InvestigationTestsResponse(BaseModel):
    """Available pytest test files and recorded execution history."""

    investigation_id: str
    available_test_files: list[str]
    executions: list[TestExecutionResponse]


class InvestigationReportResponse(BaseModel):
    """Comprehensive final investigation report separating facts, hypotheses, and verification."""

    investigation_id: str
    project_id: str
    title: str
    original_bug_report: str
    expected_behavior: str | None = None
    observed_evidence: dict[str, Any]
    root_cause_hypothesis: str | None = None
    confidence_and_limitations: dict[str, Any]
    files_inspected: list[str]
    proposed_changes: dict[str, Any]
    tests_executed: list[TestExecutionResponse]
    verification_results: dict[str, Any]
    remaining_risks: list[str]
    recommended_next_steps: list[str]
    generated_at: datetime
