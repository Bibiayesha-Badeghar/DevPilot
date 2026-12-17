"""Orchestrator executing real investigation steps with optional LLM tool selection."""

import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.bug_investigator import (
    ParsedBugReport,
    build_workflow_trace,
    evaluate_investigation_coverage,
    find_connected_files,
    parse_bug_report,
    rank_candidate_files,
    synthesize_deterministic_hypothesis,
)
from app.agents.evidence_collector import EvidenceCollector
from app.core.config import Settings
from app.models.investigation import Investigation, TimelineEvent
from app.security.path_guard import RepositoryPathError, validate_repo_root
from app.services.llm.base import BaseLLMProvider, LLMProviderError
from app.services.llm.factory import create_llm_provider
from app.services.patch_service import generate_and_persist_patch
from app.tools.base import ToolExecutionContext, ToolRegistry, ToolResult, UnregisteredToolError

logger = logging.getLogger(__name__)


class InvestigationOrchestrator:
    """Runs an evidence-driven bug investigation using only registered tools."""

    def __init__(
        self,
        db: Session,
        registry: ToolRegistry,
        settings: Settings,
        llm_provider: BaseLLMProvider | None = None,
    ) -> None:
        self._db = db
        self._registry = registry
        self._settings = settings
        self._llm_provider = llm_provider or create_llm_provider(settings)

    def _next_sequence(self, investigation_id: str) -> int:
        current_max = self._db.scalar(
            select(func.max(TimelineEvent.sequence_number)).where(
                TimelineEvent.investigation_id == investigation_id
            )
        )
        return int(current_max or 0) + 1

    def record_event(
        self,
        investigation_id: str,
        *,
        event_type: str,
        status: str,
        description: str,
        file_path: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> TimelineEvent:
        """Persist a real chronological timeline event in SQLite."""
        event = TimelineEvent(
            investigation_id=investigation_id,
            sequence_number=self._next_sequence(investigation_id),
            event_type=event_type,
            status=status,
            description=description,
            file_path=file_path,
            details=details or {},
        )
        self._db.add(event)
        self._db.commit()
        self._db.refresh(event)
        return event

    def _update_progress(
        self,
        investigation: Investigation,
        *,
        status: str | None = None,
        current_step: str | None = None,
        progress_percent: int | None = None,
    ) -> None:
        if status is not None:
            investigation.status = status
        if current_step is not None:
            investigation.current_step = current_step
        if progress_percent is not None:
            investigation.progress_percent = progress_percent
        self._db.commit()
        self._db.refresh(investigation)

    def _invoke_tool_with_timeline(
        self,
        investigation_id: str,
        context: ToolExecutionContext,
        tool_name: str,
        description: str,
        timeline_file_path: str | None = None,
        **kwargs: Any,
    ) -> ToolResult:
        """Invoke a registered tool while recording start and completion/failure events."""
        running_event = self.record_event(
            investigation_id,
            event_type="tool_call",
            status="running",
            description=description,
            file_path=timeline_file_path,
            details={"tool": tool_name, "arguments": kwargs},
        )
        try:
            result = self._registry.invoke(tool_name, context, **kwargs)
        except UnregisteredToolError as exc:
            running_event.status = "failed"
            running_event.details = {"tool": tool_name, "error": str(exc)}
            self._db.commit()
            raise

        running_event.status = "completed" if result.success else "failed"
        running_event.file_path = result.file_path or timeline_file_path
        running_event.details = {
            "tool": tool_name,
            "arguments": kwargs,
            "summary": result.summary,
            "success": result.success,
        }
        self._db.commit()
        return result

    def _sanitize_tool_args(self, tool_name: str, raw_args: dict[str, Any]) -> dict[str, Any]:
        """Extract only permitted typed arguments for each registered tool."""
        try:
            if tool_name == "search_code":
                query = str(raw_args.get("query", "")).strip()[:200]
                limit = int(raw_args.get("limit", 20))
                return {"query": query, "limit": max(1, min(limit, 50))}
            if tool_name == "inspect_code":
                file_path = str(raw_args.get("file_path", "")).strip()[:512]
                start_line = max(1, int(raw_args.get("start_line", 1)))
                end_line = max(start_line, min(int(raw_args.get("end_line", start_line + 199)), start_line + 249))
                return {"file_path": file_path, "start_line": start_line, "end_line": end_line}
        except (TypeError, ValueError) as exc:
            raise LLMProviderError(f"Model provided invalid tool argument types for '{tool_name}': {exc}") from exc
        return {}

    def _run_deterministic_flow(
        self,
        investigation: Investigation,
        context: ToolExecutionContext,
        collector: EvidenceCollector,
        parsed: ParsedBugReport,
        repo_result: ToolResult,
        fallback_note: str | None = None,
    ) -> Investigation:
        """Execute multi-stage search, ranking, AST inspection, relationship tracing, and coverage review."""
        flow_start = time.monotonic()
        max_candidates = max(4, self._settings.max_candidate_files)
        max_inspected = max(3, self._settings.max_inspected_files)
        max_depth = max(1, self._settings.max_relationship_depth)
        max_duration = max(5.0, self._settings.max_investigation_duration_seconds)
        skipped_items: list[str] = []

        self._update_progress(
            investigation,
            current_step="Stage B: Searching source code for relevant symbols",
            progress_percent=45,
        )
        search_queries = parsed.keywords[:6]
        search_results: list[ToolResult] = []
        searched_queries: list[str] = []
        for query in search_queries:
            if (time.monotonic() - flow_start) >= max_duration:
                skipped_items.append(f"search('{query}') skipped: duration limit reached")
                break
            search_res = self._invoke_tool_with_timeline(
                investigation.id,
                context,
                "search_code",
                f"Searching repository for '{query}'",
                query=query,
                limit=20,
            )
            search_results.append(search_res)
            searched_queries.append(query)

        source_files = list(repo_result.data.get("source_files", []))
        test_files = list(repo_result.data.get("test_files", []))
        all_repo_files = source_files + test_files
        ranked = rank_candidate_files(
            search_results,
            source_files,
            parsed.identifiers,
            parsed=parsed,
            test_files=test_files,
        )
        relevant_files = [cand.file_path for cand in ranked[:max_candidates]]
        investigation.relevant_files = relevant_files
        self._db.commit()

        self._update_progress(
            investigation,
            current_step="Stage C: Ranking candidate files by role and multi-signal evidence",
            progress_percent=58,
        )
        search_evidence = collector.collect_search_observations(search_results, ranked)
        self.record_event(
            investigation.id,
            event_type="relevant_files_identified",
            status="completed",
            description=(
                f"Ranked {len(ranked)} candidate file(s); selected top {len(relevant_files)} "
                f"with {len(search_evidence)} deduplicated search observation(s)."
            ),
            file_path=relevant_files[0] if relevant_files else None,
            details={
                "ranked_candidates": [
                    {
                        "file_path": cand.file_path,
                        "score": cand.score,
                        "file_role": cand.file_role,
                        "architectural_role": cand.architectural_role,
                        "selection_reason": cand.selection_reason,
                        "matched_keywords": cand.matched_keywords,
                        "matched_lines": cand.matched_lines[:10],
                        "signals": cand.signals,
                    }
                    for cand in ranked[:max_candidates]
                ]
            },
        )

        self._update_progress(
            investigation,
            current_step="Stage D–F: Inspecting candidates and tracing cross-file relationships",
            progress_percent=72,
        )
        code_candidates = [c for c in ranked if c.file_role in ("implementation", "test")]
        initial_targets = code_candidates[:3] if code_candidates else ranked[:2]
        if "frontend_ui" in parsed.architectural_layers:
            ui_cand = next(
                (c for c in ranked if c.architectural_role in ("ui_component", "template", "api_client") and c not in initial_targets),
                None,
            )
            if ui_cand is not None:
                initial_targets = list(initial_targets) + [ui_cand]

        inspections: list[ToolResult] = []
        inspected_paths: set[str] = set()

        def _inspect_candidate(path: str, reason_desc: str, matched_lines: list[int] | None = None) -> None:
            if path in inspected_paths or len(inspected_paths) >= max_inspected:
                if path not in inspected_paths:
                    skipped_items.append(f"inspect('{path}') skipped: max_inspected_files ({max_inspected}) reached")
                return
            if (time.monotonic() - flow_start) >= max_duration:
                skipped_items.append(f"inspect('{path}') skipped: duration limit ({max_duration}s) reached")
                return
            start_ln = 1
            if matched_lines and max(matched_lines) > 250 and min(matched_lines) > 180:
                start_ln = max(1, min(matched_lines) - 25)
            insp = self._invoke_tool_with_timeline(
                investigation.id,
                context,
                "inspect_code",
                reason_desc,
                timeline_file_path=path,
                file_path=path,
                start_line=start_ln,
                end_line=start_ln + 249,
            )
            inspections.append(insp)
            if insp.success and insp.file_path:
                inspected_paths.add(insp.file_path)
                if path not in relevant_files:
                    relevant_files.append(path)

        for candidate in initial_targets:
            _inspect_candidate(
                candidate.file_path,
                f"Inspecting code and AST structure of {candidate.file_path}",
                candidate.matched_lines,
            )

        # Iterative relationship traversal (Stage E & F) up to max_relationship_depth
        for _depth in range(max_depth):
            remaining_budget = max(0, max_inspected - len(inspected_paths))
            if remaining_budget == 0 or (time.monotonic() - flow_start) >= max_duration:
                break
            connected_targets = find_connected_files(
                inspections=inspections,
                all_repo_files=all_repo_files,
                already_inspected=inspected_paths,
                max_additional=min(6, remaining_budget),
            )
            if not connected_targets:
                break
            for conn_path, conn_reason in connected_targets:
                _inspect_candidate(
                    conn_path,
                    f"Following workflow relationship into {conn_path} ({conn_reason})",
                )

        # Stage I: Coverage review and bounded recovery pass if gaps remain
        workflow_trace = build_workflow_trace(inspections)
        coverage_audit = evaluate_investigation_coverage(
            parsed=parsed,
            ranked_candidates=ranked,
            inspections=inspections,
            workflow_trace=workflow_trace,
            all_repo_files=all_repo_files,
            searched_queries=searched_queries,
            max_inspected_files=max_inspected,
            max_candidate_files=max_candidates,
            elapsed_seconds=time.monotonic() - flow_start,
            max_duration_seconds=max_duration,
            skipped_items=skipped_items,
        )
        if coverage_audit.needs_recovery and len(inspected_paths) < max_inspected:
            recovered_files: list[str] = []
            # Search unsearched domain/concept terms if initial code hits were sparse
            if len(code_candidates) < 2 and coverage_audit.unsearched_terms:
                for extra_q in coverage_audit.unsearched_terms[:2]:
                    if (time.monotonic() - flow_start) >= max_duration:
                        break
                    extra_res = self._invoke_tool_with_timeline(
                        investigation.id,
                        context,
                        "search_code",
                        f"Coverage recovery search for '{extra_q}'",
                        query=extra_q,
                        limit=20,
                    )
                    search_results.append(extra_res)
                    searched_queries.append(extra_q)
                ranked = rank_candidate_files(
                    search_results,
                    source_files,
                    parsed.identifiers,
                    parsed=parsed,
                    test_files=test_files,
                )
                search_evidence.extend(collector.collect_search_observations([extra_res] if search_results else [], ranked))
                for cand in ranked[:max_candidates]:
                    if cand.file_path not in relevant_files:
                        relevant_files.append(cand.file_path)

            cand_lookup = {c.file_path: c for c in ranked}
            recovery_pool = [
                cand.file_path
                for cand in ranked
                if cand.file_role in ("implementation", "test") and cand.file_path not in inspected_paths
            ][:3]
            if not recovery_pool:
                recovery_pool = [
                    fp
                    for fp, _ in find_connected_files(
                        inspections=inspections,
                        all_repo_files=all_repo_files,
                        already_inspected=inspected_paths,
                        max_additional=min(3, max_inspected - len(inspected_paths)),
                    )
                ]
            for rec_fp in recovery_pool:
                before_cnt = len(inspected_paths)
                matched = cand_lookup[rec_fp].matched_lines if rec_fp in cand_lookup else None
                _inspect_candidate(
                    rec_fp,
                    f"Coverage recovery inspection of {rec_fp}",
                    matched,
                )
                if len(inspected_paths) > before_cnt:
                    recovered_files.append(rec_fp)

            if recovered_files or len(searched_queries) > len(search_queries):
                self.record_event(
                    investigation.id,
                    event_type="coverage_recovery_executed",
                    status="completed",
                    description=(
                        f"Executed bounded coverage recovery pass: inspected {len(recovered_files)} additional file(s)."
                    ),
                    file_path=recovered_files[0] if recovered_files else None,
                    details={
                        "recovered_files": recovered_files,
                        "total_searched_queries": searched_queries,
                    },
                )
                workflow_trace = build_workflow_trace(inspections)

        investigation.relevant_files = relevant_files[:max_candidates]
        self._db.commit()

        inspection_evidence = collector.collect_inspection_observations(inspections)
        trace_evidence = collector.collect_workflow_trace_evidence(workflow_trace)

        final_audit = evaluate_investigation_coverage(
            parsed=parsed,
            ranked_candidates=ranked,
            inspections=inspections,
            workflow_trace=workflow_trace,
            all_repo_files=all_repo_files,
            searched_queries=searched_queries,
            max_inspected_files=max_inspected,
            max_candidate_files=max_candidates,
            elapsed_seconds=time.monotonic() - flow_start,
            max_duration_seconds=max_duration,
            skipped_items=skipped_items,
        )

        ast_summaries = [
            {
                "file_path": insp.file_path,
                "classes": insp.data.get("ast", {}).get("classes", []),
                "functions": insp.data.get("ast", {}).get("functions", []),
                "unused_imports": insp.data.get("ast", {}).get("unused_imports", []),
                "repeated_calls": insp.data.get("ast", {}).get("repeated_calls", []),
                "benign_repeated_calls": insp.data.get("ast", {}).get("benign_repeated_calls", []),
            }
            for insp in inspections
            if insp.success and insp.data.get("ast", {}).get("parsed")
        ]
        if ast_summaries or workflow_trace.workflow_map.get("frontend_submission"):
            self.record_event(
                investigation.id,
                event_type="execution_path_traced",
                status="completed",
                description=(
                    f"Mapped workflow across {len(inspected_paths)} file(s): "
                    f"{len(workflow_trace.imports)} import(s) ({len(workflow_trace.unused_imports)} unused), "
                    f"{len(workflow_trace.direct_calls)} direct call(s), "
                    f"{len(workflow_trace.inferred_relationships)} inferred relationship(s)."
                ),
                file_path=ast_summaries[0]["file_path"] if ast_summaries else None,
                details={
                    "ast_summaries": ast_summaries,
                    "imports": workflow_trace.imports,
                    "unused_imports": workflow_trace.unused_imports,
                    "direct_calls": workflow_trace.direct_calls,
                    "method_calls": workflow_trace.method_calls,
                    "class_inheritance": workflow_trace.class_inheritance,
                    "inferred_relationships": workflow_trace.inferred_relationships,
                    "structured_relationships": workflow_trace.structured_relationships,
                    "workflow_roles": workflow_trace.workflow_roles,
                    "workflow_map": workflow_trace.workflow_map,
                    "unverified_assumptions": workflow_trace.unverified_assumptions,
                    "inspected_files": sorted(inspected_paths),
                },
            )

        self.record_event(
            investigation.id,
            event_type="coverage_reviewed",
            status="completed",
            description=(
                f"Coverage review: inspected {len(inspected_paths)}/{len(ranked)} ranked file(s); "
                f"{len(final_audit.uninspected_candidates)} uninspected candidate(s), "
                f"{len(final_audit.missing_layers)} missing layer(s)."
            ),
            details={
                "inspected_files": sorted(inspected_paths),
                "uninspected_candidates": final_audit.uninspected_candidates,
                "unsearched_terms": final_audit.unsearched_terms,
                "missing_layers": final_audit.missing_layers,
                "unresolved_relationships": final_audit.unresolved_relationships,
                "parsing_failures": final_audit.parsing_failures,
                "skipped_items": final_audit.skipped_items,
                "limits_reached": final_audit.limits_reached,
            },
        )

        self._update_progress(
            investigation,
            current_step="Stage G–H: Synthesizing hypothesis and epistemic assessment",
            progress_percent=90,
        )
        synthesis = synthesize_deterministic_hypothesis(
            parsed=parsed,
            repo_summary=repo_result.data,
            ranked_candidates=ranked,
            inspections=inspections,
            workflow_trace=workflow_trace,
            coverage_audit=final_audit,
        )

        missing_info = list(synthesis.missing_information)
        if fallback_note:
            missing_info.insert(0, fallback_note)

        investigation.confirmed_facts = synthesis.confirmed_facts
        investigation.hypothesis = synthesis.hypothesis
        investigation.confidence_level = synthesis.confidence_level
        investigation.confidence_explanation = synthesis.confidence_explanation
        investigation.missing_information = missing_info
        investigation.analysis_mode = "deterministic_limited"
        investigation.llm_provider = "deterministic"
        investigation.llm_model = "rule-based-ast-v1"
        self._db.commit()

        self.record_event(
            investigation.id,
            event_type=(
                "hypothesis_generated"
                if synthesis.hypothesis is not None
                else "insufficient_evidence_recorded"
            ),
            status="completed",
            description=(
                f"Outcome '{synthesis.outcome_status}' (confidence '{synthesis.confidence_level}'). "
                + (
                    "Unverified deterministic hypothesis recorded."
                    if synthesis.hypothesis is not None
                    else "Evidence insufficient to form a root-cause hypothesis."
                )
            ),
            file_path=relevant_files[0] if relevant_files else None,
            details={
                "outcome_status": synthesis.outcome_status,
                "confidence_level": synthesis.confidence_level,
                "confidence_explanation": synthesis.confidence_explanation,
                "supporting_evidence": synthesis.supporting_evidence,
                "contradicting_evidence": synthesis.contradicting_evidence,
                "missing_information": missing_info,
                "suggested_next_step": synthesis.suggested_next_step,
                "evidence_count": len(search_evidence) + len(inspection_evidence) + len(trace_evidence),
            },
        )

        investigation.status = "completed"
        investigation.current_step = "Investigation complete (deterministic limited mode)"
        investigation.progress_percent = 100
        investigation.completed_at = datetime.now(timezone.utc)
        self._db.commit()
        self._db.refresh(investigation)

        generate_and_persist_patch(
            db=self._db,
            investigation=investigation,
            repo_root=context.repo_root,
            settings=self._settings,
            llm_provider=self._llm_provider,
        )

        self.record_event(
            investigation.id,
            event_type="investigation_completed",
            status="completed",
            description=(
                f"Investigation finished in deterministic limited mode with confidence '{investigation.confidence_level}'."
            ),
            details={"progress_percent": 100, "analysis_mode": "deterministic_limited"},
        )
        return investigation

    def _run_llm_assisted_flow(
        self,
        investigation: Investigation,
        context: ToolExecutionContext,
        collector: EvidenceCollector,
        parsed: ParsedBugReport,
        repo_result: ToolResult,
    ) -> Investigation:
        """Execute LLM-guided tool selection and structured reasoning with strict tool allowlist."""
        known_files = set(repo_result.data.get("source_files", [])) | set(
            repo_result.data.get("test_files", [])
        )
        observations: list[dict[str, Any]] = []
        observed_files: list[str] = []
        max_steps = max(1, self._settings.llm_max_tool_steps)
        concluded_output = None

        for step_idx in range(max_steps + 1):
            remaining_tools = max(0, max_steps - step_idx)
            progress = min(85, 40 + int((step_idx / (max_steps + 1)) * 45))
            self._update_progress(
                investigation,
                current_step=f"LLM reasoning step {step_idx + 1} ({self._llm_provider.model_name})",
                progress_percent=progress,
            )

            prompt_context = {
                "bug_report": investigation.bug_report,
                "expected_behavior": investigation.expected_behavior,
                "extracted_keywords": parsed.keywords,
                "allowed_tools": [
                    {"name": "analyze_repository", "arguments": {}},
                    {"name": "search_code", "arguments": {"query": "string", "limit": "int (1-50)"}},
                    {"name": "inspect_code", "arguments": {"file_path": "relative path", "start_line": "int", "end_line": "int"}},
                ],
                "repository_overview": {
                    "file_count": repo_result.data.get("file_count", 0),
                    "detected_languages": repo_result.data.get("detected_languages", []),
                    "important_files": repo_result.data.get("important_files", []),
                    "source_files": list(repo_result.data.get("source_files", []))[:40],
                    "test_files": list(repo_result.data.get("test_files", []))[:20],
                },
                "observations": observations[-6:],
                "remaining_tool_steps": remaining_tools,
                "instruction": (
                    "You must conclude now (action='conclude')."
                    if remaining_tools == 0
                    else "Choose 'call_tool' to gather evidence or 'conclude' once evidence is sufficient."
                ),
            }

            decision = self._llm_provider.step(prompt_context)

            if decision.action == "conclude" or remaining_tools == 0:
                if decision.action == "call_tool" and remaining_tools == 0:
                    # Force conclusion via deterministic synthesis if model tried to exceed tool budget
                    return self._run_deterministic_flow(
                        investigation=investigation,
                        context=context,
                        collector=collector,
                        parsed=parsed,
                        repo_result=repo_result,
                        fallback_note="LLM reached maximum tool-call budget without concluding; completed with deterministic synthesis.",
                    )
                concluded_output = decision
                break

            req = decision.tool_request
            if req is None:
                raise LLMProviderError("Model chose action='call_tool' without providing tool_request.")

            self.record_event(
                investigation.id,
                event_type="llm_tool_selected",
                status="completed",
                description=f"LLM requested tool '{req.tool_name}': {req.reason or 'gather evidence'}",
                details={
                    "provider": self._llm_provider.provider_name,
                    "model": self._llm_provider.model_name,
                    "tool_name": req.tool_name,
                    "arguments": req.arguments,
                    "reason": req.reason,
                },
            )

            if req.tool_name not in self._registry.list_tools():
                self.record_event(
                    investigation.id,
                    event_type="tool_call_rejected",
                    status="failed",
                    description=f"Blocked unregistered tool request '{req.tool_name}' from LLM.",
                    details={"requested_tool": req.tool_name, "allowed_tools": self._registry.list_tools()},
                )
                observations.append(
                    {
                        "tool": req.tool_name,
                        "success": False,
                        "error": f"Tool '{req.tool_name}' is not permitted. Choose only from {self._registry.list_tools()}.",
                    }
                )
                continue

            safe_args = self._sanitize_tool_args(req.tool_name, req.arguments)
            timeline_file = safe_args.get("file_path") if req.tool_name == "inspect_code" else None
            tool_res = self._invoke_tool_with_timeline(
                investigation.id,
                context,
                req.tool_name,
                f"Executing '{req.tool_name}' requested by LLM",
                timeline_file_path=timeline_file,
                **safe_args,
            )

            if req.tool_name == "search_code":
                matches = tool_res.data.get("matches", [])
                for match in matches:
                    fp = str(match.get("file_path", ""))
                    if fp and fp not in observed_files:
                        observed_files.append(fp)
                collector.collect_search_observations([tool_res], [])
                observations.append(
                    {
                        "tool": "search_code",
                        "query": safe_args.get("query"),
                        "success": tool_res.success,
                        "summary": tool_res.summary,
                        "matches": matches[:8],
                    }
                )
            elif req.tool_name == "inspect_code":
                if tool_res.success and tool_res.file_path and tool_res.file_path not in observed_files:
                    observed_files.append(tool_res.file_path)
                collector.collect_inspection_observations([tool_res])
                ast_info = tool_res.data.get("ast", {})
                if tool_res.success and ast_info.get("parsed"):
                    self.record_event(
                        investigation.id,
                        event_type="execution_path_traced",
                        status="completed",
                        description=f"Traced Python AST functions and calls in {tool_res.file_path}.",
                        file_path=tool_res.file_path,
                        details={"ast": ast_info},
                    )
                observations.append(
                    {
                        "tool": "inspect_code",
                        "file_path": tool_res.file_path,
                        "success": tool_res.success,
                        "summary": tool_res.summary,
                        "lines": tool_res.data.get("lines", [])[:60],
                        "ast": ast_info,
                    }
                )
            else:
                observations.append(
                    {
                        "tool": req.tool_name,
                        "success": tool_res.success,
                        "summary": tool_res.summary,
                    }
                )

        assert concluded_output is not None

        # Ground relevant_files strictly to real files existing in the repository
        grounded_files: list[str] = []
        for candidate_file in list(concluded_output.relevant_files) + observed_files:
            normalized = candidate_file.strip().replace("\\", "/")
            if normalized in known_files and normalized not in grounded_files:
                grounded_files.append(normalized)

        base_facts = [
            f"Repository contains {repo_result.data.get('file_count', 0)} inspectable files.",
            f"Investigation used registered tools via {self._llm_provider.provider_name} ({self._llm_provider.model_name}).",
        ]
        for fact in concluded_output.confirmed_facts:
            cleaned_fact = fact.strip()
            if cleaned_fact and cleaned_fact not in base_facts:
                base_facts.append(cleaned_fact)

        missing_info = [item.strip() for item in concluded_output.missing_information if item.strip()]
        verification_gap = "Tests have not been executed yet to verify the hypothesis or a proposed patch."
        if verification_gap not in missing_info:
            missing_info.append(verification_gap)

        investigation.relevant_files = grounded_files[:10]
        investigation.confirmed_facts = base_facts
        investigation.hypothesis = concluded_output.hypothesis
        investigation.confidence_level = concluded_output.confidence_level
        investigation.confidence_explanation = (
            concluded_output.confidence_explanation
            or "Structured assessment generated from observed tool outputs."
        )
        investigation.missing_information = missing_info
        investigation.analysis_mode = "llm_assisted"
        investigation.llm_provider = self._llm_provider.provider_name
        investigation.llm_model = self._llm_provider.model_name
        self._db.commit()

        self.record_event(
            investigation.id,
            event_type=(
                "hypothesis_generated"
                if investigation.hypothesis
                else "insufficient_evidence_recorded"
            ),
            status="completed",
            description=(
                f"LLM conclusion recorded with confidence '{investigation.confidence_level}' (unverified until tests run)."
            ),
            file_path=grounded_files[0] if grounded_files else None,
            details={
                "provider": self._llm_provider.provider_name,
                "model": self._llm_provider.model_name,
                "confidence_level": investigation.confidence_level,
                "relevant_files": investigation.relevant_files,
            },
        )

        investigation.status = "completed"
        investigation.current_step = f"Investigation complete ({self._llm_provider.provider_name})"
        investigation.progress_percent = 100
        investigation.completed_at = datetime.now(timezone.utc)
        self._db.commit()
        self._db.refresh(investigation)

        generate_and_persist_patch(
            db=self._db,
            investigation=investigation,
            repo_root=context.repo_root,
            settings=self._settings,
            llm_provider=self._llm_provider,
        )

        self.record_event(
            investigation.id,
            event_type="investigation_completed",
            status="completed",
            description=f"Investigation completed via {self._llm_provider.provider_name} ({self._llm_provider.model_name}).",
            details={"progress_percent": 100, "analysis_mode": "llm_assisted"},
        )
        return investigation

    def run(self, investigation_id: str, repo_path_raw: str) -> Investigation:
        """Execute the bug investigation workflow (LLM-assisted if configured, otherwise deterministic)."""
        investigation = self._db.get(Investigation, investigation_id)
        if investigation is None:
            raise ValueError(f"Investigation '{investigation_id}' not found.")

        try:
            self._update_progress(
                investigation,
                status="running",
                current_step="Validating repository boundary",
                progress_percent=10,
            )
            repo_root: Path = validate_repo_root(repo_path_raw)
            context = ToolExecutionContext(
                project_id=investigation.project_id,
                repo_root=repo_root,
                settings=self._settings,
            )
            collector = EvidenceCollector(self._db, investigation.id)

            # Step 1: Parse bug report
            self._update_progress(
                investigation,
                current_step="Parsing bug report and extracting keywords",
                progress_percent=20,
            )
            parsed = parse_bug_report(
                investigation.bug_report,
                title=investigation.title,
                expected_behavior=investigation.expected_behavior,
            )
            investigation.keywords = parsed.keywords
            if not investigation.expected_behavior and parsed.expected_behavior:
                investigation.expected_behavior = parsed.expected_behavior
            self._db.commit()

            self.record_event(
                investigation.id,
                event_type="bug_report_parsed",
                status="completed",
                description=(
                    f"Extracted {len(parsed.keywords)} technical search target(s) and "
                    f"{len(parsed.identifiers)} code identifier(s) from bug report."
                ),
                details={
                    "keywords": parsed.keywords,
                    "identifiers": parsed.identifiers,
                    "filenames": parsed.filenames,
                    "routes": parsed.routes,
                    "error_messages": parsed.error_messages,
                    "symptoms": parsed.symptoms,
                    "expected_behavior": investigation.expected_behavior,
                    "actual_behavior": parsed.actual_behavior,
                    "ui_elements": parsed.ui_elements,
                    "user_actions": parsed.user_actions,
                    "trigger_conditions": parsed.trigger_conditions,
                    "negative_constraints": parsed.negative_constraints,
                    "architectural_layers": parsed.architectural_layers,
                    "framework_terms": parsed.framework_terms,
                    "concept_synonyms": parsed.concept_synonyms,
                },
            )

            # Step 2: Analyze repository structure
            self._update_progress(
                investigation,
                current_step="Inspecting repository structure",
                progress_percent=35,
            )
            repo_result = self._invoke_tool_with_timeline(
                investigation.id,
                context,
                "analyze_repository",
                "Inspecting repository structure and language composition",
            )
            collector.collect_repository_facts(repo_result)

            # Step 3: Select LLM-assisted or explicit deterministic limited mode
            if not self._llm_provider.is_available():
                self.record_event(
                    investigation.id,
                    event_type="analysis_mode_selected",
                    status="completed",
                    description="No LLM API key configured; running in Deterministic Limited Analysis Mode.",
                    details={"analysis_mode": "deterministic_limited", "provider": "deterministic"},
                )
                return self._run_deterministic_flow(
                    investigation=investigation,
                    context=context,
                    collector=collector,
                    parsed=parsed,
                    repo_result=repo_result,
                )

            self.record_event(
                investigation.id,
                event_type="analysis_mode_selected",
                status="completed",
                description=(
                    f"LLM provider '{self._llm_provider.provider_name}' "
                    f"({self._llm_provider.model_name}) active for structured investigation."
                ),
                details={
                    "analysis_mode": "llm_assisted",
                    "provider": self._llm_provider.provider_name,
                    "model": self._llm_provider.model_name,
                },
            )

            try:
                return self._run_llm_assisted_flow(
                    investigation=investigation,
                    context=context,
                    collector=collector,
                    parsed=parsed,
                    repo_result=repo_result,
                )
            except LLMProviderError as exc:
                logger.warning(
                    "LLM provider failed for investigation '%s' (transient=%s): %s",
                    investigation.id,
                    exc.is_transient,
                    exc.message,
                )
                self.record_event(
                    investigation.id,
                    event_type="llm_call_failed",
                    status="failed",
                    description=(
                        f"LLM step failed ({'transient capacity error' if exc.is_transient else 'provider error'}): "
                        f"{exc.message}"
                    ),
                    details={
                        "provider": self._llm_provider.provider_name,
                        "model": self._llm_provider.model_name,
                        "is_transient": exc.is_transient,
                        "status_code": exc.status_code,
                        "error": exc.message,
                    },
                )
                self.record_event(
                    investigation.id,
                    event_type="llm_fallback_activated",
                    status="completed",
                    description="Switched to Deterministic Limited Analysis Mode after LLM failure.",
                    details={"fallback_mode": "deterministic_limited"},
                )
                fallback_note = (
                    f"LLM provider '{self._llm_provider.provider_name}' failed "
                    f"({exc.message}); investigation completed in deterministic limited mode."
                )
                return self._run_deterministic_flow(
                    investigation=investigation,
                    context=context,
                    collector=collector,
                    parsed=parsed,
                    repo_result=repo_result,
                    fallback_note=fallback_note,
                )

        except (RepositoryPathError, UnregisteredToolError, Exception) as exc:
            error_msg = exc.message if isinstance(exc, RepositoryPathError) else str(exc)
            logger.exception("Investigation '%s' failed: %s", investigation_id, error_msg)
            investigation.status = "failed"
            investigation.current_step = "Investigation failed"
            investigation.error_message = error_msg
            investigation.completed_at = datetime.now(timezone.utc)
            self._db.commit()
            self._db.refresh(investigation)

            self.record_event(
                investigation.id,
                event_type="investigation_failed",
                status="failed",
                description=f"Investigation failed: {error_msg}",
                details={"error": error_msg},
            )
            return investigation
