"""Read-only Git commit history inspection for localized investigation files."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from sqlalchemy.orm import Session

from app.schemas.investigation import GitCommitRecord, InvestigationGitHistoryResponse
from app.security.path_guard import RepositoryPathError, resolve_safe_repo_path
from app.services.investigation_service import get_investigation_or_404
from app.services.project_service import validate_project_root

_COMMIT_MARKER = "__DP_COMMIT__"
_FIELD_SEP = "\x1f"


def _git_env() -> dict[str, str]:
    """Build a minimal environment for non-interactive read-only git calls."""
    env: dict[str, str] = {"GIT_TERMINAL_PROMPT": "0"}
    for key in ("PATH", "SYSTEMROOT", "WINDIR", "TMP", "TEMP", "HOME"):
        value = os.environ.get(key)
        if value:
            env[key] = value
    return env


def _filter_safe_relative_paths(repo_root: Path, raw_paths: list[str]) -> list[str]:
    """Validate localized file paths strictly inside repo_root before passing to git."""
    safe_paths: list[str] = []
    seen: set[str] = set()
    root_resolved = repo_root.resolve()
    for raw in raw_paths:
        if not isinstance(raw, str) or not raw.strip():
            continue
        try:
            resolved = resolve_safe_repo_path(root_resolved, raw)
            rel_posix = resolved.relative_to(root_resolved).as_posix()
        except (RepositoryPathError, ValueError):
            continue
        if rel_posix and rel_posix not in seen:
            seen.add(rel_posix)
            safe_paths.append(rel_posix)
    return safe_paths


def _parse_git_log_output(stdout: str) -> list[GitCommitRecord]:
    """Parse formatted `git log --name-only` records cleanly."""
    commits: list[GitCommitRecord] = []
    for block in stdout.split(_COMMIT_MARKER):
        stripped = block.strip()
        if not stripped:
            continue
        lines = [line.strip() for line in stripped.splitlines() if line.strip()]
        if not lines:
            continue
        parts = lines[0].split(_FIELD_SEP, maxsplit=4)
        if len(parts) < 5:
            continue
        commit_hash, short_hash, author, committed_at, subject = parts
        touched = list(dict.fromkeys(lines[1:]))
        commits.append(
            GitCommitRecord(
                commit_hash=commit_hash,
                short_hash=short_hash,
                author=author,
                committed_at=committed_at,
                subject=subject,
                files_touched=touched,
            )
        )
    return commits


def get_investigation_git_history(
    db: Session,
    investigation_id: str,
    limit: int = 12,
) -> InvestigationGitHistoryResponse:
    """Return bounded, read-only Git history for files localized by an investigation."""
    inv = get_investigation_or_404(db, investigation_id)
    _, repo_root = validate_project_root(db, inv.project_id)
    safe_files = _filter_safe_relative_paths(repo_root, list(inv.relevant_files or []))
    env = _git_env()

    try:
        worktree_check = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--is-inside-work-tree"],
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            env=env,
        )
    except FileNotFoundError:
        return InvestigationGitHistoryResponse(
            investigation_id=investigation_id,
            git_available=False,
            files_queried=safe_files,
            commits=[],
            note="Git executable is not installed on the backend host.",
        )
    except subprocess.TimeoutExpired:
        return InvestigationGitHistoryResponse(
            investigation_id=investigation_id,
            git_available=False,
            files_queried=safe_files,
            commits=[],
            note="Timed out checking Git worktree metadata.",
        )

    if worktree_check.returncode != 0 or worktree_check.stdout.strip().lower() != "true":
        return InvestigationGitHistoryResponse(
            investigation_id=investigation_id,
            git_available=False,
            files_queried=safe_files,
            commits=[],
            note="Registered repository directory does not contain Git commit history.",
        )

    capped_limit = max(1, min(limit, 25))
    cmd = [
        "git",
        "-C",
        str(repo_root),
        "log",
        f"-n{capped_limit}",
        "--date=iso-strict",
        "--name-only",
        f"--format={_COMMIT_MARKER}%H{_FIELD_SEP}%h{_FIELD_SEP}%an{_FIELD_SEP}%ad{_FIELD_SEP}%s",
        "--",
        *safe_files,
    ]
    try:
        log_proc = subprocess.run(
            cmd,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return InvestigationGitHistoryResponse(
            investigation_id=investigation_id,
            git_available=True,
            files_queried=safe_files,
            commits=[],
            note="Timed out reading Git commit log.",
        )

    if log_proc.returncode != 0:
        return InvestigationGitHistoryResponse(
            investigation_id=investigation_id,
            git_available=True,
            files_queried=safe_files,
            commits=[],
            note="No Git commits available yet for the queried paths.",
        )

    commits = _parse_git_log_output(log_proc.stdout)
    note = (
        "Read-only commit log touching localized files (chronological context only, not proof of defect origin)."
        if safe_files
        else "Read-only repository commit log (no localized files narrowed yet)."
    )
    return InvestigationGitHistoryResponse(
        investigation_id=investigation_id,
        git_available=True,
        files_queried=safe_files,
        commits=commits,
        note=note,
    )
