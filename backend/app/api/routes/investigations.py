"""API routes for creating and observing bug investigations."""

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from sqlalchemy.orm import Session, sessionmaker

from app.agents.verification_reporter import VerificationReporter
from app.core.config import Settings, get_settings
from app.db.database import get_db, get_session_factory
from app.schemas.investigation import (
    EvidenceRecordResponse,
    InvestigationCreateRequest,
    InvestigationGitHistoryResponse,
    InvestigationResponse,
    TimelineEventResponse,
)
from app.schemas.patch import PatchDecisionRequest, ProposedPatchResponse
from app.schemas.verification import (
    InvestigationReportResponse,
    InvestigationTestsResponse,
    TestExecutionResponse,
    TestRunRequest,
)
from app.services.git_history_service import get_investigation_git_history
from app.services.investigation_service import (
    create_investigation,
    get_investigation,
    get_investigation_evidence,
    get_investigation_timeline,
    list_investigations,
    run_investigation_task,
)
from app.services.llm import BaseLLMProvider, get_llm_provider
from app.services.patch_service import (
    approve_and_apply_patch,
    get_investigation_patch,
    regenerate_investigation_patch,
    reject_patch,
    rollback_patch,
)
from app.services.test_runner import list_investigation_tests, run_controlled_pytest

router = APIRouter(prefix="/investigations", tags=["investigations"])


@router.post(
    "",
    response_model=InvestigationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a bug report and start an investigation",
)
def submit_investigation(
    payload: InvestigationCreateRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    settings: Settings = Depends(get_settings),
    llm_provider: BaseLLMProvider = Depends(get_llm_provider),
) -> InvestigationResponse:
    """Create an investigation record and run agent orchestration in the background."""
    investigation, repo_path = create_investigation(
        db=db,
        payload=payload,
        llm_provider=llm_provider,
    )
    background_tasks.add_task(
        run_investigation_task,
        investigation.id,
        repo_path,
        session_factory,
        settings,
        llm_provider,
    )
    return investigation


@router.get(
    "",
    response_model=list[InvestigationResponse],
    summary="List bug investigations",
)
def get_investigations(
    project_id: str | None = Query(default=None, description="Filter by project ID"),
    db: Session = Depends(get_db),
) -> list[InvestigationResponse]:
    """Return chronological investigation history."""
    return list_investigations(db=db, project_id=project_id)


@router.get(
    "/{investigation_id}",
    response_model=InvestigationResponse,
    summary="Get live investigation status and findings",
)
def get_investigation_detail(
    investigation_id: str,
    db: Session = Depends(get_db),
) -> InvestigationResponse:
    """Return current progress, status, facts, hypothesis, and epistemic gaps."""
    return get_investigation(db=db, investigation_id=investigation_id)


@router.get(
    "/{investigation_id}/timeline",
    response_model=list[TimelineEventResponse],
    summary="Get chronological investigation timeline events",
)
def get_timeline(
    investigation_id: str,
    db: Session = Depends(get_db),
) -> list[TimelineEventResponse]:
    """Return real persisted timeline events in execution order."""
    return get_investigation_timeline(db=db, investigation_id=investigation_id)


@router.get(
    "/{investigation_id}/evidence",
    response_model=list[EvidenceRecordResponse],
    summary="Get collected evidence records for an investigation",
)
def get_evidence(
    investigation_id: str,
    db: Session = Depends(get_db),
) -> list[EvidenceRecordResponse]:
    """Return categorized confirmed facts and observed evidence."""
    return get_investigation_evidence(db=db, investigation_id=investigation_id)


@router.get(
    "/{investigation_id}/git-history",
    response_model=InvestigationGitHistoryResponse,
    summary="Get read-only Git commit history touching localized files",
)
def get_git_history(
    investigation_id: str,
    limit: int = Query(default=12, ge=1, le=25),
    db: Session = Depends(get_db),
) -> InvestigationGitHistoryResponse:
    """Return bounded commit history for localized files (gracefully empty if non-Git)."""
    return get_investigation_git_history(
        db=db,
        investigation_id=investigation_id,
        limit=limit,
    )


