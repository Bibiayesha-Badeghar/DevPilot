import { Download, FileCheck, RefreshCw } from "lucide-react";
import type { InvestigationReport } from "../types/verification";
import { StatusBadge } from "./StatusBadge";

interface InvestigationReportPanelProps {
  report: InvestigationReport | null;
  onRefreshReport: () => Promise<void>;
}

export function InvestigationReportPanel({
  report,
  onRefreshReport,
}: InvestigationReportPanelProps) {
  if (!report) {
    return (
      <section
        aria-labelledby="final-report-heading"
        className="rounded-xl border border-dashed border-edge-strong bg-surface p-6 text-center"
      >
        <FileCheck className="mx-auto h-6 w-6 text-fg-muted" aria-hidden="true" />
        <h3 id="final-report-heading" className="mt-2 text-sm font-semibold text-fg">
          Final Investigation Report Unavailable
        </h3>
        <p className="mt-1 text-xs text-fg-secondary">
          Complete the investigation or refresh once analysis finishes to compile the structured report.
        </p>
        <button
          type="button"
          onClick={() => void onRefreshReport()}
          className="dp-focus mt-4 inline-flex items-center gap-1.5 rounded-lg border border-edge bg-btn-secondary px-3.5 py-1.5 text-xs font-medium text-btn-secondary-fg hover:bg-btn-secondary-hover"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Load Final Report
        </button>
      </section>
    );
  }

  const handleDownloadJson = () => {
    const blob = new Blob([JSON.stringify(report, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `devpilot-report-${report.investigation_id}.json`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const verified = report.verification_results.hypothesis_verified;

  return (
    <section
      aria-labelledby="final-report-heading"
      className="rounded-xl border border-edge bg-surface p-5 space-y-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <FileCheck className="h-4 w-4 text-fg-secondary" aria-hidden="true" />
            <h3 id="final-report-heading" className="text-sm font-semibold text-fg">
              Final Investigation Report
            </h3>
            <StatusBadge tone={verified ? "success" : "warning"}>
              {report.verification_results.verification_status}
            </StatusBadge>
          </div>
          <p className="mt-1 text-xs text-fg-muted">
            Generated at <span className="font-mono">{report.generated_at}</span>
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void onRefreshReport()}
            className="dp-focus inline-flex items-center gap-1.5 rounded-lg border border-edge bg-btn-secondary px-3 py-1.5 text-xs font-medium text-btn-secondary-fg hover:bg-btn-secondary-hover"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh Report
          </button>
          <button
            type="button"
            onClick={handleDownloadJson}
            className="dp-focus inline-flex items-center gap-1.5 rounded-lg bg-btn-primary px-3 py-1.5 text-xs font-semibold text-btn-primary-fg hover:bg-btn-primary-hover"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            Export JSON
          </button>
        </div>
      </div>

      <div className="rounded-lg border border-edge bg-surface-secondary p-3.5 text-xs">
        <p className="font-semibold text-fg">Verification Conclusion</p>
        <p className="mt-1 text-fg-secondary">{report.verification_results.summary}</p>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 text-xs">
        <div className="rounded-lg border border-edge bg-surface-secondary p-3.5 space-y-2">
          <h4 className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted">
            Original Report &amp; Hypothesis
          </h4>
          <p className="text-fg">{report.original_bug_report}</p>
          {report.expected_behavior && (
            <p className="text-fg-secondary">
              <strong className="text-fg">Expected:</strong> {report.expected_behavior}
            </p>
          )}
          <p className="border-t border-edge pt-2 text-fg">
            <strong>Hypothesis:</strong>{" "}
            {report.root_cause_hypothesis ?? "Insufficient evidence to form a hypothesis."}
          </p>
          <p className="text-fg-secondary">
            <strong className="text-fg">Confidence:</strong>{" "}
            {report.confidence_and_limitations.confidence_level} (
            {report.confidence_and_limitations.analysis_mode}) —{" "}
            {report.confidence_and_limitations.confidence_explanation}
          </p>
        </div>

        <div className="rounded-lg border border-edge bg-surface-secondary p-3.5 space-y-2">
          <h4 className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted">
            Proposed Changes &amp; Files Inspected
          </h4>
          <p className="text-fg">
            <strong>Patch status:</strong>{" "}
            <span className="font-mono">{report.proposed_changes.status}</span>
            {report.proposed_changes.file_path ? ` (${report.proposed_changes.file_path})` : ""}
          </p>
          <p className="text-fg-secondary">{report.proposed_changes.explanation}</p>
          <div className="border-t border-edge pt-2">
            <p className="font-semibold text-fg">
              Files Inspected ({report.files_inspected.length})
            </p>
            <p className="mt-1 font-mono text-[11px] text-fg-secondary">
              {report.files_inspected.length > 0 ? report.files_inspected.join(", ") : "None"}
            </p>
          </div>
        </div>

        <div className="rounded-lg border border-edge bg-surface-secondary p-3.5">
          <h4 className="text-[11px] font-semibold uppercase tracking-wider text-status-warning-fg">
            Remaining Risks
          </h4>
          {report.remaining_risks.length === 0 ? (
            <p className="mt-2 text-fg-muted">None recorded.</p>
          ) : (
            <ul className="mt-2 space-y-1 text-fg-secondary">
              {report.remaining_risks.map((risk, idx) => (
                <li key={idx}>• {risk}</li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-lg border border-edge bg-surface-secondary p-3.5">
          <h4 className="text-[11px] font-semibold uppercase tracking-wider text-status-success-fg">
            Recommended Next Steps
          </h4>
          {report.recommended_next_steps.length === 0 ? (
            <p className="mt-2 text-fg-muted">None.</p>
          ) : (
            <ul className="mt-2 space-y-1 text-fg-secondary">
              {report.recommended_next_steps.map((step, idx) => (
                <li key={idx}>• {step}</li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </section>
  );
}
