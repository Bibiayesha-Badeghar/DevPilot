"""Verification reporter compiling and persisting structured investigation reports."""

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.investigation import EvidenceRecord, Investigation
from app.models.patch import ProposedPatch
from app.models.verification import InvestigationReport, TestExecution
from app.schemas.verification import InvestigationReportResponse
from app.services.test_runner import to_test_execution_response


class VerificationReporter:
    """Compiles final investigation reports from persisted facts, patches, and test runs."""

    @staticmethod
    def build_and_persist(db: Session, investigation_id: str) -> InvestigationReportResponse:
        inv = db.get(Investigation, investigation_id)
        if inv is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Investigation '{investigation_id}' was not found.",
            )

        evidence_rows = list(
            db.scalars(
                select(EvidenceRecord)
                .where(EvidenceRecord.investigation_id == investigation_id)
                .order_by(EvidenceRecord.relevance_score.desc())
            ).all()
        )
        latest_patch = db.scalar(
            select(ProposedPatch)
            .where(ProposedPatch.investigation_id == investigation_id)
            .order_by(ProposedPatch.created_at.desc())
        )
        test_rows = list(
            db.scalars(
                select(TestExecution)
                .where(TestExecution.investigation_id == investigation_id)
                .order_by(TestExecution.created_at.desc())
            ).all()
        )

        test_responses = [to_test_execution_response(row) for row in test_rows]
        latest_test = test_responses[0] if test_responses else None

        patch_applied = latest_patch is not None and latest_patch.status == "approved_applied"
        post_patch_verified = any(
            t.patch_applied_at_run and t.verification_status == "verified_fixed"
            for t in test_responses
        )

        if patch_applied and post_patch_verified:
            verification_status = "verified_fixed"
            verification_summary = (
                "Approved patch was applied and subsequent pytest execution passed all collected tests."
            )
            hypothesis_verified = True
        elif patch_applied and latest_test and latest_test.patch_applied_at_run:
            verification_status = "fix_failed"
            verification_summary = (
                f"Approved patch was applied, but post-patch pytest run ended with status '{latest_test.status}' "
                f"({latest_test.failed_count} failed, {latest_test.error_count} errors)."
            )
            hypothesis_verified = False
        elif latest_test and latest_test.verification_status == "failure_reproduced":
            verification_status = "failure_reproduced"
            verification_summary = (
                f"Tests executed prior to patch approval reproduced {latest_test.failed_count} failure(s); "
                "fix has not yet been applied and verified."
            )
            hypothesis_verified = False
        else:
            verification_status = "unverified"
            verification_summary = (
                "No passing post-patch test execution has verified the hypothesis or fix yet."
            )
            hypothesis_verified = False

        observed_items = [
            {
                "title": ev.title,
                "source_tool": ev.source_tool,
                "file_path": ev.file_path,
                "line_start": ev.line_start,
                "line_end": ev.line_end,
                "summary": ev.summary,
            }
            for ev in evidence_rows
            if ev.epistemic_category == "observed_evidence"
        ]

        proposed_changes = (
            {
                "patch_id": latest_patch.id,
                "status": latest_patch.status,
                "file_path": latest_patch.file_path,
                "generation_mode": latest_patch.generation_mode,
                "explanation": latest_patch.explanation,
                "unified_diff": latest_patch.unified_diff,
            }
            if latest_patch is not None
            else {
                "status": "not_generated",
                "explanation": "No patch has been generated for this investigation.",
            }
        )

        remaining_risks: list[str] = []
        if latest_patch is not None:
            remaining_risks.extend(list(latest_patch.potential_risks or []))
        if not hypothesis_verified:
            remaining_risks.append(
                "Root-cause hypothesis and fix remain unverified by passing post-patch tests."
            )
        if inv.analysis_mode == "deterministic_limited":
            remaining_risks.append(
                "Investigation ran in Deterministic Limited Mode without LLM semantic review."
            )
        # Deduplicate preserving order
        remaining_risks = list(dict.fromkeys(remaining_risks))

        next_steps: list[str] = []
        if latest_patch is None or latest_patch.status == "not_available":
            next_steps.append("Inspect relevant files manually or enable an LLM provider to synthesize a patch.")
        elif latest_patch.status == "pending_approval":
            next_steps.append("Review the unified diff and explicitly approve or reject the proposed patch.")
        elif latest_patch.status == "approved_applied" and not post_patch_verified:
            next_steps.append("Run pytest via the Test Runner to verify whether the applied patch resolves the bug.")
        elif latest_patch.status == "approved_applied" and post_patch_verified:
            next_steps.append("Review git diff / modified files and commit or add regression tests if needed.")
        elif latest_patch.status in ("rejected", "rolled_back"):
            next_steps.append("Regenerate a patch or apply a manual fix and re-run pytest.")

        if not test_responses:
            next_steps.append("Execute pytest against the repository test suite to establish a baseline.")

        generated_at = datetime.now(timezone.utc)
        report = InvestigationReportResponse(
            investigation_id=inv.id,
            project_id=inv.project_id,
            title=inv.title,
            original_bug_report=inv.bug_report,
            expected_behavior=inv.expected_behavior,
            observed_evidence={
                "confirmed_facts": list(inv.confirmed_facts or []),
                "observations": observed_items,
            },
            root_cause_hypothesis=inv.hypothesis,
            confidence_and_limitations={
                "confidence_level": inv.confidence_level,
                "confidence_explanation": inv.confidence_explanation,
                "analysis_mode": inv.analysis_mode,
                "llm_provider": inv.llm_provider,
                "llm_model": inv.llm_model,
                "missing_information": list(inv.missing_information or []),
            },
            files_inspected=list(inv.relevant_files or []),
            proposed_changes=proposed_changes,
            tests_executed=test_responses,
            verification_results={
                "verification_status": verification_status,
                "hypothesis_verified": hypothesis_verified,
                "summary": verification_summary,
                "total_test_runs": len(test_responses),
            },
            remaining_risks=remaining_risks,
            recommended_next_steps=next_steps,
            generated_at=generated_at,
        )

        existing = db.scalar(
            select(InvestigationReport).where(
                InvestigationReport.investigation_id == investigation_id
            )
        )
        serialized = report.model_dump(mode="json")
        if existing is None:
            db.add(
                InvestigationReport(
                    investigation_id=investigation_id,
                    verification_status=verification_status,
                    report_payload=serialized,
                    generated_at=generated_at,
                )
            )
        else:
            existing.verification_status = verification_status
            existing.report_payload = serialized
            existing.generated_at = generated_at
        db.commit()

        return report
