"""Pydantic schemas for proposed patches, approval decisions, and rollback."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

PatchStatus = Literal[
    "pending_approval",
    "approved_applied",
    "rejected",
    "rolled_back",
    "not_available",
]


class PatchDecisionRequest(BaseModel):
    """Optional note provided when approving, rejecting, or rolling back a patch."""

    note: str | None = Field(default=None, max_length=1000)


class ProposedPatchResponse(BaseModel):
    """Proposed code change with diff, supporting evidence, risks, and approval state."""

    id: str
    investigation_id: str
    status: PatchStatus
    file_path: str | None = None
    original_code: str
    proposed_code: str
    unified_diff: str
    original_sha256: str
    explanation: str
    supporting_evidence: list[str]
    potential_risks: list[str]
    generation_mode: str
    decision_note: str | None = None
    backup_available: bool = False
    created_at: datetime
    updated_at: datetime
    applied_at: datetime | None = None
    rolled_back_at: datetime | None = None
