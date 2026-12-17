"""Read-only repository inspection, tree generation, and file reading services."""

import logging
import os
import threading
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from app.core.config import Settings
from app.schemas.project import (
    FileContentResponse,
    LanguageStat,
    RepositoryTreeResponse,
    SnippetLine,
    TreeNode,
)
from app.security.filters import (
    EXCLUDED_DIRS,
    detect_language,
    is_binary_file,
    is_excluded_dir,
    is_important_file,
    is_secret_file,
    redact_secrets,
)
from app.security.path_guard import RepositoryPathError, resolve_safe_repo_path

logger = logging.getLogger(__name__)


@dataclass
class RepoSummary:
    """Aggregated read-only repository metadata."""

    detected_languages: list[LanguageStat]
    important_files: list[str]
    file_count: int


@dataclass
class _CachedRepoIndex:
    """Cached repository summary and tree paired with filesystem fingerprint."""

    fingerprint: tuple[tuple[str, int, int], ...]
    summary: RepoSummary
    tree: RepositoryTreeResponse


_INDEX_LOCK = threading.Lock()
_REPO_INDEX_CACHE: dict[tuple[str, int, int], _CachedRepoIndex] = {}


def _compute_repo_fingerprint(repo_root: Path, settings: Settings) -> tuple[tuple[str, int, int], ...]:
    """Compute a lightweight sorted (rel_path, size, mtime_ns) tuple for cache invalidation."""
    root_resolved = repo_root.resolve()
    records: list[tuple[str, int, int]] = []
    visited = 0

    def walk(current_dir: Path, depth: int) -> None:
        nonlocal visited
        if depth > settings.max_tree_depth or visited >= settings.max_tree_nodes:
            return
        for entry in _iter_safe_entries(current_dir):
            if visited >= settings.max_tree_nodes:
                return
            entry_path = Path(entry.path)
            if not _is_safe_child(entry_path, root_resolved):
                continue
            if entry.is_dir(follow_symlinks=False):
                if is_excluded_dir(entry.name):
                    continue
                visited += 1
                try:
                    st = entry.stat(follow_symlinks=False)
                    records.append((entry_path.relative_to(root_resolved).as_posix() + "/", 0, st.st_mtime_ns))
                except OSError:
                    pass
                walk(entry_path, depth + 1)
            elif entry.is_file(follow_symlinks=False):
                if is_secret_file(entry_path):
                    continue
                visited += 1
                try:
                    st = entry.stat(follow_symlinks=False)
                    records.append((entry_path.relative_to(root_resolved).as_posix(), st.st_size, st.st_mtime_ns))
                except OSError:
                    pass

    walk(root_resolved, 0)
    return tuple(records)


def invalidate_repo_index(repo_root: Path) -> None:
    """Explicitly invalidate any cached repository index for repo_root."""
    resolved_str = str(repo_root.resolve())
    with _INDEX_LOCK:
        stale_keys = [k for k in _REPO_INDEX_CACHE if k[0] == resolved_str]
        for key in stale_keys:
            _REPO_INDEX_CACHE.pop(key, None)


def get_or_build_repo_index(
    project_id: str,
    repo_root: Path,
    settings: Settings,
) -> tuple[RepoSummary, RepositoryTreeResponse, bool]:
    """Return (summary, tree, cache_hit) using mtime/size fingerprinting to prevent stale data."""
    root_resolved = repo_root.resolve()
    cache_key = (str(root_resolved), settings.max_tree_nodes, settings.max_tree_depth)
    fingerprint = _compute_repo_fingerprint(root_resolved, settings)

    with _INDEX_LOCK:
        cached = _REPO_INDEX_CACHE.get(cache_key)
        if cached is not None and cached.fingerprint == fingerprint:
            tree_copy = cached.tree.model_copy(update={"project_id": project_id})
            return cached.summary, tree_copy, True

    summary = scan_repository_summary(root_resolved, settings)
    tree = build_directory_tree(project_id, root_resolved, settings)
    with _INDEX_LOCK:
        if len(_REPO_INDEX_CACHE) >= 32:
            _REPO_INDEX_CACHE.clear()
        _REPO_INDEX_CACHE[cache_key] = _CachedRepoIndex(
            fingerprint=fingerprint,
            summary=summary,
            tree=tree,
        )
    return summary, tree, False


def _is_safe_child(entry_path: Path, root_resolved: Path) -> bool:
    """Ensure symlinks cannot escape the repository boundary."""
    if entry_path.is_symlink():
        try:
            target = entry_path.resolve(strict=True)
        except OSError:
            return False
        return target.is_relative_to(root_resolved)
    return True


def _iter_safe_entries(directory: Path) -> list[os.DirEntry[str]]:
    """Safely list directory entries, returning empty list on permission/OS error."""
    try:
        with os.scandir(directory) as scanner:
            entries = list(scanner)
    except (PermissionError, OSError) as exc:
        logger.warning("Skipping unreadable directory %s: %s", directory, exc)
        return []
    entries.sort(key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()))
    return entries


