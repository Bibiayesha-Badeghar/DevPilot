"""Project registration and persistence service."""

import logging
from pathlib import Path

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.project import Project
from app.schemas.project import LanguageStat, ProjectCreateRequest, ProjectResponse
from app.security.path_guard import RepositoryPathError, validate_repo_root
from app.services.repository_service import scan_repository_summary

logger = logging.getLogger(__name__)


def _to_project_response(project: Project) -> ProjectResponse:
    """Convert a Project ORM row into a validated Pydantic response."""
    languages = [
        LanguageStat(
            language=str(item.get("language", "Unknown")),
            file_count=int(item.get("file_count", 0)),
        )
        for item in (project.detected_languages or [])
    ]
    return ProjectResponse(
        id=project.id,
        name=project.name,
        repo_path=project.repo_path,
        detected_languages=languages,
        important_files=list(project.important_files or []),
        file_count=project.file_count,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


def register_project(
    db: Session,
    payload: ProjectCreateRequest,
    settings: Settings,
) -> ProjectResponse:
    """Validate a local repository directory, inspect it read-only, and persist metadata."""
    try:
        resolved_root = validate_repo_root(payload.repo_path)
    except RepositoryPathError as exc:
        logger.warning("Rejected repository registration for '%s': %s", payload.repo_path, exc.message)
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    canonical_path = str(resolved_root)
    existing = db.scalar(select(Project).where(Project.repo_path == canonical_path))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Repository is already registered under project '{existing.name}' ({existing.id}).",
        )

    summary = scan_repository_summary(resolved_root, settings)
    project_name = (payload.name or "").strip() or resolved_root.name or canonical_path

    project = Project(
        name=project_name,
        repo_path=canonical_path,
        detected_languages=[lang.model_dump() for lang in summary.detected_languages],
        important_files=summary.important_files,
        file_count=summary.file_count,
    )
    db.add(project)
    db.commit()
    db.refresh(project)

    logger.info(
        "Registered project '%s' (%s) with %d inspectable files",
        project.name,
        project.id,
        project.file_count,
    )
    return _to_project_response(project)


def list_projects(db: Session) -> list[ProjectResponse]:
    """Return all registered projects ordered by newest first."""
    rows = db.scalars(select(Project).order_by(Project.created_at.desc())).all()
    return [_to_project_response(row) for row in rows]


def get_project_record(db: Session, project_id: str) -> Project:
    """Fetch a registered project ORM row or raise 404."""
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project '{project_id}' was not found.",
        )
    return project


def get_project_overview(
    db: Session,
    project_id: str,
    settings: Settings,
) -> ProjectResponse:
    """Fetch a project overview and refresh live summary if directory is accessible."""
    project = get_project_record(db, project_id)
    try:
        resolved_root = validate_repo_root(project.repo_path)
    except RepositoryPathError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    summary = scan_repository_summary(resolved_root, settings)
    project.detected_languages = [lang.model_dump() for lang in summary.detected_languages]
    project.important_files = summary.important_files
    project.file_count = summary.file_count
    db.commit()
    db.refresh(project)
    return _to_project_response(project)


def validate_project_root(db: Session, project_id: str) -> tuple[Project, Path]:
    """Retrieve a project and re-validate its repository directory boundary."""
    project = get_project_record(db, project_id)
    try:
        resolved_root = validate_repo_root(project.repo_path)
    except RepositoryPathError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return project, resolved_root
