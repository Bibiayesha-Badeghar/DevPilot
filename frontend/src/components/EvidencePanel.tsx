import {
  AlertCircle,
  CheckCircle2,
  Eye,
  HelpCircle,
  Lightbulb,
} from "lucide-react";
import type {
  ConfidenceLevel,
  EvidenceRecord,
  Investigation,
} from "../types/investigation";
import { StatusBadge } from "./StatusBadge";

interface WorkflowTraceDetails {
  imports?: string[];
  unused_imports?: string[];
  direct_calls?: string[];
  method_calls?: string[];
  class_inheritance?: string[];
  inferred_relationships?: string[];
  unverified_assumptions?: string[];
  inspected_files?: string[];
  workflow_map?: {
    feedback_to_training_link?: {
      connected?: boolean | string;
      explanation?: string;
    };
  };
}

interface RankedCandidateInfo {
  file_path: string;
  score: number;
  file_role: string;
  architectural_role?: string;
  selection_reason: string;
}

interface CoverageAuditInfo {
  inspected_files?: string[];
  uninspected_candidates?: string[];
  unsearched_terms?: string[];
  missing_layers?: string[];
  unresolved_relationships?: string[];
  limits_reached?: string[];
}

interface HypothesisDetailsInfo {
  outcome_status?: string;
  supporting_evidence?: string[];
  contradicting_evidence?: string[];
  suggested_next_step?: string;
}

interface EvidencePanelProps {
  investigation: Investigation;
  evidence: EvidenceRecord[];
  workflowTrace?: WorkflowTraceDetails | null;
  rankedCandidates?: RankedCandidateInfo[];
  coverageAudit?: CoverageAuditInfo | null;
  hypothesisDetails?: HypothesisDetailsInfo | null;
}

function confidenceTone(
  level: ConfidenceLevel
): "success" | "warning" | "error" | "neutral" {
  switch (level) {
    case "high":
      return "success";
    case "medium":
      return "warning";
    case "low":
      return "neutral";
    default:
      return "error";
  }
}