@router.get(
    "/{investigation_id}/patch",
    response_model=ProposedPatchResponse,
    summary="Get proposed patch and unified diff for an investigation",
)
def get_patch(
    investigation_id: str,
    db: Session = Depends(get_db),
) -> ProposedPatchResponse:
    """Return the latest proposed code patch and approval status."""
    return get_investigation_patch(db=db, investigation_id=investigation_id)


@router.post(
    "/{investigation_id}/patch/generate",
    response_model=ProposedPatchResponse,
    summary="Generate or refresh proposed patch without modifying files",
)
def generate_patch(
    investigation_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    llm_provider: BaseLLMProvider = Depends(get_llm_provider),
) -> ProposedPatchResponse:
    """Generate a new proposed patch if none is currently applied."""
    return regenerate_investigation_patch(
        db=db,
        investigation_id=investigation_id,
        settings=settings,
        llm_provider=llm_provider,
    )


@router.post(
    "/{investigation_id}/approve",
    response_model=ProposedPatchResponse,
    summary="Approve proposed patch, save backup, and apply changes to disk",
)
def approve_patch_route(
    investigation_id: str,
    payload: PatchDecisionRequest | None = None,
    db: Session = Depends(get_db),
) -> ProposedPatchResponse:
    """Explicitly approve and apply a pending patch after capturing a backup."""
    return approve_and_apply_patch(
        db=db,
        investigation_id=investigation_id,
        note=payload.note if payload else None,
    )


@router.post(
    "/{investigation_id}/reject",
    response_model=ProposedPatchResponse,
    summary="Reject proposed patch without modifying repository files",
)
def reject_patch_route(
    investigation_id: str,
    payload: PatchDecisionRequest | None = None,
    db: Session = Depends(get_db),
) -> ProposedPatchResponse:
    """Explicitly reject a pending patch."""
    return reject_patch(
        db=db,
        investigation_id=investigation_id,
        note=payload.note if payload else None,
    )


@router.post(
    "/{investigation_id}/rollback",
    response_model=ProposedPatchResponse,
    summary="Rollback an applied patch to its pre-patch backup",
)
def rollback_patch_route(
    investigation_id: str,
    payload: PatchDecisionRequest | None = None,
    db: Session = Depends(get_db),
) -> ProposedPatchResponse:
    """Restore the pre-patch backup snapshot for an applied patch."""
    return rollback_patch(
        db=db,
        investigation_id=investigation_id,
        note=payload.note if payload else None,
    )


@router.get(
    "/{investigation_id}/tests",
    response_model=InvestigationTestsResponse,
    summary="Discover available pytest files and list test executions",
)
def get_tests_route(
    investigation_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> InvestigationTestsResponse:
    """List discoverable pytest test files and recorded runs for this investigation."""
    return list_investigation_tests(
        db=db,
        investigation_id=investigation_id,
        settings=settings,
    )


@router.post(
    "/{investigation_id}/run-tests",
    response_model=TestExecutionResponse,
    summary="Execute allowlisted pytest tests and record verification results",
)
def run_tests_route(
    investigation_id: str,
    payload: TestRunRequest | None = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TestExecutionResponse:
    """Execute controlled pytest against validated test files in the target repository."""
    return run_controlled_pytest(
        db=db,
        investigation_id=investigation_id,
        settings=settings,
        requested_test_paths=payload.test_paths if payload else None,
    )


@router.get(
    "/{investigation_id}/report",
    response_model=InvestigationReportResponse,
    summary="Generate and retrieve the final investigation report",
)
def get_report_route(
    investigation_id: str,
    db: Session = Depends(get_db),
) -> InvestigationReportResponse:
    """Compile and persist the structured investigation report."""
    return VerificationReporter.build_and_persist(
        db=db,
        investigation_id=investigation_id,
    )
