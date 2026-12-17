"""Patch persistence, explicit approval/rejection, pre-apply backup, and rollback service."""

import logging
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.patch_generator import PatchGenerator, sha256_text
from app.core.config import Settings
from app.models.investigation import EvidenceRecord, Investigation, TimelineEvent
from app.models.patch import PatchBackup, ProposedPatch
from app.schemas.patch import ProposedPatchResponse
from app.security.path_guard import RepositoryPathError, resolve_safe_repo_path
from app.services.llm.base import BaseLLMProvider
from app.services.project_service import validate_project_root
from app.services.repository_service import invalidate_repo_index

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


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


def _detect_git_head(repo_root: Path) -> str | None:
    """Safely read current git HEAD SHA if repo_root is a git repository."""
    if not (repo_root / ".git").exists():
        return None
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()[:64] or None
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def _to_patch_response(db: Session, patch: ProposedPatch) -> ProposedPatchResponse:
    backup_exists = (
        db.scalar(select(PatchBackup.id).where(PatchBackup.patch_id == patch.id)) is not None
    )
    return ProposedPatchResponse(
        id=patch.id,
        investigation_id=patch.investigation_id,
        status=patch.status,  # type: ignore[arg-type]
        file_path=patch.file_path,
        original_code=patch.original_code,
        proposed_code=patch.proposed_code,
        unified_diff=patch.unified_diff,
        original_sha256=patch.original_sha256,
        explanation=patch.explanation,
        supporting_evidence=list(patch.supporting_evidence or []),
        potential_risks=list(patch.potential_risks or []),
        generation_mode=patch.generation_mode,
        decision_note=patch.decision_note,
        backup_available=backup_exists,
        created_at=patch.created_at,
        updated_at=patch.updated_at,
        applied_at=patch.applied_at,
        rolled_back_at=patch.rolled_back_at,
    )


def _get_latest_patch(db: Session, investigation_id: str) -> ProposedPatch | None:
    return db.scalar(
        select(ProposedPatch)
        .where(ProposedPatch.investigation_id == investigation_id)
        .order_by(ProposedPatch.created_at.desc())
    )


def generate_and_persist_patch(
    db: Session,
    investigation: Investigation,
    repo_root: Path,
    settings: Settings,
    llm_provider: BaseLLMProvider | None = None,
) -> ProposedPatch:
    """Generate a proposed patch without modifying files and record timeline events."""
    evidence_records = list(
        db.scalars(
            select(EvidenceRecord)
            .where(EvidenceRecord.investigation_id == investigation.id)
            .order_by(EvidenceRecord.relevance_score.desc())
        ).all()
    )

    generator = PatchGenerator(settings=settings, llm_provider=llm_provider)
    proposal = generator.generate(
        investigation=investigation,
        evidence_records=evidence_records,
        repo_root=repo_root,
    )

    patch = ProposedPatch(
        investigation_id=investigation.id,
        status="pending_approval" if proposal.available else "not_available",
        file_path=proposal.file_path,
        original_code=proposal.original_code,
        proposed_code=proposal.proposed_code,
        unified_diff=proposal.unified_diff,
        original_sha256=proposal.original_sha256,
        explanation=proposal.explanation,
        supporting_evidence=proposal.supporting_evidence,
        potential_risks=proposal.potential_risks,
        generation_mode=proposal.generation_mode,
    )
    db.add(patch)
    db.commit()
    db.refresh(patch)

    if proposal.available:
        _record_timeline_event(
            db,
            investigation.id,
            event_type="patch_generated",
            event_status="completed",
            description=f"Generated proposed patch for {proposal.file_path} ({proposal.generation_mode}).",
            file_path=proposal.file_path,
            details={"patch_id": patch.id, "generation_mode": proposal.generation_mode},
        )
        _record_timeline_event(
            db,
            investigation.id,
            event_type="user_approval_requested",
            event_status="pending",
            description=f"Explicit user approval required before modifying {proposal.file_path}.",
            file_path=proposal.file_path,
            details={"patch_id": patch.id, "status": "pending_approval"},
        )
    else:
        _record_timeline_event(
            db,
            investigation.id,
            event_type="patch_not_available",
            event_status="completed",
            description=proposal.explanation,
            file_path=proposal.file_path,
            details={"patch_id": patch.id, "generation_mode": proposal.generation_mode},
        )

    return patch


def get_investigation_patch(db: Session, investigation_id: str) -> ProposedPatchResponse:
    """Fetch the latest proposed patch for an investigation or raise 404."""
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Investigation '{investigation_id}' was not found.",
        )
    patch = _get_latest_patch(db, investigation_id)
    if patch is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No patch proposal exists yet for investigation '{investigation_id}'.",
        )
    return _to_patch_response(db, patch)


def regenerate_investigation_patch(
    db: Session,
    investigation_id: str,
    settings: Settings,
    llm_provider: BaseLLMProvider | None = None,
) -> ProposedPatchResponse:
    """Generate a fresh patch proposal if no applied patch is active."""
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Investigation '{investigation_id}' was not found.",
        )
    if inv.status != "completed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Patches can only be generated after the investigation completes.",
        )

    existing = _get_latest_patch(db, investigation_id)
    if existing is not None and existing.status == "approved_applied":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An approved patch is currently applied. Roll it back before regenerating.",
        )

    _, repo_root = validate_project_root(db, inv.project_id)
    patch = generate_and_persist_patch(
        db=db,
        investigation=inv,
        repo_root=repo_root,
        settings=settings,
        llm_provider=llm_provider,
    )
    return _to_patch_response(db, patch)


