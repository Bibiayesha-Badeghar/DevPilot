"""Evidence collector translating verified tool outputs into deduplicated EvidenceRecords."""

from typing import Any

from sqlalchemy.orm import Session

from app.agents.bug_investigator import RankedCandidate, WorkflowTrace, classify_file_role
from app.models.investigation import EvidenceRecord
from app.tools.base import ToolResult


class EvidenceCollector:
    """Persists strictly categorized confirmed facts and observed evidence in SQLite."""

    def __init__(self, db: Session, investigation_id: str) -> None:
        self._db = db
        self._investigation_id = investigation_id

    def add_record(
        self,
        *,
        epistemic_category: str,
        source_tool: str,
        title: str,
        summary: str,
        file_path: str | None = None,
        line_start: int | None = None,
        line_end: int | None = None,
        snippet: list[dict[str, Any]] | None = None,
        relevance_score: float = 0.0,
    ) -> EvidenceRecord:
        record = EvidenceRecord(
            investigation_id=self._investigation_id,
            epistemic_category=epistemic_category,
            source_tool=source_tool,
            title=title[:200],
            summary=summary,
            file_path=file_path,
            line_start=line_start,
            line_end=line_end,
            snippet=snippet or [],
            relevance_score=relevance_score,
        )
        self._db.add(record)
        self._db.commit()
        self._db.refresh(record)
        return record

    def collect_repository_facts(self, repo_result: ToolResult) -> list[EvidenceRecord]:
        """Record confirmed facts produced by RepositoryAnalyzerTool."""
        if not repo_result.success:
            return []
        records: list[EvidenceRecord] = []
        file_count = repo_result.data.get("file_count", 0)
        languages = repo_result.data.get("detected_languages", [])
        test_files = repo_result.data.get("test_files", [])

        lang_summary = ", ".join(
            f"{item.get('language')} ({item.get('file_count')})" for item in languages
        ) or "none detected"
        records.append(
            self.add_record(
                epistemic_category="confirmed_fact",
                source_tool=repo_result.tool_name,
                title="Repository structure inspected",
                summary=(
                    f"Inspected {file_count} files across {repo_result.data.get('total_directories', 0)} directories. "
                    f"Languages: {lang_summary}."
                ),
                relevance_score=1.0,
            )
        )
        if test_files:
            records.append(
                self.add_record(
                    epistemic_category="confirmed_fact",
                    source_tool=repo_result.tool_name,
                    title="Test files located",
                    summary=f"Found {len(test_files)} test file(s): {', '.join(test_files[:8])}.",
                    file_path=str(test_files[0]),
                    relevance_score=0.9,
                )
            )
        return records

    def collect_search_observations(
        self,
        search_results: list[ToolResult],
        ranked_candidates: list[RankedCandidate],
    ) -> list[EvidenceRecord]:
        """Record top deduplicated source-code matches ordered by file relevance."""
        cand_lookup = {cand.file_path: cand for cand in ranked_candidates}
        all_hits: list[tuple[float, int, str, dict[str, Any], str]] = []

        role_order = {
            "implementation": 0,
            "test": 1,
            "config": 2,
            "other": 3,
            "template_or_asset": 4,
            "documentation": 5,
        }

        for result in search_results:
            if not result.success:
                continue
            query = str(result.data.get("query", ""))
            for match in result.data.get("matches", []):
                file_path = str(match.get("file_path", ""))
                line_no = int(match.get("line_number", 0))
                if not file_path or line_no <= 0:
                    continue
                cand = cand_lookup.get(file_path)
                role = cand.file_role if cand else classify_file_role(file_path)
                score = cand.score if cand else 1.0
                all_hits.append((score, role_order.get(role, 9), query, match, result.tool_name))

        # Process highest-ranked implementation/test matches first
        all_hits.sort(key=lambda item: (-item[0], item[1], str(item[3].get("file_path", "")), int(item[3].get("line_number", 0))))

        seen_lines_by_file: dict[str, list[int]] = {}
        incidental_count = 0
        records: list[EvidenceRecord] = []

        for score, _r_ord, query, match, tool_name in all_hits:
            file_path = str(match.get("file_path", ""))
            line_no = int(match.get("line_number", 0))
            role = cand_lookup[file_path].file_role if file_path in cand_lookup else classify_file_role(file_path)

            if role in ("template_or_asset", "documentation"):
                if incidental_count >= 2:
                    continue
                incidental_count += 1

            prev_lines = seen_lines_by_file.get(file_path, [])
            if any(abs(line_no - prev) <= 2 for prev in prev_lines):
                continue
            seen_lines_by_file.setdefault(file_path, []).append(line_no)

            snippet = list(match.get("snippet", []))
            line_start = int(snippet[0]["line_number"]) if snippet else line_no
            line_end = int(snippet[-1]["line_number"]) if snippet else line_no
            reason = cand_lookup[file_path].selection_reason if file_path in cand_lookup else ""

            records.append(
                self.add_record(
                    epistemic_category="observed_evidence",
                    source_tool=tool_name,
                    title=f"Match '{query}' in {file_path}:{line_no}",
                    summary=(
                        f"Matched `{match.get('line_text', '')}` for '{query}'."
                        + (f" ({reason})" if reason else "")
                    ),
                    file_path=file_path,
                    line_start=line_start,
                    line_end=line_end,
                    snippet=snippet,
                    relevance_score=score,
                )
            )
            if len(records) >= 12:
                break
        return records

    def collect_inspection_observations(self, inspections: list[ToolResult]) -> list[EvidenceRecord]:
        """Record deduplicated AST function structure and verified static defect patterns."""
        records: list[EvidenceRecord] = []
        seen_files: set[str] = set()

        for inspection in inspections:
            if not inspection.success or not inspection.file_path:
                continue
            if inspection.file_path in seen_files:
                continue
            seen_files.add(inspection.file_path)

            ast_data = inspection.data.get("ast", {})
            frontend_sig = inspection.data.get("frontend_signals", {})
            if isinstance(frontend_sig, dict) and frontend_sig.get("parsed"):
                forms = frontend_sig.get("forms", [])
                requests = frontend_sig.get("requests", [])
                buttons = frontend_sig.get("buttons", [])
                if forms or requests:
                    parts: list[str] = []
                    if forms:
                        parts.append(
                            "Forms: "
                            + ", ".join(
                                f"action={f.get('action') or 'none'} id={f.get('id') or 'none'} (L{f.get('line')})"
                                for f in forms[:4]
                            )
                        )
                    if buttons:
                        parts.append(
                            "Buttons: "
                            + ", ".join(
                                f"id={b.get('id') or 'none'} label='{b.get('label', '')}' (L{b.get('line')})"
                                for b in buttons[:4]
                            )
                        )
                    if requests:
                        parts.append(
                            "JS requests: "
                            + ", ".join(
                                f"{r.get('method')} {r.get('url')} via {r.get('client')} (L{r.get('line')})"
                                for r in requests[:4]
                            )
                        )
                    records.append(
                        self.add_record(
                            epistemic_category="observed_evidence",
                            source_tool=inspection.tool_name,
                            title=f"Frontend submission elements inspected in {inspection.file_path}",
                            summary=" | ".join(parts),
                            file_path=inspection.file_path,
                            line_start=int(
                                (requests[0].get("line") if requests else forms[0].get("line")) or 1
                            ),
                            line_end=int(
                                (requests[-1].get("line") if requests else forms[-1].get("line")) or 1
                            ),
                            snippet=list(inspection.data.get("lines", []))[:20],
                            relevance_score=4.0,
                        )
                    )

            if not isinstance(ast_data, dict):
                continue

            functions = ast_data.get("functions", [])
            if functions:
                fn_descriptions = [
                    f"{fn.get('name')} [{fn.get('workflow_role', 'helper')}] "
                    f"(L{fn.get('start_line')}-L{fn.get('end_line')}) -> calls {fn.get('calls', [])}"
                    for fn in functions[:8]
                    if isinstance(fn, dict)
                ]
                records.append(
                    self.add_record(
                        epistemic_category="observed_evidence",
                        source_tool=inspection.tool_name,
                        title=f"AST structure inspected in {inspection.file_path}",
                        summary="Observed function roles and static calls: " + "; ".join(fn_descriptions),
                        file_path=inspection.file_path,
                        line_start=int(inspection.data.get("start_line", 1)),
                        line_end=int(inspection.data.get("end_line", 1)),
                        snippet=list(inspection.data.get("lines", []))[:25],
                        relevance_score=5.0,
                    )
                )

            for rep in ast_data.get("repeated_calls", []):
                if not isinstance(rep, dict):
                    continue
                if rep.get("pattern") != "sequential_chained_duplicate":
                    continue
                lines = [int(ln) for ln in rep.get("lines", [])]
                records.append(
                    self.add_record(
                        epistemic_category="observed_evidence",
                        source_tool=inspection.tool_name,
                        title=f"Chained duplicate call to `{rep.get('callee')}` in `{rep.get('caller')}`",
                        summary=(
                            f"Static AST inspection observed `{rep.get('callee')}` called sequentially "
                            f"and chained through `{rep.get('chained_var')}` inside `{rep.get('caller')}` at lines {lines}."
                        ),
                        file_path=inspection.file_path,
                        line_start=min(lines) if lines else None,
                        line_end=max(lines) if lines else None,
                        snippet=[
                            line
                            for line in inspection.data.get("lines", [])
                            if int(line.get("line_number", 0)) in set(lines)
                        ],
                        relevance_score=8.5,
                    )
                )
        return records

    def collect_workflow_trace_evidence(self, trace: WorkflowTrace) -> list[EvidenceRecord]:
        """Record cross-file workflow map, direct/inferred/unused links, and static-inspection limits."""
        has_map_content = any(
            bool(v)
            for k, v in trace.workflow_map.items()
            if k != "feedback_to_training_link"
        )
        if not trace.direct_calls and not trace.inferred_relationships and not trace.unused_imports and not has_map_content:
            return []
        summary_parts: list[str] = []
        if trace.imports:
            summary_parts.append(f"Imports ({len(trace.imports)}): " + "; ".join(trace.imports[:4]))
        if trace.unused_imports:
            summary_parts.append("Unused imports: " + "; ".join(trace.unused_imports[:3]))
        if trace.class_inheritance:
            summary_parts.append("Inheritance: " + "; ".join(trace.class_inheritance[:3]))
        if trace.direct_calls:
            summary_parts.append("Direct calls: " + "; ".join(trace.direct_calls[:6]))
        if trace.inferred_relationships:
            summary_parts.append("Inferred relationships: " + "; ".join(trace.inferred_relationships[:5]))
        fb_link = trace.workflow_map.get("feedback_to_training_link", {})
        if isinstance(fb_link, dict) and fb_link.get("explanation"):
            summary_parts.append(f"Feedback-to-training check: {fb_link['explanation']}")
        if trace.unverified_assumptions:
            summary_parts.append("Unverified assumptions: " + trace.unverified_assumptions[0])

        record = self.add_record(
            epistemic_category="observed_evidence",
            source_tool="inspect_code",
            title="Cross-file workflow map and call relationships traced",
            summary=" | ".join(summary_parts),
            relevance_score=6.0,
        )
        return [record]
