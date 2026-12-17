"""API routes for project registration and read-only repository inspection."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.database import get_db
from app.schemas.project import (
    FileContentResponse,
    ProjectCreateRequest,
    ProjectResponse,
    RepositorySearchResponse,
    RepositoryTreeResponse,
)
from app.security.path_guard import RepositoryPathError
from app.services.project_service import (
    get_project_overview,
    list_projects,
    register_project,
    validate_project_root,
)
from app.services.repository_service import build_directory_tree, read_safe_file_excerpt
from app.services.search_service import search_repository

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/projects", tags=["projects"])


@router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a local repository directory",
)
def create_project(
    payload: ProjectCreateRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProjectResponse:
    """Validate and register an absolute local repository path."""
    return register_project(db=db, payload=payload, settings=settings)


@router.get(
    "",
    response_model=list[ProjectResponse],
    summary="List registered local repositories",
)
def get_projects(db: Session = Depends(get_db)) -> list[ProjectResponse]:
    """Return all registered projects."""
    return list_projects(db=db)


@router.get(
    "/{project_id}",
    response_model=ProjectResponse,
    summary="Get project overview and detected languages",
)
def get_project(
    project_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProjectResponse:
    """Return repository overview, detected languages, and important files."""
    return get_project_overview(db=db, project_id=project_id, settings=settings)


@router.get(
    "/{project_id}/files",
    response_model=RepositoryTreeResponse,
    summary="Get filtered directory tree for a registered repository",
)
def get_project_files(
    project_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RepositoryTreeResponse:
    """Generate a read-only directory tree excluding caches, venvs, and secret files."""
    _, repo_root = validate_project_root(db=db, project_id=project_id)
    return build_directory_tree(project_id=project_id, repo_root=repo_root, settings=settings)


@router.get(
    "/{project_id}/search",
    response_model=RepositorySearchResponse,
    summary="Search source code inside a registered repository",
)
def search_project_files(
    project_id: str,
    q: str = Query(..., min_length=1, max_length=200, description="Text query to search for"),
    limit: int = Query(default=50, ge=1, le=200),
    context_lines: int = Query(default=2, ge=0, le=5),
    case_sensitive: bool = Query(default=False),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RepositorySearchResponse:
    """Search non-secret text files and return line-numbered contextual snippets."""
    _, repo_root = validate_project_root(db=db, project_id=project_id)
    if not q.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Search query must not be blank.",
        )
    return search_repository(
        project_id=project_id,
        repo_root=repo_root,
        query=q,
        settings=settings,
        limit=limit,
        context_lines=context_lines,
        case_sensitive=case_sensitive,
    )


@router.get(
    "/{project_id}/file",
    response_model=FileContentResponse,
    summary="Read a bounded, line-numbered excerpt of a repository file",
)
def read_project_file(
    project_id: str,
    path: str = Query(..., min_length=1, max_length=512, description="Relative path inside repository"),
    start_line: int = Query(default=1, ge=1),
    end_line: int = Query(default=200, ge=1),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> FileContentResponse:
    """Safely read a bounded text excerpt after path traversal and secret checks."""
    _, repo_root = validate_project_root(db=db, project_id=project_id)
    try:
        return read_safe_file_excerpt(
            project_id=project_id,
            repo_root=repo_root,
            relative_path=path,
            settings=settings,
            start_line=start_line,
            end_line=end_line,
        )
    except RepositoryPathError as exc:
        logger.warning(
            "Blocked file read for project '%s' path '%s': %s",
            project_id,
            path,
            exc.message,
        )
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