def approve_and_apply_patch(
    db: Session,
    investigation_id: str,
    note: str | None = None,
) -> ProposedPatchResponse:
    """Explicitly approve a pending patch, store a pre-apply backup, and write changes."""
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Investigation not found.")

    patch = _get_latest_patch(db, investigation_id)
    if patch is None or not patch.file_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No applicable patch found.")

    if patch.status != "pending_approval":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Patch cannot be approved because its status is '{patch.status}'.",
        )

    _, repo_root = validate_project_root(db, inv.project_id)
    try:
        target = resolve_safe_repo_path(repo_root, patch.file_path)
    except RepositoryPathError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    try:
        current_content = target.read_text(encoding="utf-8", errors="strict")
    except (OSError, UnicodeDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unable to read target file before applying patch: {exc}",
        ) from exc

    current_sha = sha256_text(current_content)
    if current_sha != patch.original_sha256:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Target file '{patch.file_path}' changed on disk since patch generation. "
                "Refusing to overwrite modified file; regenerate patch first."
            ),
        )

    backup = PatchBackup(
        patch_id=patch.id,
        investigation_id=inv.id,
        file_path=patch.file_path,
        backup_content=current_content,
        backup_sha256=current_sha,
        git_head=_detect_git_head(repo_root),
    )
    db.add(backup)
    db.commit()

    try:
        target.write_text(patch.proposed_code, encoding="utf-8")
        invalidate_repo_index(repo_root)
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to write approved patch to disk: {exc}",
        ) from exc

    now = _utc_now()
    patch.status = "approved_applied"
    patch.applied_at = now
    patch.decision_note = note.strip() if note and note.strip() else "Approved by user."
    db.commit()
    db.refresh(patch)

    _record_timeline_event(
        db,
        inv.id,
        event_type="patch_applied",
        event_status="completed",
        description=f"User approved patch; backup saved and changes applied to {patch.file_path}.",
        file_path=patch.file_path,
        details={
            "patch_id": patch.id,
            "backup_id": backup.id,
            "git_head": backup.git_head,
            "note": patch.decision_note,
        },
    )
    logger.info("Applied approved patch '%s' to %s (backup=%s)", patch.id, patch.file_path, backup.id)
    return _to_patch_response(db, patch)


def reject_patch(
    db: Session,
    investigation_id: str,
    note: str | None = None,
) -> ProposedPatchResponse:
    """Explicitly reject a pending patch without modifying any repository files."""
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Investigation not found.")

    patch = _get_latest_patch(db, investigation_id)
    if patch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No patch found.")

    if patch.status != "pending_approval":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Patch cannot be rejected because its status is '{patch.status}'.",
        )

    patch.status = "rejected"
    patch.decision_note = note.strip() if note and note.strip() else "Rejected by user."
    db.commit()
    db.refresh(patch)

    _record_timeline_event(
        db,
        inv.id,
        event_type="patch_rejected",
        event_status="completed",
        description=f"Patch for {patch.file_path} rejected by user; repository files unchanged.",
        file_path=patch.file_path,
        details={"patch_id": patch.id, "note": patch.decision_note},
    )
    logger.info("Rejected patch '%s' for investigation '%s'", patch.id, inv.id)
    return _to_patch_response(db, patch)


def rollback_patch(
    db: Session,
    investigation_id: str,
    note: str | None = None,
) -> ProposedPatchResponse:
    """Restore the pre-patch backup snapshot for an applied patch."""
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Investigation not found.")

    patch = _get_latest_patch(db, investigation_id)
    if patch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No patch found.")

    if patch.status != "approved_applied":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only an applied patch can be rolled back (current status: '{patch.status}').",
        )

    backup = db.scalar(
        select(PatchBackup)
        .where(PatchBackup.patch_id == patch.id)
        .order_by(PatchBackup.created_at.desc())
    )
    if backup is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No backup snapshot found for this applied patch.",
        )

    _, repo_root = validate_project_root(db, inv.project_id)
    try:
        target = resolve_safe_repo_path(repo_root, backup.file_path)
    except RepositoryPathError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    try:
        target.write_text(backup.backup_content, encoding="utf-8")
        invalidate_repo_index(repo_root)
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to restore backup file: {exc}",
        ) from exc

    now = _utc_now()
    backup.restored_at = now
    patch.status = "rolled_back"
    patch.rolled_back_at = now
    patch.decision_note = note.strip() if note and note.strip() else "Rolled back to pre-patch backup."
    db.commit()
    db.refresh(patch)

    _record_timeline_event(
        db,
        inv.id,
        event_type="patch_rolled_back",
        event_status="completed",
        description=f"Rolled back {backup.file_path} to exact pre-patch backup.",
        file_path=backup.file_path,
        details={"patch_id": patch.id, "backup_id": backup.id, "note": patch.decision_note},
    )
    logger.info("Rolled back patch '%s' on %s", patch.id, backup.file_path)
    return _to_patch_response(db, patch)
