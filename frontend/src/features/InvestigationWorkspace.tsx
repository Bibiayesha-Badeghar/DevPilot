import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  Bug,
  Clock,
  FileCode2,
  Loader2,
  Play,
  RefreshCw,
} from "lucide-react";
import { BugReplayPanel } from "../components/BugReplayPanel";
import { EvidencePanel } from "../components/EvidencePanel";
import { InvestigationReportPanel } from "../components/InvestigationReportPanel";
import { PatchReviewPanel } from "../components/PatchReviewPanel";
import { StatusBadge } from "../components/StatusBadge";
import { TestRunnerPanel } from "../components/TestRunnerPanel";
import { TimelineList } from "../components/TimelineList";
import { useInvestigationLive } from "../hooks/useInvestigationLive";
import {
  createInvestigation,
  listInvestigations,
  listProjects,
} from "../services/api";
import type { Investigation, InvestigationStatus } from "../types/investigation";
import type { ProjectSummary } from "../types/project";

interface InvestigationWorkspaceProps {
  onNavigateExplorer?: () => void;
  llmConfigured?: boolean;
}

function statusBadgeTone(
  status: InvestigationStatus
): "success" | "warning" | "error" | "neutral" {
  switch (status) {
    case "completed":
      return "success";
    case "running":
      return "warning";
    case "failed":
      return "error";
    default:
      return "neutral";
  }
}

