"""Read-only source-code search service with security exclusions and snippet extraction."""

import logging
import os
from pathlib import Path

from app.core.config import Settings
from app.schemas.project import RepositorySearchResponse, SearchMatch, SnippetLine
from app.security.filters import (
    detect_language,
    is_binary_file,
    is_excluded_dir,
    is_secret_file,
    redact_secrets,
)

logger = logging.getLogger(__name__)


def _truncate_line(text: str, max_chars: int) -> str:
    """Cap snippet line length to keep payloads bounded."""
    if len(text) <= max_chars:
        return text
    return f"{text[:max_chars]}..."


def search_repository(
    project_id: str,
    repo_root: Path,
    query: str,
    settings: Settings,
    limit: int | None = None,
    context_lines: int = 2,
    case_sensitive: bool = False,
) -> RepositorySearchResponse:
    """Search non-secret text files inside repo_root and return contextual snippets."""
    cleaned_query = query.strip()
    if not cleaned_query:
        return RepositorySearchResponse(
            project_id=project_id,
            query="",
            total_matches=0,
            truncated=False,
            files_scanned=0,
            files_skipped=0,
            matches=[],
        )

    effective_limit = min(limit or settings.max_search_results, 200)
    safe_context = max(0, min(context_lines, 5))
    needle = cleaned_query if case_sensitive else cleaned_query.lower()

    root_resolved = repo_root.resolve()
    matches: list[SearchMatch] = []
    files_scanned = 0
    files_skipped = 0
    truncated = False

    def walk(current_dir: Path, depth: int) -> None:
        nonlocal files_scanned, files_skipped, truncated
        if truncated or depth > settings.max_tree_depth or files_scanned >= settings.max_tree_nodes:
            if files_scanned >= settings.max_tree_nodes:
                truncated = True
            return

        try:
            with os.scandir(current_dir) as scanner:
                entries = sorted(
                    list(scanner),
                    key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()),
                )
        except (PermissionError, OSError) as exc:
            logger.warning("Skipping unreadable directory during search %s: %s", current_dir, exc)
            return

        for entry in entries:
            if truncated or files_scanned >= settings.max_tree_nodes:
                if files_scanned >= settings.max_tree_nodes:
                    truncated = True
                return

            entry_path = Path(entry.path)
            if entry_path.is_symlink():
                try:
                    if not entry_path.resolve(strict=True).is_relative_to(root_resolved):
                        files_skipped += 1
                        continue
                except OSError:
                    files_skipped += 1
                    continue

            if entry.is_dir(follow_symlinks=False):
                if is_excluded_dir(entry.name):
                    continue
                walk(entry_path, depth + 1)
                continue

            if not entry.is_file(follow_symlinks=False):
                continue

            if is_secret_file(entry_path):
                files_skipped += 1
                continue

            try:
                size_bytes = entry.stat(follow_symlinks=False).st_size
            except OSError:
                files_skipped += 1
                continue

            if size_bytes > settings.max_file_size_bytes or is_binary_file(entry_path):
                files_skipped += 1
                continue

            try:
                content = entry_path.read_text(encoding="utf-8", errors="replace")
            except (PermissionError, OSError) as exc:
                logger.warning("Skipping unreadable file during search %s: %s", entry_path, exc)
                files_skipped += 1
                continue

            files_scanned += 1
            lines = content.splitlines()
            rel_path = entry_path.relative_to(root_resolved).as_posix()
            language = detect_language(entry_path)

            for idx, line in enumerate(lines, start=1):
                haystack = line if case_sensitive else line.lower()
                if needle not in haystack:
                    continue

                start_idx = max(1, idx - safe_context)
                end_idx = min(len(lines), idx + safe_context)
                snippet = [
                    SnippetLine(
                        line_number=line_no,
                        content=_truncate_line(
                            redact_secrets(lines[line_no - 1]),
                            settings.max_snippet_chars,
                        ),
                        is_match=(line_no == idx),
                    )
                    for line_no in range(start_idx, end_idx + 1)
                ]

                matches.append(
                    SearchMatch(
                        file_path=rel_path,
                        line_number=idx,
                        line_text=_truncate_line(redact_secrets(line.strip()), settings.max_snippet_chars),
                        language=language,
                        snippet=snippet,
                    )
                )

                if len(matches) >= effective_limit:
                    truncated = True
                    return

    walk(root_resolved, 0)
    return RepositorySearchResponse(
        project_id=project_id,
        query=cleaned_query,
        total_matches=len(matches),
        truncated=truncated,
        files_scanned=files_scanned,
        files_skipped=files_skipped,
        matches=matches,
    )
