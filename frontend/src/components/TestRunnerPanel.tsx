import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  FlaskConical,
  Loader2,
  Play,
  XCircle,
} from "lucide-react";
import { runInvestigationTests } from "../services/api";
import type {
  InvestigationTests,
  TestExecution,
  TestRunStatus,
  VerificationStatus,
} from "../types/verification";
import { StatusBadge } from "./StatusBadge";

interface TestRunnerPanelProps {
  investigationId: string;
  testsInfo: InvestigationTests | null;
  onTestsCompleted: () => Promise<void>;
}

function runStatusTone(
  status: TestRunStatus
): "success" | "error" | "warning" | "neutral" {
  switch (status) {
    case "passed":
      return "success";
    case "failed":
    case "error":
    case "timed_out":
      return "error";
    default:
      return "neutral";
  }
}

function verificationTone(
  status: VerificationStatus
): "success" | "warning" | "error" | "neutral" {
  switch (status) {
    case "verified_fixed":
      return "success";
    case "failure_reproduced":
      return "warning";
    case "fix_failed":
      return "error";
    default:
      return "neutral";
  }
}

export function TestRunnerPanel({
  investigationId,
  testsInfo,
  onTestsCompleted,
}: TestRunnerPanelProps) {
  const [selectedPaths, setSelectedPaths] = useState<string[]>([]);
  const [running, setRunning] = useState<boolean>(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [expandedRunIds, setExpandedRunIds] = useState<Record<string, boolean>>({});

  const available = testsInfo?.available_test_files ?? [];
  const executions: TestExecution[] = testsInfo?.executions ?? [];

  const togglePath = (path: string) => {
    setSelectedPaths((prev) =>
      prev.includes(path) ? prev.filter((item) => item !== path) : [...prev, path]
    );
  };

  const handleRunTests = async () => {
    setRunning(true);
    setRunError(null);
    try {
      const execResult = await runInvestigationTests(investigationId, selectedPaths);
      setExpandedRunIds((prev) => ({ ...prev, [execResult.id]: true }));
      await onTestsCompleted();
    } catch (err) {
      setRunError(err instanceof Error ? err.message : "Test execution failed.");
    } finally {
      setRunning(false);
    }
  };

  return (
    <section
      aria-labelledby="test-runner-heading"
      className="rounded-xl border border-edge bg-surface p-5 space-y-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <FlaskConical className="h-4 w-4 text-fg-secondary" aria-hidden="true" />
            <h3 id="test-runner-heading" className="text-sm font-semibold text-fg">
              Controlled Test Runner (pytest)
            </h3>
          </div>
          <p className="mt-1 text-xs text-fg-secondary">
            Executes allowlisted{" "}
            <code className="rounded bg-surface-secondary px-1 py-0.5 font-mono text-fg">
              python -m pytest
            </code>{" "}
            inside the repository with timeout and sanitized environment variables (not a VM sandbox).
          </p>
        </div>

        <button
          type="button"
          onClick={() => void handleRunTests()}
          disabled={running}
          className="dp-focus inline-flex items-center gap-2 rounded-lg bg-btn-primary px-3.5 py-2 text-xs font-semibold text-btn-primary-fg transition-colors hover:bg-btn-primary-hover disabled:cursor-not-allowed disabled:bg-disabled disabled:text-disabled-fg"
        >
          {running ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
          ) : (
            <Play className="h-3.5 w-3.5" aria-hidden="true" />
          )}
          {running
            ? "Running pytest..."
            : selectedPaths.length > 0
              ? `Run Selected (${selectedPaths.length})`
              : "Run All Discovered Tests"}
        </button>
      </div>

      <div className="rounded-lg border border-edge bg-surface-secondary p-3.5">
        <h4 className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted">
          Discovered Test Files ({available.length})
        </h4>
        {available.length === 0 ? (
          <p className="mt-2 text-xs text-fg-muted">
            No pytest test files detected under standard conventions.
          </p>
        ) : (
          <div className="mt-2 flex flex-wrap gap-2">
            {available.map((path) => {
              const checked = selectedPaths.includes(path);
              return (
                <label
                  key={path}
                  className={`inline-flex cursor-pointer items-center gap-2 rounded-md border px-2.5 py-1 font-mono text-xs transition-colors ${
                    checked
                      ? "border-edge-strong bg-active font-medium text-fg"
                      : "border-edge bg-surface text-fg-secondary hover:bg-hover hover:text-fg"
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => togglePath(path)}
                    className="rounded border-edge-strong bg-input text-fg accent-current"
                  />
                  <span>{path}</span>
                </label>
              );
            })}
          </div>
        )}
      </div>

      {runError && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-status-danger-edge bg-status-danger-bg p-3 text-xs text-status-danger-fg"
        >
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span>{runError}</span>
        </div>
      )}

      {executions.length === 0 ? (
        <div className="rounded-lg border border-dashed border-edge-strong bg-surface-secondary p-4 text-xs text-fg-secondary">
          No tests have been executed for this investigation yet.
        </div>
      ) : (
        <ul aria-label="Test execution history" className="space-y-2.5">
          {executions.map((run) => {
            const expanded = Boolean(expandedRunIds[run.id]);
            return (
              <li
                key={run.id}
                className="rounded-lg border border-edge bg-surface-secondary"
              >
                <button
                  type="button"
                  onClick={() =>
                    setExpandedRunIds((prev) => ({
                      ...prev,
                      [run.id]: !prev[run.id],
                    }))
                  }
                  aria-expanded={expanded}
                  className="dp-focus flex w-full flex-wrap items-center justify-between gap-2 rounded-lg p-3.5 text-left text-xs"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    {run.status === "passed" ? (
                      <CheckCircle2
                        className="h-4 w-4 text-status-success-fg"
                        aria-hidden="true"
                      />
                    ) : (
                      <XCircle
                        className="h-4 w-4 text-status-danger-fg"
                        aria-hidden="true"
                      />
                    )}
                    <code className="font-mono text-fg">{run.command_display}</code>
                    <StatusBadge tone={runStatusTone(run.status)}>
                      {run.status}
                    </StatusBadge>
                    <StatusBadge tone={verificationTone(run.verification_status)}>
                      {run.verification_status}
                    </StatusBadge>
                  </div>

                  <div className="flex items-center gap-3 font-mono text-[11px] text-fg-muted">
                    <span className="text-status-success-fg">
                      {run.passed_count} passed
                    </span>
                    <span
                      className={
                        run.failed_count > 0 ? "text-status-danger-fg" : ""
                      }
                    >
                      {run.failed_count} failed
                    </span>
                    <span>{run.skipped_count} skipped</span>
                    <span>{run.duration_ms} ms</span>
                    {expanded ? (
                      <ChevronDown className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <ChevronRight className="h-4 w-4" aria-hidden="true" />
                    )}
                  </div>
                </button>

                {expanded && (
                  <div className="space-y-2 border-t border-edge bg-code p-3.5 text-xs">
                    <div className="flex flex-wrap gap-4 font-mono text-[11px] text-fg-muted">
                      <span>Exit code: {run.exit_code ?? "N/A"}</span>
                      <span>
                        Patch applied at run: {run.patch_applied_at_run ? "yes" : "no"}
                      </span>
                      <span>Errors: {run.error_count}</span>
                      <span>Ran: {new Date(run.created_at).toLocaleString()}</span>
                    </div>

                    {run.stdout && (
                      <div>
                        <p className="mb-1 font-mono text-[11px] text-fg-muted">
                          stdout
                        </p>
                        <pre className="max-h-56 overflow-auto rounded-md border border-edge bg-surface p-2.5 font-mono text-[11px] leading-5 text-fg">
                          {run.stdout}
                        </pre>
                      </div>
                    )}

                    {run.stderr && (
                      <div>
                        <p className="mb-1 font-mono text-[11px] text-status-danger-fg">
                          stderr
                        </p>
                        <pre className="max-h-40 overflow-auto rounded-md border border-status-danger-edge bg-status-danger-bg p-2.5 font-mono text-[11px] leading-5 text-status-danger-fg">
                          {run.stderr}
                        </pre>
                      </div>
                    )}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
