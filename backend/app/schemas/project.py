"""Pydantic schemas for project management and repository inspection."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ProjectCreateRequest(BaseModel):
    """Request payload for registering a local repository."""

    repo_path: str = Field(..., min_length=1, max_length=1024)
    name: str | None = Field(default=None, max_length=200)


class LanguageStat(BaseModel):
    """Detected programming language count."""

    language: str
    file_count: int


class ProjectResponse(BaseModel):
    """Registered project metadata and repository overview."""

    id: str
    name: str
    repo_path: str
    detected_languages: list[LanguageStat]
    important_files: list[str]
    file_count: int
    read_only: bool = True
    inspection_note: str = "Read-only inspection: DevPilot does not execute or modify repository files in this mode."
    created_at: datetime
    updated_at: datetime


class TreeNode(BaseModel):
    """Node inside a repository directory tree."""

    name: str
    path: str
    type: Literal["directory", "file"]
    size_bytes: int | None = None
    language: str | None = None
    children: list["TreeNode"] | None = None


class RepositoryTreeResponse(BaseModel):
    """Directory tree response for a registered repository."""

    project_id: str
    repo_path: str
    root: TreeNode
    total_files: int
    total_directories: int
    truncated: bool
    excluded_dirs_applied: list[str]


class SnippetLine(BaseModel):
    """Single numbered source line in a snippet or file preview."""

    line_number: int
    content: str
    is_match: bool = False


class SearchMatch(BaseModel):
    """Source-code search hit with contextual lines."""

    file_path: str
    line_number: int
    line_text: str
    language: str | None = None
    snippet: list[SnippetLine]


class RepositorySearchResponse(BaseModel):
    """Aggregated source-code search results."""

    project_id: str
    query: str
    total_matches: int
    truncated: bool
    files_scanned: int
    files_skipped: int
    matches: list[SearchMatch]


class FileContentResponse(BaseModel):
    """Read-only line-numbered file excerpt."""

    project_id: str
    file_path: str
    language: str | None = None
    size_bytes: int
    total_lines: int
    start_line: int
    end_line: int
    lines: list[SnippetLine]
    truncated: bool
