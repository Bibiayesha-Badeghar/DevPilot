"""Path validation and workspace boundary guards for untrusted repositories."""

import os
from pathlib import Path

from app.security.filters import is_excluded_path, is_secret_file


class RepositoryPathError(Exception):
    """Raised when a repository path is invalid, inaccessible, or outside bounds."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def validate_repo_root(raw_path: str) -> Path:
    """Validate an absolute local directory path and verify read/list access."""
    if not raw_path or not raw_path.strip():
        raise RepositoryPathError("Repository path must not be empty.", status_code=400)
    if "\x00" in raw_path:
        raise RepositoryPathError("Repository path contains invalid characters.", status_code=400)

    candidate = Path(raw_path.strip())
    if not candidate.is_absolute():
        raise RepositoryPathError(
            "Repository path must be an absolute local directory path.",
            status_code=400,
        )

    try:
        resolved = candidate.resolve(strict=True)
    except FileNotFoundError as exc:
        raise RepositoryPathError(
            f"Repository path does not exist: {candidate}",
            status_code=400,
        ) from exc
    except OSError as exc:
        raise RepositoryPathError(
            f"Repository path could not be accessed: {exc}",
            status_code=400,
        ) from exc

    if not resolved.is_dir():
        raise RepositoryPathError(
            f"Repository path is not a directory: {resolved}",
            status_code=400,
        )

    try:
        with os.scandir(resolved) as entries:
            next(entries, None)
    except PermissionError as exc:
        raise RepositoryPathError(
            f"Permission denied accessing repository directory: {resolved}",
            status_code=403,
        ) from exc
    except OSError as exc:
        raise RepositoryPathError(
            f"Unable to read repository directory: {exc}",
            status_code=400,
        ) from exc

    return resolved


def resolve_safe_repo_path(repo_root: Path, relative_path: str) -> Path:
    """Resolve a relative path strictly inside repo_root, blocking traversal and secrets."""
    if not relative_path or not relative_path.strip():
        raise RepositoryPathError("File path must not be empty.", status_code=400)
    if "\x00" in relative_path:
        raise RepositoryPathError("File path contains invalid null byte.", status_code=400)

    normalized = relative_path.strip().replace("\\", "/")
    rel = Path(normalized)
    if rel.is_absolute() or normalized.startswith("/") or (len(normalized) >= 2 and normalized[1] == ":"):
        raise RepositoryPathError(
            "Absolute paths are not permitted inside repository queries.",
            status_code=403,
        )

    root_resolved = repo_root.resolve()
    # Walk segments before final resolution to reject symlink escapes and '..'
    current = root_resolved
    for part in rel.parts:
        if part in ("", "."):
            continue
        if part == "..":
            raise RepositoryPathError(
                "Path traversal outside the repository is not permitted.",
                status_code=403,
            )
        current = current / part
        if current.is_symlink():
            try:
                link_target = current.resolve(strict=True)
            except OSError as exc:
                raise RepositoryPathError(
                    "Symlink target cannot be resolved safely.",
                    status_code=403,
                ) from exc
            if not link_target.is_relative_to(root_resolved):
                raise RepositoryPathError(
                    "Symlink pointing outside the repository is not permitted.",
                    status_code=403,
                )

    try:
        resolved_target = (root_resolved / rel).resolve(strict=True)
    except FileNotFoundError as exc:
        raise RepositoryPathError(
            f"File not found inside repository: {normalized}",
            status_code=404,
        ) from exc
    except OSError as exc:
        raise RepositoryPathError(
            f"Unable to access file inside repository: {exc}",
            status_code=400,
        ) from exc

    if not resolved_target.is_relative_to(root_resolved):
        raise RepositoryPathError(
            "Resolved path escapes the registered repository boundary.",
            status_code=403,
        )

    if is_secret_file(resolved_target) or is_excluded_path(resolved_target, root_resolved):
        raise RepositoryPathError(
            "Access to excluded or sensitive files is restricted.",
            status_code=403,
        )

    return resolved_target