export function EvidencePanel({
  investigation,
  evidence,
  workflowTrace,
  rankedCandidates = [],
  coverageAudit,
  hypothesisDetails,
}: EvidencePanelProps) {
  const confirmedFacts = investigation.confirmed_facts;
  const observedItems = evidence.filter(
    (item) => item.epistemic_category === "observed_evidence"
  );
  const directCalls = workflowTrace?.direct_calls ?? [];
  const inferredRels = workflowTrace?.inferred_relationships ?? [];
  const unusedImports = workflowTrace?.unused_imports ?? [];
  const classInheritance = workflowTrace?.class_inheritance ?? [];
  const traceImports = workflowTrace?.imports ?? [];
  const inspectedSet = new Set(
    coverageAudit?.inspected_files ?? workflowTrace?.inspected_files ?? []
  );
  const feedbackLink = workflowTrace?.workflow_map?.feedback_to_training_link;
  const hasTraceBreakdown =
    directCalls.length > 0 ||
    inferredRels.length > 0 ||
    unusedImports.length > 0 ||
    classInheritance.length > 0 ||
    traceImports.length > 0 ||
    Boolean(feedbackLink?.explanation);
  const contradicting = hypothesisDetails?.contradicting_evidence ?? [];
  const hasCoverageGaps = Boolean(
    coverageAudit &&
      ((coverageAudit.uninspected_candidates?.length ?? 0) > 0 ||
        (coverageAudit.missing_layers?.length ?? 0) > 0 ||
        (coverageAudit.unresolved_relationships?.length ?? 0) > 0 ||
        (coverageAudit.limits_reached?.length ?? 0) > 0)
  );

  return (
    <div className="space-y-3">
      <div className="rounded-lg border border-edge bg-surface-secondary p-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h4 className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-fg-secondary">
            <Lightbulb className="h-4 w-4 text-status-warning-fg" aria-hidden="true" />
            Root-Cause Hypothesis
          </h4>
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge tone={confidenceTone(investigation.confidence_level)}>
              Confidence: {investigation.confidence_level}
            </StatusBadge>
            <StatusBadge tone={investigation.hypothesis_verified ? "success" : "neutral"}>
              {investigation.hypothesis_verified ? "Verified" : "Unverified"}
            </StatusBadge>
          </div>
        </div>

        {investigation.hypothesis ? (
          <p className="mt-2.5 text-xs leading-5 text-fg">
            {investigation.hypothesis}
          </p>
        ) : (
          <p className="mt-2.5 text-xs text-fg-secondary">
            No root-cause hypothesis could be formed from the available evidence.
          </p>
        )}

        {investigation.confidence_explanation && (
          <p className="mt-2 text-xs text-fg-secondary">
            {investigation.confidence_explanation}
          </p>
        )}

        {contradicting.length > 0 && (
          <div className="mt-2.5 rounded-md border border-status-warning-edge bg-status-warning-bg p-2.5 text-xs text-status-warning-fg">
            <p className="font-semibold">Contradicting / Competing Evidence</p>
            <ul className="mt-1 space-y-1 text-[11px]">
              {contradicting.map((item, idx) => (
                <li key={idx}>• {item}</li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {rankedCandidates.length > 0 && (
        <div className="rounded-lg border border-edge bg-surface-secondary p-4 space-y-2.5">
          <h4 className="text-[11px] font-semibold uppercase tracking-wider text-fg-secondary">
            Candidate Selection &amp; Inspection Status ({rankedCandidates.length})
          </h4>
          <ul className="space-y-2 text-xs">
            {rankedCandidates.slice(0, 6).map((cand) => {
              const wasInspected = inspectedSet.has(cand.file_path);
              return (
                <li
                  key={cand.file_path}
                  className="rounded-md border border-edge bg-surface p-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="min-w-0 break-all font-mono font-medium text-fg">
                      {cand.file_path}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <StatusBadge tone="neutral">
                        {cand.architectural_role || cand.file_role}
                      </StatusBadge>
                      {inspectedSet.size > 0 && (
                        <StatusBadge tone={wasInspected ? "success" : "warning"}>
                          {wasInspected ? "Inspected" : "Not Inspected"}
                        </StatusBadge>
                      )}
                    </div>
                  </div>
                  <p className="mt-1 text-[11px] text-fg-secondary">
                    {cand.selection_reason}
                  </p>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <div className="rounded-lg border border-edge bg-surface-secondary p-3.5">
          <h4 className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-status-success-fg">
            <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
            Confirmed Facts ({confirmedFacts.length})
          </h4>
          {confirmedFacts.length === 0 ? (
            <p className="mt-2 text-xs text-fg-muted">No confirmed facts recorded yet.</p>
          ) : (
            <ul className="mt-2 space-y-1.5 text-xs text-fg-secondary">
              {confirmedFacts.map((fact, idx) => (
                <li key={idx} className="flex gap-2">
                  <span className="text-status-success-fg">•</span>
                  <span>{fact}</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-lg border border-edge bg-surface-secondary p-3.5">
          <h4 className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-status-warning-fg">
            <HelpCircle className="h-4 w-4" aria-hidden="true" />
            Unresolved Uncertainties &amp; Missing Information
          </h4>
          {investigation.missing_information.length === 0 ? (
            <p className="mt-2 flex items-center gap-1.5 text-xs text-fg-muted">
              <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
              None listed.
            </p>
          ) : (
            <ul className="mt-2 space-y-1.5 text-xs text-fg-secondary">
              {investigation.missing_information.map((gap, idx) => (
                <li key={idx} className="flex gap-2">
                  <span className="text-status-warning-fg">•</span>
                  <span>{gap}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="min-w-0 overflow-hidden rounded-lg border border-edge bg-surface-secondary p-3.5">
        <h4 className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-fg-secondary">
          <Eye className="h-4 w-4 text-fg-muted" aria-hidden="true" />
          Observed Evidence ({observedItems.length})
        </h4>
        {observedItems.length === 0 ? (
          <p className="mt-2 text-xs text-fg-muted">
            No code search or inspection evidence collected yet.
          </p>
        ) : (
          <ul className="mt-3 space-y-3">
            {observedItems.map((item) => (
              <li
                key={item.id}
                className="min-w-0 overflow-hidden rounded-md border border-edge bg-surface p-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="min-w-0 break-words font-medium text-fg">{item.title}</span>
                  <span className="shrink-0 rounded border border-edge bg-surface-secondary px-1.5 py-0.5 font-mono text-[11px] text-fg-secondary">
                    {item.source_tool}
                  </span>
                </div>
                <p className="mt-1 break-words text-xs text-fg-secondary">{item.summary}</p>
                {item.file_path && (
                  <p className="mt-1 truncate font-mono text-[11px] text-fg">
                    {item.file_path}
                    {item.line_start ? `:${item.line_start}` : ""}
                    {item.line_end && item.line_end !== item.line_start
                      ? `-${item.line_end}`
                      : ""}
                  </p>
                )}
                {item.snippet.length > 0 && (
                  <pre className="mt-2 max-h-40 w-full max-w-full overflow-auto rounded-md border border-edge bg-code p-2 font-mono text-[11px] leading-5">
                    {item.snippet.map((line) => (
                      <div
                        key={line.line_number}
                        className={`flex gap-2 rounded px-1 ${
                          line.is_match
                            ? "bg-code-match font-medium text-fg"
                            : "text-fg-secondary"
                        }`}
                      >
                        <span className="w-7 shrink-0 select-none text-right text-code-gutter">
                          {line.line_number}
                        </span>
                        <code className="whitespace-pre">{line.content}</code>
                      </div>
                    ))}
                  </pre>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>

      {hasTraceBreakdown && (
        <div className="rounded-lg border border-edge bg-surface-secondary p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="text-[11px] font-semibold uppercase tracking-wider text-fg-secondary">
              Workflow &amp; Relationship Breakdown
            </h4>
            {feedbackLink?.explanation && (
              <StatusBadge
                tone={
                  feedbackLink.connected === true
                    ? "success"
                    : feedbackLink.connected === false
                      ? "warning"
                      : "neutral"
                }
              >
                Feedback Link: {String(feedbackLink.connected)}
              </StatusBadge>
            )}
          </div>

          {directCalls.length > 0 && (
            <div>
              <p className="text-[11px] font-semibold text-status-success-fg">
                Direct Calls ({directCalls.length})
              </p>
              <ul className="mt-1 space-y-1 font-mono text-[11px] text-fg-secondary">
                {directCalls.slice(0, 5).map((item, idx) => (
                  <li key={idx} className="truncate">
                    • {item}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {inferredRels.length > 0 && (
            <div>
              <p className="text-[11px] font-semibold text-status-warning-fg">
                Inferred Relationships ({inferredRels.length})
              </p>
              <ul className="mt-1 space-y-1 font-mono text-[11px] text-fg-secondary">
                {inferredRels.slice(0, 5).map((item, idx) => (
                  <li key={idx} className="truncate">
                    • {item}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {unusedImports.length > 0 && (
            <div>
              <p className="text-[11px] font-semibold text-fg-secondary">
                Unused Imports ({unusedImports.length})
              </p>
              <ul className="mt-1 space-y-1 font-mono text-[11px] text-fg-muted">
                {unusedImports.slice(0, 4).map((item, idx) => (
                  <li key={idx} className="truncate">
                    • {item}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {classInheritance.length > 0 && (
            <div>
              <p className="text-[11px] font-semibold text-fg">
                Class Inheritance ({classInheritance.length})
              </p>
              <ul className="mt-1 space-y-1 font-mono text-[11px] text-fg-secondary">
                {classInheritance.slice(0, 4).map((item, idx) => (
                  <li key={idx} className="truncate">
                    • {item}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {hasCoverageGaps && coverageAudit && (
        <div className="rounded-lg border border-edge bg-surface-secondary p-3.5 space-y-2 text-xs">
          <h4 className="text-[11px] font-semibold uppercase tracking-wider text-fg-secondary">
            Coverage &amp; Unresolved Investigation Paths
          </h4>
          {(coverageAudit.uninspected_candidates?.length ?? 0) > 0 && (
            <p className="text-[11px] text-fg-secondary">
              <strong className="text-fg">Uninspected candidates:</strong>{" "}
              <span className="font-mono">
                {coverageAudit.uninspected_candidates?.join(", ")}
              </span>
            </p>
          )}
          {(coverageAudit.missing_layers?.length ?? 0) > 0 && (
            <p className="text-[11px] text-status-warning-fg">
              <strong>Missing layers:</strong>{" "}
              {coverageAudit.missing_layers?.join("; ")}
            </p>
          )}
          {(coverageAudit.limits_reached?.length ?? 0) > 0 && (
            <p className="text-[11px] text-fg-secondary">
              <strong className="text-fg">Bounds reached:</strong>{" "}
              {coverageAudit.limits_reached?.join(", ")}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
