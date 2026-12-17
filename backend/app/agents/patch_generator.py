"""Patch generator producing unified diffs from investigation evidence without modifying files."""

import ast
import difflib
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import Settings
from app.models.investigation import EvidenceRecord, Investigation
from app.security.filters import is_binary_file
from app.security.path_guard import RepositoryPathError, resolve_safe_repo_path
from app.services.llm.base import BaseLLMProvider, LLMProviderError


@dataclass
class PatchProposal:
    """In-memory patch proposal ready to be persisted as pending_approval or not_available."""

    available: bool
    file_path: str | None
    original_code: str
    proposed_code: str
    unified_diff: str
    original_sha256: str
    explanation: str
    supporting_evidence: list[str] = field(default_factory=list)
    potential_risks: list[str] = field(default_factory=list)
    generation_mode: str = "deterministic_ast"


def sha256_text(text: str) -> str:
    """Compute SHA-256 hex digest of UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_unified_diff(file_path: str, original_code: str, proposed_code: str) -> str:
    """Compute standard unified diff between original and proposed code."""
    original_lines = original_code.splitlines(keepends=True)
    proposed_lines = proposed_code.splitlines(keepends=True)
    diff_lines = difflib.unified_diff(
        original_lines,
        proposed_lines,
        fromfile=f"a/{file_path}",
        tofile=f"b/{file_path}",
    )
    return "".join(diff_lines)


def _call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _find_duplicate_helper_assignment(
    source_text: str,
) -> tuple[str, str, int, int, int, str, str] | None:
    """Find sequential `var1 = fn(...)` followed by `var2 = fn(var1, ...)` in a Python function.

    Returns (fn_name, callee_name, stmt2_start_line, stmt2_end_line, fn_end_line, var1, var2).
    """
    try:
        tree = ast.parse(source_text)
    except SyntaxError:
        return None

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = node.body
        for idx in range(len(body) - 1):
            stmt1 = body[idx]
            stmt2 = body[idx + 1]
            if not (isinstance(stmt1, ast.Assign) and isinstance(stmt2, ast.Assign)):
                continue
            if len(stmt1.targets) != 1 or len(stmt2.targets) != 1:
                continue
            t1, t2 = stmt1.targets[0], stmt2.targets[0]
            if not (isinstance(t1, ast.Name) and isinstance(t2, ast.Name)):
                continue
            if not (isinstance(stmt1.value, ast.Call) and isinstance(stmt2.value, ast.Call)):
                continue

            c1 = _call_name(stmt1.value.func)
            c2 = _call_name(stmt2.value.func)
            if not c1 or c1 != c2:
                continue

            # Check whether stmt2 passes t1.id into the same helper call
            arg_names = [
                arg.id for arg in stmt2.value.args if isinstance(arg, ast.Name)
            ] + [
                kw.value.id for kw in stmt2.value.keywords if isinstance(kw.value, ast.Name)
            ]
            if t1.id not in arg_names:
                continue

            s2_start = stmt2.lineno
            s2_end = getattr(stmt2, "end_lineno", s2_start)
            fn_end = getattr(node, "end_lineno", s2_end)
            return (node.name, c1, s2_start, s2_end, fn_end, t1.id, t2.id)

    return None


def _apply_deterministic_ast_fix(
    file_path: str,
    original_code: str,
) -> tuple[str, str, list[str]] | None:
    """Synthesize a minimal AST-verified fix when a duplicate sequential helper call is found."""
    match = _find_duplicate_helper_assignment(original_code)
    if match is None:
        return None

    fn_name, callee_name, s2_start, s2_end, fn_end, var1, var2 = match
    lines = original_code.splitlines(keepends=True)
    if s2_start < 1 or s2_end > len(lines):
        return None

    var_pattern = re.compile(rf"\b{re.escape(var2)}\b")
    new_lines: list[str] = []
    for line_no, line_text in enumerate(lines, start=1):
        if s2_start <= line_no <= s2_end:
            continue
        if s2_end < line_no <= fn_end and var1 != var2:
            line_text = var_pattern.sub(var1, line_text)
        new_lines.append(line_text)

    proposed_code = "".join(new_lines)
    if proposed_code == original_code:
        return None

    try:
        ast.parse(proposed_code)
    except SyntaxError:
        return None

    explanation = (
        f"Removed the redundant second invocation of `{callee_name}` inside `{fn_name}` "
        f"(lines {s2_start}–{s2_end}) and reused `{var1}` in subsequent expressions."
    )
    risks = [
        "If the second call was intentionally compounding or mutating state, removing it could change intended behavior.",
        "Patch has not been verified by running tests yet; run pytest after applying.",
    ]
    return proposed_code, explanation, risks


class PatchGenerator:
    """Generates candidate code patches grounded in investigation evidence."""

    def __init__(self, settings: Settings, llm_provider: BaseLLMProvider | None = None) -> None:
        self._settings = settings
        self._llm_provider = llm_provider

    def _read_candidate_source(self, repo_root: Path, rel_path: str) -> str | None:
        try:
            target = resolve_safe_repo_path(repo_root, rel_path)
            if not target.is_file():
                return None
            if target.stat().st_size > self._settings.max_file_size_bytes or is_binary_file(target):
                return None
            return target.read_text(encoding="utf-8", errors="replace")
        except (RepositoryPathError, OSError):
            return None

    def generate(
        self,
        *,
        investigation: Investigation,
        evidence_records: list[EvidenceRecord],
        repo_root: Path,
    ) -> PatchProposal:
        """Generate a proposed patch for a completed investigation without modifying disk."""
        supporting_evidence = [
            f"{ev.title} ({ev.file_path}:{ev.line_start})" if ev.file_path and ev.line_start else ev.title
            for ev in evidence_records[:6]
        ]

        relevant_files = list(investigation.relevant_files or [])
        if not relevant_files or investigation.confidence_level == "insufficient":
            return PatchProposal(
                available=False,
                file_path=None,
                original_code="",
                proposed_code="",
                unified_diff="",
                original_sha256="",
                explanation=(
                    "No automated patch was generated because the investigation did not localize "
                    "sufficient evidence or relevant files."
                ),
                supporting_evidence=supporting_evidence,
                potential_risks=["Generating a speculative patch without evidence risks introducing regressions."],
                generation_mode="none",
            )

        # Try LLM-assisted patch generation first if provider is configured
        if self._llm_provider is not None and self._llm_provider.is_available():
            for candidate_path in relevant_files[:3]:
                source = self._read_candidate_source(repo_root, candidate_path)
                if source is None:
                    continue
                try:
                    llm_patch = self._llm_provider.propose_patch(
                        {
                            "bug_report": investigation.bug_report,
                            "expected_behavior": investigation.expected_behavior,
                            "hypothesis": investigation.hypothesis,
                            "file_path": candidate_path,
                            "original_code": source,
                            "evidence": supporting_evidence,
                        }
                    )
                    if llm_patch.can_propose and llm_patch.proposed_code:
                        target_rel = (llm_patch.file_path or candidate_path).strip().replace("\\", "/")
                        if target_rel not in relevant_files:
                            continue
                        target_source = self._read_candidate_source(repo_root, target_rel)
                        if target_source is None or llm_patch.proposed_code == target_source:
                            continue
                        if target_rel.endswith(".py"):
                            try:
                                ast.parse(llm_patch.proposed_code)
                            except SyntaxError:
                                continue
                        diff = build_unified_diff(target_rel, target_source, llm_patch.proposed_code)
                        return PatchProposal(
                            available=True,
                            file_path=target_rel,
                            original_code=target_source,
                            proposed_code=llm_patch.proposed_code,
                            unified_diff=diff,
                            original_sha256=sha256_text(target_source),
                            explanation=llm_patch.explanation or "Proposed fix generated by configured LLM provider.",
                            supporting_evidence=supporting_evidence,
                            potential_risks=llm_patch.potential_risks
                            or ["Patch has not been verified by test execution yet."],
                            generation_mode="llm_assisted",
                        )
                except LLMProviderError:
                    break

        # Deterministic AST-based patch synthesis
        for candidate_path in relevant_files:
            if not candidate_path.endswith(".py"):
                continue
            source = self._read_candidate_source(repo_root, candidate_path)
            if source is None:
                continue
            ast_fix = _apply_deterministic_ast_fix(candidate_path, source)
            if ast_fix is not None:
                proposed_code, explanation, risks = ast_fix
                diff = build_unified_diff(candidate_path, source, proposed_code)
                return PatchProposal(
                    available=True,
                    file_path=candidate_path,
                    original_code=source,
                    proposed_code=proposed_code,
                    unified_diff=diff,
                    original_sha256=sha256_text(source),
                    explanation=explanation,
                    supporting_evidence=supporting_evidence,
                    potential_risks=risks,
                    generation_mode="deterministic_ast",
                )

        return PatchProposal(
            available=False,
            file_path=relevant_files[0],
            original_code="",
            proposed_code="",
            unified_diff="",
            original_sha256="",
            explanation=(
                "Deterministic Limited Mode could not automatically synthesize a safe patch "
                f"for `{relevant_files[0]}`. Review the collected evidence or enable an LLM provider."
            ),
            supporting_evidence=supporting_evidence,
            potential_risks=["Automated deterministic patching only handles verified AST patterns to avoid unsafe edits."],
            generation_mode="deterministic_ast",
        )
