import { useCallback, useEffect, useState } from "react";
import {
  ArrowRight,
  Bug,
  CheckCircle2,
  Clock,
  FolderGit2,
  FolderSearch,
  RefreshCw,
} from "lucide-react";
import { StatusBadge } from "../components/StatusBadge";
import { listInvestigations, listProjects } from "../services/api";
import type { Investigation } from "../types/investigation";
import type { ProjectSummary } from "../types/project";

interface ProjectWorkspaceProps {
  onOpenExplorer: () => void;
  onStartInvestigation: () => void;
}

export function ProjectWorkspace({
  onOpenExplorer,
  onStartInvestigation,
}: ProjectWorkspaceProps) {
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [investigations, setInvestigations] = useState<Investigation[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const loadWorkspace = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const [projectRows, invRows] = await Promise.all([
        listProjects(signal),
        listInvestigations(undefined, signal),
      ]);
      setProjects(projectRows);
      setInvestigations(invRows);
      setSelectedProjectId((current) => {
        if (current && projectRows.some((p) => p.id === current)) {
          return current;
        }
        return projectRows[0]?.id ?? null;
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }
      setError(
        err instanceof Error ? err.message : "Unable to load workspace data."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadWorkspace(controller.signal);
    return () => controller.abort();
  }, [loadWorkspace]);

  const activeProject =
    projects.find((item) => item.id === selectedProjectId) ?? null;
  const projectInvestigations = activeProject
    ? investigations.filter((inv) => inv.project_id === activeProject.id)
    : [];

  return (
    <div className="space-y-6">
      <section
        aria-labelledby="workspace-overview-heading"
        className="rounded-xl border border-edge bg-surface p-5"
      >
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2
              id="workspace-overview-heading"
              className="text-lg font-semibold text-fg"
            >
              Project Workspace
            </h2>
            <p className="mt-1 text-xs text-fg-secondary">
              Select a registered local repository to review its language profile and recent investigations.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void loadWorkspace()}
              disabled={loading}
              className="dp-focus inline-flex items-center gap-1.5 rounded-lg border border-edge bg-btn-secondary px-3 py-1.5 text-xs font-medium text-btn-secondary-fg transition-colors hover:bg-btn-secondary-hover disabled:cursor-not-allowed disabled:bg-disabled disabled:text-disabled-fg"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
                aria-hidden="true"
              />
              Refresh
            </button>
            <button
              type="button"
              onClick={onOpenExplorer}
              className="dp-focus inline-flex items-center gap-1.5 rounded-lg border border-edge bg-btn-secondary px-3 py-1.5 text-xs font-medium text-btn-secondary-fg transition-colors hover:bg-btn-secondary-hover"
            >
              <FolderSearch className="h-3.5 w-3.5 text-fg-secondary" aria-hidden="true" />
              Repository Explorer
            </button>
            <button
              type="button"
              onClick={onStartInvestigation}
              className="dp-focus inline-flex items-center gap-1.5 rounded-lg bg-btn-primary px-3.5 py-1.5 text-xs font-semibold text-btn-primary-fg transition-colors hover:bg-btn-primary-hover"
            >
              <Bug className="h-3.5 w-3.5" aria-hidden="true" />
              Investigations
            </button>
          </div>
        </div>

        {error && (
          <div
            role="alert"
            className="mt-4 rounded-lg border border-status-danger-edge bg-status-danger-bg p-3 text-xs text-status-danger-fg"
          >
            {error}
          </div>
        )}

        {loading && projects.length === 0 ? (
          <p className="mt-4 text-xs text-fg-muted">Loading registered projects…</p>
        ) : projects.length === 0 ? (
          <div className="mt-5 rounded-lg border border-dashed border-edge-strong bg-surface-secondary p-6 text-center text-xs text-fg-secondary">
            <p className="font-medium text-fg">No debugging projects registered yet.</p>
            <p className="mt-1 text-fg-muted">
              Register a local repository directory in Repository Explorer to start inspecting code and investigating bugs.
            </p>
            <button
              type="button"
              onClick={onOpenExplorer}
              className="dp-focus mt-4 inline-flex items-center gap-1.5 rounded-lg bg-btn-primary px-4 py-2 text-xs font-semibold text-btn-primary-fg transition-colors hover:bg-btn-primary-hover"
            >
              Register Local Repository
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        ) : (
          <div className="mt-4 grid grid-cols-1 gap-5 lg:grid-cols-[260px_1fr]">
            <ul aria-label="Registered projects" className="max-h-[480px] space-y-2 overflow-y-auto pr-1">
              {projects.map((project) => {
                const isSelected = project.id === activeProject?.id;
                return (
                  <li key={project.id}>
                    <button
                      type="button"
                      onClick={() => setSelectedProjectId(project.id)}
                      className={`dp-focus w-full rounded-lg border p-3 text-left transition-colors ${
                        isSelected
                          ? "border-edge-strong bg-active"
                          : "border-edge bg-surface-secondary hover:bg-hover"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="flex items-center gap-2 truncate text-xs font-semibold text-fg">
                          <FolderGit2
                            className="h-3.5 w-3.5 shrink-0 text-fg-secondary"
                            aria-hidden="true"
                          />
                          <span className="truncate">{project.name}</span>
                        </span>
                        <span className="shrink-0 font-mono text-[11px] text-fg-muted">
                          {project.file_count} files
                        </span>
                      </div>
                      <p className="mt-1 truncate font-mono text-[11px] text-fg-muted">
                        {project.repo_path}
                      </p>
                    </button>
                  </li>
                );
              })}
            </ul>

            {activeProject && (
              <div className="space-y-4 rounded-lg border border-edge bg-surface-secondary p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h3 className="text-base font-semibold text-fg">
                      {activeProject.name}
                    </h3>
                    <p className="mt-0.5 truncate font-mono text-xs text-fg-muted">
                      {activeProject.repo_path}
                    </p>
                  </div>
                  <StatusBadge tone="neutral">
                    {activeProject.file_count} inspectable files
                  </StatusBadge>
                </div>

                <div>
                  <h4 className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted">
                    Supported &amp; Detected Languages
                  </h4>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {activeProject.detected_languages.length === 0 ? (
                      <span className="text-xs text-fg-muted">None detected</span>
                    ) : (
                      activeProject.detected_languages.map((lang) => (
                        <span
                          key={lang.language}
                          className="rounded-md border border-edge bg-surface px-2.5 py-1 text-xs text-fg-secondary"
                        >
                          {lang.language} ({lang.file_count})
                        </span>
                      ))
                    )}
                  </div>
                </div>

                <div>
                  <h4 className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted">
                    Recent Investigations ({projectInvestigations.length})
                  </h4>
                  {projectInvestigations.length === 0 ? (
                    <p className="mt-2 text-xs text-fg-muted">
                      No investigations recorded for this project yet.
                    </p>
                  ) : (
                    <ul className="mt-2 space-y-2">
                      {projectInvestigations.slice(0, 5).map((inv) => (
                        <li
                          key={inv.id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-edge bg-surface px-3 py-2 text-xs"
                        >
                          <div className="min-w-0 flex-1">
                            <p className="truncate font-medium text-fg">
                              {inv.title}
                            </p>
                            <p className="mt-0.5 flex items-center gap-1.5 text-[11px] text-fg-muted">
                              <Clock className="h-3 w-3" aria-hidden="true" />
                              {new Date(inv.created_at).toLocaleString()}
                            </p>
                          </div>
                          <div className="flex items-center gap-2">
                            {inv.hypothesis_verified && (
                              <StatusBadge tone="success">
                                <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                                Verified
                              </StatusBadge>
                            )}
                            <StatusBadge
                              tone={
                                inv.status === "completed"
                                  ? "success"
                                  : inv.status === "failed"
                                    ? "error"
                                    : "warning"
                              }
                            >
                              {inv.status}
                            </StatusBadge>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
