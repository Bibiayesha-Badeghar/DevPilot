"""Investigation lifecycle, timeline retrieval, and background execution service."""

import logging

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.agents.bug_investigator import parse_bug_report
from app.agents.orchestrator import InvestigationOrchestrator
from app.core.config import Settings
from app.models.investigation import EvidenceRecord, Investigation, TimelineEvent
from app.models.patch import ProposedPatch
from app.models.verification import TestExecution
from app.schemas.investigation import (
    EvidenceRecordResponse,
    InvestigationCreateRequest,
    InvestigationResponse,
    TimelineEventResponse,
)
from app.services.llm.base import BaseLLMProvider
from app.services.project_service import validate_project_root
from app.tools.repo_tools import create_default_tool_registry

logger = logging.getLogger(__name__)


def _compute_hypothesis_verified(db: Session | None, investigation_id: str) -> bool:
    """Return True only when an applied patch has a passing post-patch test run."""
    if db is None:
        return False
    latest_patch = db.scalar(
        select(ProposedPatch)
        .where(ProposedPatch.investigation_id == investigation_id)
        .order_by(ProposedPatch.created_at.desc())
    )
    if latest_patch is None or latest_patch.status != "approved_applied":
        return False
    verified_run = db.scalar(
        select(TestExecution.id).where(
            TestExecution.investigation_id == investigation_id,
            TestExecution.patch_applied_at_run.is_(True),
            TestExecution.verification_status == "verified_fixed",
        )
    )
    return verified_run is not None


def to_investigation_response(
    inv: Investigation,
    db: Session | None = None,
) -> InvestigationResponse:
    """Convert an Investigation ORM row to a validated response schema."""
    return InvestigationResponse(
        id=inv.id,
        project_id=inv.project_id,
        title=inv.title,
        bug_report=inv.bug_report,
        expected_behavior=inv.expected_behavior,
        status=inv.status,  # type: ignore[arg-type]
        current_step=inv.current_step,
        progress_percent=inv.progress_percent,
        analysis_mode=inv.analysis_mode,
        llm_provider=inv.llm_provider,
        llm_model=inv.llm_model,
        keywords=list(inv.keywords or []),
        confirmed_facts=list(inv.confirmed_facts or []),
        hypothesis=inv.hypothesis,
        hypothesis_verified=_compute_hypothesis_verified(db, inv.id),
        confidence_level=inv.confidence_level,  # type: ignore[arg-type]
        confidence_explanation=inv.confidence_explanation,
        missing_information=list(inv.missing_information or []),
        relevant_files=list(inv.relevant_files or []),
        error_message=inv.error_message,
        created_at=inv.created_at,
        updated_at=inv.updated_at,
        completed_at=inv.completed_at,
    )


def create_investigation(
    db: Session,
    payload: InvestigationCreateRequest,
    llm_provider: BaseLLMProvider | None = None,
) -> tuple[InvestigationResponse, str]:
    """Create a pending investigation, record initial timeline event, and return (response, repo_path)."""
    _, repo_root = validate_project_root(db, payload.project_id)

    cleaned_report = payload.bug_report.strip()
    if len(cleaned_report) < 5:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Bug report must contain a meaningful description (at least 5 characters).",
        )

    parsed_preview = parse_bug_report(
        cleaned_report,
        title=payload.title,
        expected_behavior=payload.expected_behavior,
    )

    is_llm = llm_provider is not None and llm_provider.is_available()
    investigation = Investigation(
        project_id=payload.project_id,
        title=parsed_preview.title,
        bug_report=cleaned_report,
        expected_behavior=parsed_preview.expected_behavior,
        status="pending",
        current_step="Investigation queued",
        progress_percent=0,
        analysis_mode="llm_assisted" if is_llm else "deterministic_limited",
        llm_provider=llm_provider.provider_name if llm_provider is not None else "deterministic",
        llm_model=llm_provider.model_name if llm_provider is not None else "rule-based-ast-v1",
        keywords=parsed_preview.keywords,
    )
    db.add(investigation)
    db.commit()
    db.refresh(investigation)

    initial_event = TimelineEvent(
        investigation_id=investigation.id,
        sequence_number=1,
        event_type="investigation_created",
        status="completed",
        description="Investigation created and queued for execution.",
        details={"project_id": payload.project_id, "title": investigation.title},
    )
    db.add(initial_event)
    db.commit()

    logger.info("Created investigation '%s' for project '%s'", investigation.id, payload.project_id)
    return to_investigation_response(investigation), str(repo_root)


def run_investigation_task(
    investigation_id: str,
    repo_path: str,
    session_factory: sessionmaker[Session],
    settings: Settings,
    llm_provider: BaseLLMProvider | None = None,
) -> None:
    """Execute the investigation orchestrator in a dedicated database session."""
    db = session_factory()
    try:
        registry = create_default_tool_registry()
        orchestrator = InvestigationOrchestrator(
            db=db,
            registry=registry,
            settings=settings,
            llm_provider=llm_provider,
        )
        orchestrator.run(investigation_id=investigation_id, repo_path_raw=repo_path)
    finally:
        db.close()


def list_investigations(
    db: Session,
    project_id: str | None = None,
) -> list[InvestigationResponse]:
    """List investigations ordered newest first, optionally filtered by project_id."""
    stmt = select(Investigation).order_by(Investigation.created_at.desc())
    if project_id:
        stmt = stmt.where(Investigation.project_id == project_id)
    rows = db.scalars(stmt).all()
    return [to_investigation_response(row, db=db) for row in rows]


def get_investigation_or_404(db: Session, investigation_id: str) -> Investigation:
    """Fetch an Investigation ORM row or raise 404."""
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Investigation '{investigation_id}' was not found.",
        )
    return inv


def get_investigation(db: Session, investigation_id: str) -> InvestigationResponse:
    """Return current live investigation state."""
    return to_investigation_response(get_investigation_or_404(db, investigation_id), db=db)


def get_investigation_timeline(
    db: Session,
    investigation_id: str,
) -> list[TimelineEventResponse]:
    """Return chronological timeline events for an investigation."""
    get_investigation_or_404(db, investigation_id)
    rows = db.scalars(
        select(TimelineEvent)
        .where(TimelineEvent.investigation_id == investigation_id)
        .order_by(TimelineEvent.sequence_number.asc())
    ).all()
    return [
        TimelineEventResponse(
            id=row.id,
            investigation_id=row.investigation_id,
            sequence_number=row.sequence_number,
            event_type=row.event_type,
            status=row.status,  # type: ignore[arg-type]
            description=row.description,
            file_path=row.file_path,
            details=dict(row.details or {}),
            created_at=row.created_at,
        )
        for row in rows
    ]


def get_investigation_evidence(
    db: Session,
    investigation_id: str,
) -> list[EvidenceRecordResponse]:
    """Return structured evidence records collected for an investigation."""
    get_investigation_or_404(db, investigation_id)
    rows = db.scalars(
        select(EvidenceRecord)
        .where(EvidenceRecord.investigation_id == investigation_id)
        .order_by(EvidenceRecord.relevance_score.desc(), EvidenceRecord.created_at.asc())
    ).all()
    return [
        EvidenceRecordResponse(
            id=row.id,
            investigation_id=row.investigation_id,
            epistemic_category=row.epistemic_category,  # type: ignore[arg-type]
            source_tool=row.source_tool,
            title=row.title,
            summary=row.summary,
            file_path=row.file_path,
            line_start=row.line_start,
            line_end=row.line_end,
            snippet=list(row.snippet or []),
            relevance_score=row.relevance_score,
            created_at=row.created_at,
        )
        for row in rows
    ]
