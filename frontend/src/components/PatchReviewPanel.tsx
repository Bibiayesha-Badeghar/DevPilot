import { useState } from "react";
import {
  AlertTriangle,
  Check,
  FileDiff,
  GitPullRequest,
  RotateCcw,
  ShieldAlert,
  X,
} from "lucide-react";
import {
  approveInvestigationPatch,
  generateInvestigationPatch,
  rejectInvestigationPatch,
  rollbackInvestigationPatch,
} from "../services/api";
import type { PatchStatus, ProposedPatch } from "../types/patch";
import { StatusBadge } from "./StatusBadge";

interface PatchReviewPanelProps {
  investigationId: string;
  investigationStatus: string;
  patch: ProposedPatch | null;
  onPatchUpdated: () => Promise<void>;
}

function patchTone(
  status: PatchStatus
): "success" | "warning" | "error" | "neutral" {
  switch (status) {
    case "approved_applied":
      return "success";
    case "pending_approval":
      return "warning";
    case "rejected":
      return "error";
    default:
      return "neutral";
  }
}

export function PatchReviewPanel({
  investigationId,
  investigationStatus,
  patch,
  onPatchUpdated,
}: PatchReviewPanelProps) {
  const [viewMode, setViewMode] = useState<"diff" | "split">("diff");
  const [decisionNote, setDecisionNote] = useState<string>("");
  const [actionLoading, setActionLoading] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const runAction = async (
    label: string,
    fn: () => Promise<ProposedPatch>
  ) => {
    setActionLoading(label);
    setActionError(null);
    try {
      await fn();
      setDecisionNote("");
      await onPatchUpdated();
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Patch action failed."
      );
    } finally {
      setActionLoading(null);
    }
  };

  if (investigationStatus !== "completed" && !patch) {
    return null;
  }

  if (!patch) {
    return (
      <section
        aria-labelledby="patch-review-heading"
        className="rounded-xl border border-edge bg-surface p-5"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 id="patch-review-heading" className="text-sm font-semibold text-fg">
              Patch Review &amp; Approval
            </h3>
            <p className="mt-0.5 text-xs text-fg-secondary">
              No proposed patch recorded yet for this investigation.
            </p>
          </div>
          <button
            type="button"
            disabled={actionLoading !== null}
            onClick={() =>
              void runAction("generate", () =>
                generateInvestigationPatch(investigationId)
              )
            }
            className="dp-focus inline-flex items-center gap-1.5 rounded-lg bg-btn-primary px-3.5 py-1.5 text-xs font-semibold text-btn-primary-fg hover:bg-btn-primary-hover disabled:cursor-not-allowed disabled:bg-disabled disabled:text-disabled-fg"
          >
            <FileDiff className="h-3.5 w-3.5" aria-hidden="true" />
            {actionLoading === "generate" ? "Generating..." : "Generate Patch Proposal"}
          </button>
        </div>
        {actionError && (
          <div
            role="alert"
            className="mt-3 rounded-lg border border-status-danger-edge bg-status-danger-bg p-3 text-xs text-status-danger-fg"
          >
            {actionError}
          </div>
        )}
      </section>
    );
  }

  const diffLines = patch.unified_diff ? patch.unified_diff.split("\n") : [];

  return (
    <section
      aria-labelledby="patch-review-heading"
      className="rounded-xl border border-edge bg-surface p-5 space-y-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <GitPullRequest className="h-4 w-4 text-fg-secondary" aria-hidden="true" />
            <h3 id="patch-review-heading" className="text-sm font-semibold text-fg">
              Patch Review &amp; Approval
            </h3>
            <StatusBadge tone={patchTone(patch.status)}>{patch.status}</StatusBadge>
            <StatusBadge tone="neutral">{patch.generation_mode}</StatusBadge>
          </div>
          {patch.file_path && (
            <p className="mt-1 font-mono text-xs text-fg-secondary">
              {patch.file_path}
            </p>
          )}
        </div>

        {patch.unified_diff && (
          <div className="inline-flex rounded-lg border border-edge bg-surface-secondary p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setViewMode("diff")}
              className={`dp-focus rounded-md px-2.5 py-1 font-medium transition-colors ${
                viewMode === "diff"
                  ? "bg-btn-primary text-btn-primary-fg"
                  : "text-fg-secondary hover:bg-hover hover:text-fg"
              }`}
            >
              View Diff
            </button>
            <button
              type="button"
              onClick={() => setViewMode("split")}
              className={`dp-focus rounded-md px-2.5 py-1 font-medium transition-colors ${
                viewMode === "split"
                  ? "bg-btn-primary text-btn-primary-fg"
                  : "text-fg-secondary hover:bg-hover hover:text-fg"
              }`}
            >
              Original / Proposed
            </button>
          </div>
        )}
      </div>

      <div className="rounded-lg border border-edge bg-surface-secondary p-3.5 text-xs text-fg-secondary">
        <p className="font-semibold text-fg">Explanation</p>
        <p className="mt-1 leading-5">{patch.explanation}</p>
        {patch.decision_note && (
          <p className="mt-2 border-t border-edge pt-2 text-fg-muted">
            <strong className="text-fg-secondary">Decision note:</strong>{" "}
            {patch.decision_note}
          </p>
        )}
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <div className="rounded-lg border border-edge bg-surface-secondary p-3.5 text-xs">
          <h4 className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted">
            Supporting Evidence
          </h4>
          {patch.supporting_evidence.length === 0 ? (
            <p className="mt-2 text-fg-muted">None listed.</p>
          ) : (
            <ul className="mt-2 space-y-1 text-fg-secondary">
              {patch.supporting_evidence.map((item, idx) => (
                <li key={idx} className="flex gap-2">
                  <span className="text-fg-muted">•</span>
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-lg border border-edge bg-surface-secondary p-3.5 text-xs">
          <h4 className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-status-warning-fg">
            <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
            Potential Risks
          </h4>
          {patch.potential_risks.length === 0 ? (
            <p className="mt-2 text-fg-muted">No explicit risks recorded.</p>
          ) : (
            <ul className="mt-2 space-y-1 text-fg-secondary">
              {patch.potential_risks.map((risk, idx) => (
                <li key={idx} className="flex gap-2">
                  <span className="text-status-warning-fg">•</span>
                  <span>{risk}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {patch.unified_diff && viewMode === "diff" && (
        <div className="overflow-hidden rounded-lg border border-edge bg-code">
          <div className="border-b border-edge bg-code-header px-3 py-2 font-mono text-[11px] text-fg-secondary">
            Unified Diff
          </div>
          <pre className="max-h-72 overflow-auto p-3 font-mono text-xs leading-5">
            {diffLines.map((line, idx) => {
              const lineClass =
                line.startsWith("+") && !line.startsWith("+++")
                  ? "bg-diff-add text-diff-add-fg"
                  : line.startsWith("-") && !line.startsWith("---")
                    ? "bg-diff-del text-diff-del-fg"
                    : line.startsWith("@@")
                      ? "font-semibold text-fg"
                      : "text-fg-secondary";
              return (
                <div key={idx} className={`whitespace-pre px-2 ${lineClass}`}>
                  {line}
                </div>
              );
            })}
          </pre>
        </div>
      )}

      {patch.unified_diff && viewMode === "split" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="min-w-0 overflow-hidden rounded-lg border border-edge bg-code">
            <div className="border-b border-edge bg-code-header px-3 py-2 font-mono text-[11px] text-fg-secondary">
              Original Code
            </div>
            <pre className="max-h-72 overflow-auto p-3 font-mono text-xs leading-5 text-fg-secondary">
              {patch.original_code}
            </pre>
          </div>
          <div className="min-w-0 overflow-hidden rounded-lg border border-edge bg-code">
            <div className="border-b border-edge bg-code-header px-3 py-2 font-mono text-[11px] text-status-success-fg">
              Proposed Code
            </div>
            <pre className="max-h-72 overflow-auto p-3 font-mono text-xs leading-5 text-fg">
              {patch.proposed_code}
            </pre>
          </div>
        </div>
      )}

      {actionError && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-status-danger-edge bg-status-danger-bg p-3 text-xs text-status-danger-fg"
        >
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span>{actionError}</span>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3 border-t border-edge pt-4">
        <input
          type="text"
          value={decisionNote}
          onChange={(e) => setDecisionNote(e.target.value)}
          placeholder="Optional approval/rejection note…"
          aria-label="Patch decision note"
          className="dp-focus min-w-[220px] flex-1 rounded-lg border border-input-edge bg-input px-3 py-1.5 text-xs text-fg placeholder:text-fg-muted"
        />

        {patch.status === "pending_approval" && (
          <>
            <button
              type="button"
              disabled={actionLoading !== null}
              onClick={() =>
                void runAction("approve", () =>
                  approveInvestigationPatch(investigationId, decisionNote)
                )
              }
              className="dp-focus inline-flex items-center gap-1.5 rounded-lg border border-status-success-edge bg-status-success-bg px-3.5 py-1.5 text-xs font-semibold text-status-success-fg transition-colors hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Check className="h-3.5 w-3.5" aria-hidden="true" />
              {actionLoading === "approve" ? "Applying..." : "Approve & Apply Patch"}
            </button>
            <button
              type="button"
              disabled={actionLoading !== null}
              onClick={() =>
                void runAction("reject", () =>
                  rejectInvestigationPatch(investigationId, decisionNote)
                )
              }
              className="dp-focus inline-flex items-center gap-1.5 rounded-lg border border-status-danger-edge bg-status-danger-bg px-3.5 py-1.5 text-xs font-semibold text-status-danger-fg transition-colors hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
              {actionLoading === "reject" ? "Rejecting..." : "Reject Patch"}
            </button>
          </>
        )}

        {patch.status === "approved_applied" && patch.backup_available && (
          <button
            type="button"
            disabled={actionLoading !== null}
            onClick={() =>
              void runAction("rollback", () =>
                rollbackInvestigationPatch(investigationId, decisionNote)
              )
            }
            className="dp-focus inline-flex items-center gap-1.5 rounded-lg border border-status-warning-edge bg-status-warning-bg px-3.5 py-1.5 text-xs font-semibold text-status-warning-fg transition-colors hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            {actionLoading === "rollback" ? "Rolling back..." : "Rollback Patch"}
          </button>
        )}

        {(patch.status === "rejected" ||
          patch.status === "rolled_back" ||
          patch.status === "not_available") && (
          <button
            type="button"
            disabled={actionLoading !== null}
            onClick={() =>
              void runAction("regenerate", () =>
                generateInvestigationPatch(investigationId)
              )
            }
            className="dp-focus inline-flex items-center gap-1.5 rounded-lg border border-edge bg-btn-secondary px-3.5 py-1.5 text-xs font-medium text-btn-secondary-fg hover:bg-btn-secondary-hover disabled:cursor-not-allowed disabled:bg-disabled disabled:text-disabled-fg"
          >
            <FileDiff className="h-3.5 w-3.5" aria-hidden="true" />
            {actionLoading === "regenerate" ? "Regenerating..." : "Regenerate Patch"}
          </button>
        )}
      </div>
    </section>
  );
}
