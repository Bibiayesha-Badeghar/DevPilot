import { useCallback, useEffect, useState } from "react";
import {
  FileCode2,
  GitCommitHorizontal,
  History,
  Lightbulb,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { getInvestigationGitHistory } from "../services/api";
import type {
  Investigation,
  InvestigationGitHistory,
  TimelineEvent,
} from "../types/investigation";
import type { ProposedPatch } from "../types/patch";
import type { InvestigationTests } from "../types/verification";
import { StatusBadge } from "./StatusBadge";
import { TimelineList, classifyTimelineStage } from "./TimelineList";

interface BugReplayPanelProps {
  investigation: Investigation;
  timeline: TimelineEvent[];
  patch: ProposedPatch | null;
  testsInfo: InvestigationTests | null;
}

export function BugReplayPanel({
  investigation,
  timeline,
  patch,
  testsInfo,
}: BugReplayPanelProps) {
  const [activeIndex, setActiveIndex] = useState<number | null>(
    timeline.length > 0 ? 0 : null
  );
  const [gitHistory, setGitHistory] = useState<InvestigationGitHistory | null>(
    null
  );
  const [gitLoading, setGitLoading] = useState<boolean>(true);
  const [gitError, setGitError] = useState<string | null>(null);

  const loadGitHistory = useCallback(
    async (signal?: AbortSignal) => {
      setGitLoading(true);
      setGitError(null);
      try {
        const data = await getInvestigationGitHistory(investigation.id, signal);
        setGitHistory(data);
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setGitError(
          err instanceof Error ? err.message : "Failed to load Git commit history."
        );
      } finally {
        setGitLoading(false);
      }
    },
    [investigation.id]
  );

  useEffect(() => {
    setActiveIndex(timeline.length > 0 ? 0 : null);
  }, [investigation.id]);

  useEffect(() => {
    const controller = new AbortController();
    void loadGitHistory(controller.signal);
    return () => controller.abort();
  }, [loadGitHistory]);

  const activeEvent =
    activeIndex !== null ? timeline[activeIndex] ?? null : timeline[0] ?? null;
  const latestRun = testsInfo?.executions[0] ?? null;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <section className="rounded-xl border border-edge bg-surface p-4 space-y-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-fg">
            <History className="h-4 w-4 text-fg-secondary" aria-hidden="true" />
            1. Bug Reported &amp; Localized
          </div>
          <p className="text-xs leading-5 text-fg-secondary line-clamp-3">
            {investigation.bug_report}
          </p>
          <p className="font-mono text-[11px] text-fg-muted">
            {investigation.relevant_files.length} localized file(s) ·{" "}
            {investigation.keywords.slice(0, 4).join(", ") || "no explicit tokens"}
          </p>
        </section>

        <section className="rounded-xl border border-edge bg-surface p-4 space-y-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-fg">
            <Lightbulb className="h-4 w-4 text-status-warning-fg" aria-hidden="true" />
            2. Root-Cause Assessment
          </div>
          <p className="text-xs leading-5 text-fg-secondary line-clamp-3">
            {investigation.hypothesis ??
              "Insufficient repository evidence to form a defensible root-cause hypothesis."}
          </p>
          <div className="flex flex-wrap items-center gap-1.5">
            <StatusBadge tone="neutral">
              Confidence: {investigation.confidence_level}
            </StatusBadge>
            <StatusBadge tone={investigation.hypothesis_verified ? "success" : "neutral"}>
              {investigation.hypothesis_verified ? "Verified Fix" : "Unverified"}
            </StatusBadge>
          </div>
        </section>

        <section className="rounded-xl border border-edge bg-surface p-4 space-y-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-fg">
            <ShieldCheck className="h-4 w-4 text-status-success-fg" aria-hidden="true" />
            3. Patch &amp; Verification Outcome
          </div>
          <p className="text-xs leading-5 text-fg-secondary">
            Patch status:{" "}
            <span className="font-mono text-fg">
              {patch?.status ?? "not_generated"}
            </span>
            {patch?.file_path ? ` on ${patch.file_path}` : ""}
          </p>
          <p className="text-[11px] text-fg-muted">
            {latestRun
              ? `Latest pytest run: ${latestRun.status} (${latestRun.passed_count} passed, ${latestRun.failed_count} failed)`
              : "No pytest execution recorded yet."}
          </p>
        </section>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1.15fr_0.85fr]">
        <section
          aria-labelledby="replay-timeline-heading"
          className="min-w-0 rounded-xl border border-edge bg-surface p-4"
        >
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h3 id="replay-timeline-heading" className="text-sm font-semibold text-fg">
              Step-by-Step Investigation Replay ({timeline.length})
            </h3>
            {activeEvent && (
              <StatusBadge tone="neutral">
                {classifyTimelineStage(activeEvent.event_type)} · #
                {activeEvent.sequence_number}
              </StatusBadge>
            )}
          </div>

          {activeEvent && (
            <div className="mb-3 rounded-lg border border-edge-strong bg-surface-secondary p-3 text-xs space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono font-semibold text-fg">
                  Frame #{activeEvent.sequence_number}: {activeEvent.event_type}
                </span>
                <span className="font-mono text-[11px] text-fg-muted">
                  {new Date(activeEvent.created_at).toLocaleString()}
                </span>
              </div>
              <p className="text-fg-secondary">{activeEvent.description}</p>
              {activeEvent.file_path && (
                <p className="flex items-center gap-1 font-mono text-[11px] text-fg">
                  <FileCode2 className="h-3 w-3 text-fg-muted" aria-hidden="true" />
                  {activeEvent.file_path}
                </p>
              )}
            </div>
          )}

          <div className="max-h-[460px] overflow-y-auto pr-0.5">
            <TimelineList
              events={timeline}
              activeIndex={activeIndex}
              onActiveIndexChange={setActiveIndex}
            />
          </div>
        </section>

        <section
          aria-labelledby="git-history-heading"
          className="min-w-0 rounded-xl border border-edge bg-surface p-4 space-y-3"
        >
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <GitCommitHorizontal className="h-4 w-4 text-fg-secondary" aria-hidden="true" />
              <h3 id="git-history-heading" className="text-sm font-semibold text-fg">
                Git History on Localized Files
              </h3>
            </div>
            <button
              type="button"
              onClick={() => void loadGitHistory()}
              disabled={gitLoading}
              aria-label="Refresh Git history"
              className="dp-focus rounded p-1 text-fg-muted transition-colors hover:bg-hover hover:text-fg disabled:opacity-50"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${gitLoading ? "animate-spin" : ""}`}
                aria-hidden="true"
              />
            </button>
          </div>

          {gitLoading && !gitHistory ? (
            <p className="text-xs text-fg-muted">Checking repository Git log…</p>
          ) : gitError ? (
            <div
              role="alert"
              className="rounded-lg border border-status-danger-edge bg-status-danger-bg p-3 text-xs text-status-danger-fg"
            >
              {gitError}
            </div>
          ) : gitHistory ? (
            <>
              <p className="rounded-lg border border-edge bg-surface-secondary px-3 py-2 text-[11px] leading-4 text-fg-secondary">
                {gitHistory.note}
              </p>

              {!gitHistory.git_available || gitHistory.commits.length === 0 ? (
                <div className="rounded-lg border border-dashed border-edge-strong bg-surface-secondary p-4 text-xs text-fg-muted">
                  No commits recorded for these files.
                </div>
              ) : (
                <ul
                  aria-label="Recent Git commits"
                  className="max-h-[440px] space-y-2 overflow-y-auto pr-0.5"
                >
                  {gitHistory.commits.map((commit) => (
                    <li
                      key={commit.commit_hash}
                      className="rounded-lg border border-edge bg-surface-secondary p-3 text-xs space-y-1.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="rounded border border-edge bg-surface px-1.5 py-0.5 font-mono text-[11px] font-semibold text-fg">
                          {commit.short_hash}
                        </span>
                        <span className="font-mono text-[11px] text-fg-muted">
                          {new Date(commit.committed_at).toLocaleDateString()}
                        </span>
                      </div>
                      <p className="font-medium text-fg break-words">
                        {commit.subject}
                      </p>
                      <p className="text-[11px] text-fg-secondary">
                        Author: {commit.author}
                      </p>
                      {commit.files_touched.length > 0 && (
                        <div className="flex flex-wrap gap-1 pt-0.5">
                          {commit.files_touched.slice(0, 4).map((file) => (
                            <span
                              key={file}
                              className="rounded border border-edge bg-surface px-1.5 py-0.5 font-mono text-[10px] text-fg-secondary"
                            >
                              {file}
                            </span>
                          ))}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </>
          ) : null}
        </section>
      </div>
    </div>
  );
}