export function InvestigationWorkspace({
  onNavigateExplorer,
  llmConfigured = false,
}: InvestigationWorkspaceProps) {
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [projectsLoading, setProjectsLoading] = useState<boolean>(true);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");

  const [history, setHistory] = useState<Investigation[]>([]);
  const [historyLoading, setHistoryLoading] = useState<boolean>(true);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const [titleInput, setTitleInput] = useState<string>("");
  const [bugReportInput, setBugReportInput] = useState<string>("");
  const [expectedInput, setExpectedInput] = useState<string>("");
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const [selectedInvestigationId, setSelectedInvestigationId] = useState<string | null>(null);
  const [detailTab, setDetailTab] = useState<
    "overview" | "replay" | "patch" | "tests" | "report"
  >("overview");
  const {
    investigation,
    timeline,
    evidence,
    patch,
    testsInfo,
    report,
    loading: liveLoading,
    error: liveError,
    refresh: refreshLive,
  } = useInvestigationLive(selectedInvestigationId);

  const loadInitialData = useCallback(async (signal?: AbortSignal) => {
    setProjectsLoading(true);
    setHistoryLoading(true);
    setHistoryError(null);
    try {
      const [projectRows, invRows] = await Promise.all([
        listProjects(signal),
        listInvestigations(undefined, signal),
      ]);
      setProjects(projectRows);
      setSelectedProjectId((current) => {
        if (current && projectRows.some((p) => p.id === current)) {
          return current;
        }
        return projectRows[0]?.id ?? "";
      });
      setHistory(invRows);
      setSelectedInvestigationId((current) => {
        if (current && invRows.some((inv) => inv.id === current)) {
          return current;
        }
        return invRows[0]?.id ?? null;
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }
      setHistoryError(
        err instanceof Error ? err.message : "Failed to load investigations."
      );
    } finally {
      setProjectsLoading(false);
      setHistoryLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadInitialData(controller.signal);
    return () => controller.abort();
  }, [loadInitialData]);

  useEffect(() => {
    if (!investigation) return;
    setHistory((prev) => {
      const exists = prev.some((item) => item.id === investigation.id);
      if (!exists) return [investigation, ...prev];
      return prev.map((item) =>
        item.id === investigation.id ? investigation : item
      );
    });
  }, [investigation]);

  const handleSubmitInvestigation = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedProjectId) {
      setSubmitError("Select a registered repository first.");
      return;
    }
    if (bugReportInput.trim().length < 5) {
      setSubmitError("Describe the bug with at least 5 characters.");
      return;
    }

    setSubmitting(true);
    setSubmitError(null);
    try {
      const created = await createInvestigation({
        project_id: selectedProjectId,
        bug_report: bugReportInput.trim(),
        title: titleInput,
        expected_behavior: expectedInput,
      });
      setHistory((prev) => [created, ...prev]);
      setSelectedInvestigationId(created.id);
      setTitleInput("");
      setBugReportInput("");
      setExpectedInput("");
    } catch (err) {
      setSubmitError(
        err instanceof Error ? err.message : "Failed to start investigation."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-[330px_1fr] xl:items-start">
      <div className="min-w-0 space-y-4">
        <section
          aria-labelledby="new-investigation-heading"
          className="rounded-xl border border-edge bg-surface p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id="new-investigation-heading" className="text-sm font-semibold text-fg">
              New Bug Investigation
            </h2>
            <StatusBadge tone={llmConfigured ? "success" : "neutral"}>
              {llmConfigured
                ? "LLM Assisted Mode Active"
                : "Deterministic Limited Mode (No API Key)"}
            </StatusBadge>
          </div>
          <p className="mt-1 text-[11px] leading-4 text-fg-secondary">
            Submit a natural-language bug report. DevPilot runs registered read-only tools and logs every step.
          </p>

          {!projectsLoading && projects.length === 0 ? (
            <div className="mt-3 space-y-2.5 rounded-lg border border-dashed border-edge-strong bg-surface-secondary p-3.5 text-xs text-fg-secondary">
              <p>
                No repositories are registered yet. Register a local repository first to investigate bugs.
              </p>
              {onNavigateExplorer && (
                <button
                  type="button"
                  onClick={onNavigateExplorer}
                  className="dp-focus rounded-lg bg-btn-primary px-3 py-1.5 font-semibold text-btn-primary-fg hover:bg-btn-primary-hover"
                >
                  Go to Repository Explorer
                </button>
              )}
            </div>
          ) : (
            <form onSubmit={(e) => void handleSubmitInvestigation(e)} className="mt-3 space-y-2.5">
              <div>
                <label
                  htmlFor="investigation-project-select"
                  className="mb-1 block text-[11px] font-medium text-fg-secondary"
                >
                  Target Repository
                </label>
                <select
                  id="investigation-project-select"
                  value={selectedProjectId}
                  onChange={(e) => setSelectedProjectId(e.target.value)}
                  disabled={projectsLoading}
                  className="dp-focus w-full rounded-lg border border-input-edge bg-input px-2.5 py-1.5 text-xs text-fg disabled:bg-disabled disabled:text-disabled-fg"
                >
                  {projects.map((project) => (
                    <option key={project.id} value={project.id}>
                      {project.name} ({project.repo_path})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label
                  htmlFor="investigation-title-input"
                  className="mb-1 block text-[11px] font-medium text-fg-secondary"
                >
                  Title (optional)
                </label>
                <input
                  id="investigation-title-input"
                  type="text"
                  value={titleInput}
                  onChange={(e) => setTitleInput(e.target.value)}
                  placeholder="Short summary (auto-derived if omitted)"
                  className="dp-focus w-full rounded-lg border border-input-edge bg-input px-2.5 py-1.5 text-xs text-fg placeholder:text-fg-muted"
                />
              </div>

              <div>
                <label
                  htmlFor="investigation-bug-report"
                  className="mb-1 block text-[11px] font-medium text-fg-secondary"
                >
                  Bug Report
                </label>
                <textarea
                  id="investigation-bug-report"
                  rows={2}
                  value={bugReportInput}
                  onChange={(e) => setBugReportInput(e.target.value)}
                  placeholder="Describe symptoms, function names, inputs, and observed vs. expected behavior…"
                  className="dp-focus w-full rounded-lg border border-input-edge bg-input px-2.5 py-1.5 text-xs text-fg placeholder:text-fg-muted"
                />
              </div>

              <div>
                <label
                  htmlFor="investigation-expected-input"
                  className="mb-1 block text-[11px] font-medium text-fg-secondary"
                >
                  Expected Behavior (optional)
                </label>
                <input
                  id="investigation-expected-input"
                  type="text"
                  value={expectedInput}
                  onChange={(e) => setExpectedInput(e.target.value)}
                  placeholder="e.g. calculate_order_total should return 99.0"
                  className="dp-focus w-full rounded-lg border border-input-edge bg-input px-2.5 py-1.5 text-xs text-fg placeholder:text-fg-muted"
                />
              </div>

              <button
                type="submit"
                disabled={submitting || !selectedProjectId}
                className="dp-focus inline-flex w-full items-center justify-center gap-2 rounded-lg bg-btn-primary px-4 py-2 text-xs font-semibold text-btn-primary-fg transition-colors hover:bg-btn-primary-hover disabled:cursor-not-allowed disabled:bg-disabled disabled:text-disabled-fg"
              >
                {submitting ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                ) : (
                  <Play className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                {submitting ? "Starting..." : "Start Investigation"}
              </button>
            </form>
          )}

          {submitError && (
            <div
              role="alert"
              className="mt-2.5 flex items-start gap-2 rounded-lg border border-status-danger-edge bg-status-danger-bg p-2.5 text-xs text-status-danger-fg"
            >
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>{submitError}</span>
            </div>
          )}
        </section>

        <section
          aria-labelledby="investigation-history-heading"
          className="rounded-xl border border-edge bg-surface p-4"
        >
          <div className="flex items-center justify-between">
            <h2
              id="investigation-history-heading"
              className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted"
            >
              Investigation History ({history.length})
            </h2>
            <button
              type="button"
              onClick={() => void loadInitialData()}
              aria-label="Refresh investigation history"
              className="dp-focus rounded p-1 text-fg-muted transition-colors hover:bg-hover hover:text-fg"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${historyLoading ? "animate-spin" : ""}`}
                aria-hidden="true"
              />
            </button>
          </div>

          {historyError ? (
            <div
              role="alert"
              className="mt-3 rounded-lg border border-status-danger-edge bg-status-danger-bg p-3 text-xs text-status-danger-fg"
            >
              {historyError}
            </div>
          ) : historyLoading && history.length === 0 ? (
            <p className="mt-3 text-xs text-fg-muted">Loading investigations…</p>
          ) : history.length === 0 ? (
            <div className="mt-3 rounded-lg border border-dashed border-edge-strong bg-surface-secondary p-3.5 text-xs text-fg-secondary">
              No investigations run yet. Submit a bug report above to begin.
            </div>
          ) : (
            <ul className="mt-3 max-h-[340px] space-y-2 overflow-y-auto pr-0.5">
              {history.map((item) => {
                const isSelected = item.id === selectedInvestigationId;
                return (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => setSelectedInvestigationId(item.id)}
                      className={`dp-focus w-full rounded-lg border p-2.5 text-left transition-colors ${
                        isSelected
                          ? "border-edge-strong bg-active"
                          : "border-edge bg-surface-secondary hover:bg-hover"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="line-clamp-2 text-xs font-semibold text-fg">
                          {item.title}
                        </span>
                        <StatusBadge tone={statusBadgeTone(item.status)}>
                          {item.status}
                        </StatusBadge>
                      </div>
                      <div className="mt-1.5 flex items-center justify-between text-[11px] text-fg-muted">
                        <span className="inline-flex items-center gap-1">
                          <Clock className="h-3 w-3" aria-hidden="true" />
                          {new Date(item.created_at).toLocaleTimeString()}
                        </span>
                        <span className="font-mono">{item.progress_percent}%</span>
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      </div>

      <div className="min-w-0 space-y-4">
        {!selectedInvestigationId && (
          <div className="rounded-xl border border-dashed border-edge-strong bg-surface p-8 text-center text-sm text-fg-secondary">
            Select an investigation from history or submit a new bug report on the left.
          </div>
        )}

        {selectedInvestigationId && liveLoading && !investigation && (
          <div className="rounded-xl border border-edge bg-surface p-6 text-sm text-fg-secondary">
            Loading live investigation state…
          </div>
        )}

        {liveError && (
          <div
            role="alert"
            className="rounded-xl border border-status-danger-edge bg-status-danger-bg p-4 text-xs text-status-danger-fg"
          >
            {liveError}
          </div>
        )}

        {investigation && (
          <>
            <section
              aria-labelledby="live-dashboard-heading"
              className="rounded-xl border border-edge bg-surface p-4"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <Bug className="h-4 w-4 text-fg-secondary" aria-hidden="true" />
                    <h2
                      id="live-dashboard-heading"
                      className="text-base font-semibold text-fg"
                    >
                      {investigation.title}
                    </h2>
                  </div>
                  <p className="mt-0.5 text-xs text-fg-secondary">
                    Current step:{" "}
                    <span className="text-fg">{investigation.current_step}</span>
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge tone={statusBadgeTone(investigation.status)}>
                    {investigation.status}
                  </StatusBadge>
                  <StatusBadge
                    tone={
                      investigation.analysis_mode === "llm_assisted"
                        ? "success"
                        : "neutral"
                    }
                  >
                    {investigation.analysis_mode}
                    {investigation.llm_model ? ` · ${investigation.llm_model}` : ""}
                  </StatusBadge>
                  <button
                    type="button"
                    onClick={() => void refreshLive()}
                    aria-label="Refresh live investigation"
                    className="dp-focus inline-flex items-center gap-1.5 rounded-lg border border-edge bg-btn-secondary px-2.5 py-1 text-xs text-btn-secondary-fg hover:bg-btn-secondary-hover"
                  >
                    <RefreshCw className="h-3 w-3" aria-hidden="true" />
                    Refresh
                  </button>
                </div>
              </div>

              <div className="mt-3">
                <div className="mb-1 flex items-center justify-between text-[11px] text-fg-muted">
                  <span>Workflow Progress</span>
                  <span className="font-mono text-fg-secondary">
                    {investigation.progress_percent}%
                  </span>
                </div>
                <div
                  role="progressbar"
                  aria-valuenow={investigation.progress_percent}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  className="h-1.5 w-full overflow-hidden rounded-full bg-surface-elevated"
                >
                  <div
                    className={`h-full transition-all duration-300 ${
                      investigation.status === "failed"
                        ? "bg-status-danger-solid"
                        : investigation.status === "completed"
                          ? "bg-status-success-solid"
                          : "bg-fg"
                    }`}
                    style={{ width: `${investigation.progress_percent}%` }}
                  />
                </div>
              </div>

              {investigation.status === "failed" && investigation.error_message && (
                <div
                  role="alert"
                  className="mt-3 flex items-start gap-2 rounded-lg border border-status-danger-edge bg-status-danger-bg p-3 text-xs text-status-danger-fg"
                >
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                  <div>
                    <p className="font-semibold">Investigation Failed</p>
                    <p className="mt-0.5 opacity-90">{investigation.error_message}</p>
                  </div>
                </div>
              )}

              <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
                <div className="max-h-28 overflow-y-auto rounded-lg border border-edge bg-surface-secondary p-3">
                  <h3 className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted">
                    Bug Report
                  </h3>
                  <p className="mt-1 whitespace-pre-wrap text-xs text-fg">
                    {investigation.bug_report}
                  </p>
                  {investigation.expected_behavior && (
                    <p className="mt-1.5 border-t border-edge pt-1.5 text-xs text-fg-secondary">
                      <strong className="text-fg">Expected:</strong>{" "}
                      {investigation.expected_behavior}
                    </p>
                  )}
                </div>

                <div className="max-h-28 overflow-y-auto rounded-lg border border-edge bg-surface-secondary p-3">
                  <h3 className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted">
                    Relevant Files ({investigation.relevant_files.length})
                  </h3>
                  {investigation.relevant_files.length === 0 ? (
                    <p className="mt-1.5 text-xs text-fg-muted">
                      No matching files localized yet.
                    </p>
                  ) : (
                    <ul className="mt-1.5 space-y-1">
                      {investigation.relevant_files.map((filePath) => (
                        <li
                          key={filePath}
                          className="flex items-center gap-1.5 font-mono text-xs text-fg"
                        >
                          <FileCode2
                            className="h-3.5 w-3.5 shrink-0 text-fg-muted"
                            aria-hidden="true"
                          />
                          <span className="truncate">{filePath}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </section>

            <div
              role="tablist"
              aria-label="Investigation sections"
              className="flex flex-wrap gap-1.5 rounded-xl border border-edge bg-surface p-1.5"
            >
              <button
                type="button"
                role="tab"
                aria-selected={detailTab === "overview"}
                onClick={() => setDetailTab("overview")}
                className={`dp-focus rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                  detailTab === "overview"
                    ? "border-edge-strong bg-active text-fg"
                    : "border-transparent text-fg-secondary hover:bg-hover hover:text-fg"
                }`}
              >
                Timeline &amp; Evidence ({timeline.length})
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={detailTab === "replay"}
                onClick={() => setDetailTab("replay")}
                className={`dp-focus rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                  detailTab === "replay"
                    ? "border-edge-strong bg-active text-fg"
                    : "border-transparent text-fg-secondary hover:bg-hover hover:text-fg"
                }`}
              >
                Bug Replay &amp; Rewind
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={detailTab === "patch"}
                onClick={() => setDetailTab("patch")}
                className={`dp-focus rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                  detailTab === "patch"
                    ? "border-edge-strong bg-active text-fg"
                    : "border-transparent text-fg-secondary hover:bg-hover hover:text-fg"
                }`}
              >
                Patch Review{patch ? ` · ${patch.status}` : ""}
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={detailTab === "tests"}
                onClick={() => setDetailTab("tests")}
                className={`dp-focus rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                  detailTab === "tests"
                    ? "border-edge-strong bg-active text-fg"
                    : "border-transparent text-fg-secondary hover:bg-hover hover:text-fg"
                }`}
              >
                Test Results ({testsInfo?.executions.length ?? 0})
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={detailTab === "report"}
                onClick={() => setDetailTab("report")}
                className={`dp-focus rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                  detailTab === "report"
                    ? "border-edge-strong bg-active text-fg"
                    : "border-transparent text-fg-secondary hover:bg-hover hover:text-fg"
                }`}
              >
                Final Report
              </button>
            </div>

            {detailTab === "overview" && (
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-[0.9fr_1.3fr]">
                <section
                  aria-labelledby="timeline-heading"
                  className="min-w-0 rounded-xl border border-edge bg-surface p-4 lg:max-h-[600px] lg:overflow-y-auto"
                >
                  <div className="mb-3 flex items-center justify-between gap-2">
                    <h3 id="timeline-heading" className="text-sm font-semibold text-fg">
                      Evidence Timeline ({timeline.length})
                    </h3>
                    <span className="text-[11px] text-fg-muted">
                      Click event to inspect payload
                    </span>
                  </div>
                  <TimelineList events={timeline} />
                </section>

                <section
                  aria-labelledby="evidence-heading"
                  className="min-w-0 rounded-xl border border-edge bg-surface p-4 lg:max-h-[600px] lg:overflow-y-auto"
                >
                  <h3 id="evidence-heading" className="mb-3 text-sm font-semibold text-fg">
                    Evidence &amp; Epistemic Assessment
                  </h3>
                  <EvidencePanel
                    investigation={investigation}
                    evidence={evidence}
                    workflowTrace={
                      (timeline.find((ev) => ev.event_type === "execution_path_traced")
                        ?.details as Record<string, unknown> | undefined) ?? null
                    }
                    rankedCandidates={
                      (timeline.find((ev) => ev.event_type === "relevant_files_identified")
                        ?.details?.ranked_candidates as Array<{
                          file_path: string;
                          score: number;
                          file_role: string;
                          architectural_role?: string;
                          selection_reason: string;
                        }>) ?? []
                    }
                    coverageAudit={
                      (timeline.find((ev) => ev.event_type === "coverage_reviewed")
                        ?.details as Record<string, unknown> | undefined) ?? null
                    }
                    hypothesisDetails={
                      (timeline.find(
                        (ev) =>
                          ev.event_type === "hypothesis_generated" ||
                          ev.event_type === "insufficient_evidence_recorded"
                      )?.details as Record<string, unknown> | undefined) ?? null
                    }
                  />
                </section>
              </div>
            )}

            {detailTab === "replay" && (
              <BugReplayPanel
                investigation={investigation}
                timeline={timeline}
                patch={patch}
                testsInfo={testsInfo}
              />
            )}

            {detailTab === "patch" && (
              <PatchReviewPanel
                investigationId={investigation.id}
                investigationStatus={investigation.status}
                patch={patch}
                onPatchUpdated={refreshLive}
              />
            )}

            {detailTab === "tests" && (
              <TestRunnerPanel
                investigationId={investigation.id}
                testsInfo={testsInfo}
                onTestsCompleted={refreshLive}
              />
            )}

            {detailTab === "report" && (
              <InvestigationReportPanel
                report={report}
                onRefreshReport={refreshLive}
              />
            )}
          </>
        )}
      </div>
    </div>
  );
}
