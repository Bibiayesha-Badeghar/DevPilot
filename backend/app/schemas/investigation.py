"""Pydantic schemas for bug investigations, evidence records, and timeline events."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

InvestigationStatus = Literal["pending", "running", "completed", "failed"]
TimelineStatus = Literal["completed", "failed", "running", "pending"]
ConfidenceLevel = Literal["insufficient", "low", "medium", "high"]
EpistemicCategory = Literal["confirmed_fact", "observed_evidence"]


class InvestigationCreateRequest(BaseModel):
    """Request payload for submitting a natural-language bug report."""

    project_id: str = Field(..., min_length=1, max_length=64)
    bug_report: str = Field(..., min_length=5, max_length=8000)
    title: str | None = Field(default=None, max_length=200)
    expected_behavior: str | None = Field(default=None, max_length=4000)


class InvestigationResponse(BaseModel):
    """Full investigation state with explicit epistemic separation."""

    id: str
    project_id: str
    title: str
    bug_report: str
    expected_behavior: str | None = None
    status: InvestigationStatus
    current_step: str
    progress_percent: int
    analysis_mode: str
    llm_provider: str | None = None
    llm_model: str | None = None
    keywords: list[str]
    confirmed_facts: list[str]
    hypothesis: str | None = None
    hypothesis_verified: bool = False
    confidence_level: ConfidenceLevel
    confidence_explanation: str
    missing_information: list[str]
    relevant_files: list[str]
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class TimelineEventResponse(BaseModel):
    """Chronological timeline entry emitted by backend operations and tools."""

    id: str
    investigation_id: str
    sequence_number: int
    event_type: str
    status: TimelineStatus
    description: str
    file_path: str | None = None
    details: dict[str, Any]
    created_at: datetime


class EvidenceRecordResponse(BaseModel):
    """Structured evidence record supporting or bounding an investigation."""

    id: str
    investigation_id: str
    epistemic_category: EpistemicCategory
    source_tool: str
    title: str
    summary: str
    file_path: str | None = None
    line_start: int | None = None
    line_end: int | None = None
    snippet: list[dict[str, Any]]
    relevance_score: float
    created_at: datetime


class GitCommitRecord(BaseModel):
    """Read-only Git commit metadata touching localized repository files."""

    commit_hash: str
    short_hash: str
    author: str
    committed_at: str
    subject: str
    files_touched: list[str]


class InvestigationGitHistoryResponse(BaseModel):
    """Bounded chronological commit history for files inspected by an investigation."""

    investigation_id: str
    git_available: bool
    files_queried: list[str]
    commits: list[GitCommitRecord]
    note: str