def scan_repository_summary(repo_root: Path, settings: Settings) -> RepoSummary:
    """Walk a repository read-only to collect language stats and key project files."""
    root_resolved = repo_root.resolve()
    language_counts: Counter[str] = Counter()
    important_files: list[str] = []
    file_count = 0
    visited_nodes = 0

    def walk(current_dir: Path, depth: int) -> None:
        nonlocal file_count, visited_nodes
        if depth > settings.max_tree_depth or visited_nodes >= settings.max_tree_nodes:
            return

        for entry in _iter_safe_entries(current_dir):
            if visited_nodes >= settings.max_tree_nodes:
                return
            entry_path = Path(entry.path)
            if not _is_safe_child(entry_path, root_resolved):
                continue

            if entry.is_dir(follow_symlinks=False):
                if is_excluded_dir(entry.name):
                    continue
                visited_nodes += 1
                walk(entry_path, depth + 1)
                continue

            if entry.is_file(follow_symlinks=False):
                if is_secret_file(entry_path):
                    continue
                visited_nodes += 1
                file_count += 1
                lang = detect_language(entry_path)
                if lang:
                    language_counts[lang] += 1
                if is_important_file(entry_path):
                    rel_path = entry_path.relative_to(root_resolved).as_posix()
                    important_files.append(rel_path)

    walk(root_resolved, 0)
    detected_languages = [
        LanguageStat(language=lang, file_count=count)
        for lang, count in language_counts.most_common()
    ]
    important_files.sort()
    return RepoSummary(
        detected_languages=detected_languages,
        important_files=important_files,
        file_count=file_count,
    )


def build_directory_tree(
    project_id: str,
    repo_root: Path,
    settings: Settings,
) -> RepositoryTreeResponse:
    """Build an exclusion-filtered hierarchical directory tree for a repository."""
    root_resolved = repo_root.resolve()
    total_files = 0
    total_directories = 0
    node_count = 0
    truncated = False

    def build_node(current_dir: Path, rel_path: str, name: str, depth: int) -> TreeNode:
        nonlocal total_files, total_directories, node_count, truncated
        children: list[TreeNode] = []

        if depth >= settings.max_tree_depth:
            truncated = True
            return TreeNode(name=name, path=rel_path, type="directory", children=children)

        for entry in _iter_safe_entries(current_dir):
            if node_count >= settings.max_tree_nodes:
                truncated = True
                break

            entry_path = Path(entry.path)
            if not _is_safe_child(entry_path, root_resolved):
                continue

            child_rel = f"{rel_path}/{entry.name}" if rel_path else entry.name

            if entry.is_dir(follow_symlinks=False):
                if is_excluded_dir(entry.name):
                    continue
                node_count += 1
                total_directories += 1
                children.append(build_node(entry_path, child_rel, entry.name, depth + 1))
            elif entry.is_file(follow_symlinks=False):
                if is_secret_file(entry_path):
                    continue
                node_count += 1
                total_files += 1
                try:
                    size_bytes = entry.stat(follow_symlinks=False).st_size
                except OSError:
                    size_bytes = None
                children.append(
                    TreeNode(
                        name=entry.name,
                        path=child_rel,
                        type="file",
                        size_bytes=size_bytes,
                        language=detect_language(entry_path),
                    )
                )

        return TreeNode(name=name, path=rel_path, type="directory", children=children)

    root_node = build_node(root_resolved, "", root_resolved.name or str(root_resolved), 0)
    return RepositoryTreeResponse(
        project_id=project_id,
        repo_path=str(root_resolved),
        root=root_node,
        total_files=total_files,
        total_directories=total_directories,
        truncated=truncated,
        excluded_dirs_applied=sorted(EXCLUDED_DIRS),
    )


def read_safe_file_excerpt(
    project_id: str,
    repo_root: Path,
    relative_path: str,
    settings: Settings,
    start_line: int = 1,
    end_line: int = 200,
) -> FileContentResponse:
    """Read a bounded, line-numbered text excerpt after validating bounds and filters."""
    target = resolve_safe_repo_path(repo_root, relative_path)
    if not target.is_file():
        raise RepositoryPathError("Requested path is not a readable file.", status_code=400)

    try:
        size_bytes = target.stat().st_size
    except OSError as exc:
        raise RepositoryPathError(f"Unable to inspect file metadata: {exc}", status_code=400) from exc

    if size_bytes > settings.max_file_size_bytes:
        raise RepositoryPathError(
            f"File exceeds maximum inspectable size limit ({settings.max_file_size_bytes} bytes).",
            status_code=413,
        )

    if is_binary_file(target):
        raise RepositoryPathError("Binary files cannot be previewed as text.", status_code=415)

    try:
        raw_text = target.read_text(encoding="utf-8", errors="replace")
    except (PermissionError, OSError) as exc:
        raise RepositoryPathError(f"Unable to read file: {exc}", status_code=403) from exc

    all_lines = raw_text.splitlines()
    total_lines = len(all_lines)
    safe_start = max(1, start_line)
    safe_end = min(total_lines, max(safe_start, end_line), safe_start + 399)

    excerpt_lines = []
    if total_lines > 0 and safe_start <= total_lines:
        for idx in range(safe_start, safe_end + 1):
            line_text = redact_secrets(all_lines[idx - 1])
            if len(line_text) > settings.max_snippet_chars:
                line_text = f"{line_text[: settings.max_snippet_chars]}..."
            excerpt_lines.append(SnippetLine(line_number=idx, content=line_text, is_match=False))

    rel_display = target.relative_to(repo_root.resolve()).as_posix()
    return FileContentResponse(
        project_id=project_id,
        file_path=rel_display,
        language=detect_language(target),
        size_bytes=size_bytes,
        total_lines=total_lines,
        start_line=safe_start if total_lines > 0 else 0,
        end_line=safe_end if total_lines > 0 else 0,
        lines=excerpt_lines,
        truncated=safe_end < total_lines,
    )
