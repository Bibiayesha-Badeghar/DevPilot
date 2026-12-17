import { useState } from "react";
import {
  Activity,
  AlertTriangle,
  Bug,
  CheckCircle2,
  Cpu,
  Database,
  FolderKanban,
  FolderSearch,
  RefreshCw,
  ShieldCheck,
  Terminal,
} from "lucide-react";
import { StatusBadge } from "../components/StatusBadge";
import { ThemeSwitcher } from "../components/ThemeSwitcher";
import { InvestigationWorkspace } from "../features/InvestigationWorkspace";
import { ProjectWorkspace } from "../features/ProjectWorkspace";
import { RepositoryExplorer } from "../features/RepositoryExplorer";
import { useHealth } from "../hooks/useHealth";
import { useTheme } from "../hooks/useTheme";

type ActiveView = "projects" | "explorer" | "investigations" | "health";

export function FoundationDashboard() {
  const { health, loading, error, refresh } = useHealth();
  const { preference, resolvedTheme, setThemePreference } = useTheme();
  const [activeView, setActiveView] = useState<ActiveView>("explorer");

  const isHealthy = health?.status === "ok" && health?.database === "connected";

  return (
    <div className="min-h-screen bg-canvas text-fg flex flex-col">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-btn-primary focus:px-3 focus:py-2 focus:text-xs focus:font-semibold focus:text-btn-primary-fg"
      >
        Skip to main content
      </a>

      <header className="border-b border-edge bg-sidebar">
        <div className="mx-auto flex max-w-[1640px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-edge-strong bg-surface-secondary text-fg">
              <Terminal className="h-4 w-4" aria-hidden="true" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-base font-semibold tracking-tight text-fg">
                  DevPilot
                </h1>
                <span className="rounded border border-edge bg-surface-secondary px-2 py-0.5 font-mono text-[11px] font-medium text-fg-secondary">
                  v{health?.version ?? "0.1.0"}
                </span>
              </div>
              <p className="text-xs text-fg-muted">
                Evidence-Driven Autonomous Software Debugging Agent
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3" aria-live="polite">
            <ThemeSwitcher
              preference={preference}
              onChange={setThemePreference}
            />

            {loading ? (
              <StatusBadge tone="neutral">Checking backend…</StatusBadge>
            ) : error ? (
              <StatusBadge tone="error">
                <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                Backend unreachable
              </StatusBadge>
            ) : isHealthy ? (
              <StatusBadge tone="success">
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                Backend connected
              </StatusBadge>
            ) : (
              <StatusBadge tone="warning">
                <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                Backend degraded
              </StatusBadge>
            )}
          </div>
        </div>
      </header>

      <div className="mx-auto grid w-full max-w-[1640px] flex-1 grid-cols-1 gap-5 px-4 py-5 sm:px-6 md:grid-cols-[232px_1fr]">
        <aside aria-label="Workspace navigation" className="space-y-4 md:sticky md:top-5 md:self-start">
          <div className="rounded-xl border border-edge bg-sidebar p-4">
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted">
              Workspace
            </h2>
            <nav className="mt-3 space-y-1">
              <button
                type="button"
                aria-current={activeView === "projects" ? "page" : undefined}
                onClick={() => setActiveView("projects")}
                className={`dp-focus flex w-full items-center justify-between rounded-lg border px-3 py-2 text-sm font-medium transition-colors ${
                  activeView === "projects"
                    ? "border-edge-strong bg-active text-fg"
                    : "border-transparent text-fg-secondary hover:bg-hover hover:text-fg"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <FolderKanban className="h-4 w-4" aria-hidden="true" />
                  Project Workspace
                </span>
              </button>

              <button
                type="button"
                aria-current={activeView === "explorer" ? "page" : undefined}
                onClick={() => setActiveView("explorer")}
                className={`dp-focus flex w-full items-center justify-between rounded-lg border px-3 py-2 text-sm font-medium transition-colors ${
                  activeView === "explorer"
                    ? "border-edge-strong bg-active text-fg"
                    : "border-transparent text-fg-secondary hover:bg-hover hover:text-fg"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <FolderSearch className="h-4 w-4" aria-hidden="true" />
                  Repository Explorer
                </span>
              </button>

              <button
                type="button"
                aria-current={activeView === "investigations" ? "page" : undefined}
                onClick={() => setActiveView("investigations")}
                className={`dp-focus flex w-full items-center justify-between rounded-lg border px-3 py-2 text-sm font-medium transition-colors ${
                  activeView === "investigations"
                    ? "border-edge-strong bg-active text-fg"
                    : "border-transparent text-fg-secondary hover:bg-hover hover:text-fg"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <Bug className="h-4 w-4" aria-hidden="true" />
                  Investigations
                </span>
              </button>

              <button
                type="button"
                aria-current={activeView === "health" ? "page" : undefined}
                onClick={() => setActiveView("health")}
                className={`dp-focus flex w-full items-center justify-between rounded-lg border px-3 py-2 text-sm font-medium transition-colors ${
                  activeView === "health"
                    ? "border-edge-strong bg-active text-fg"
                    : "border-transparent text-fg-secondary hover:bg-hover hover:text-fg"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <Activity className="h-4 w-4" aria-hidden="true" />
                  System Health
                </span>
              </button>
            </nav>

            <div className="mt-5 space-y-1.5 rounded-lg border border-edge bg-surface-secondary p-3 text-[11px]">
              {health && (
                <>
                  <div className="flex items-center justify-between gap-2 text-fg-secondary">
                    <span className="shrink-0">SQLite</span>
                    <span className="min-w-0 truncate font-mono text-status-success-fg">
                      {health.database}
                    </span>
                  </div>
                  <div className="flex items-center justify-between gap-2 text-fg-secondary">
                    <span className="shrink-0">Mode</span>
                    <span
                      title={health.analysis_mode}
                      className="min-w-0 truncate font-mono text-fg"
                    >
                      {health.analysis_mode}
                    </span>
                  </div>
                </>
              )}
              <div className="flex items-center justify-between gap-2 text-fg-secondary">
                <span className="shrink-0">Theme</span>
                <span className="min-w-0 truncate font-mono text-fg">
                  {preference === "system"
                    ? `system (${resolvedTheme})`
                    : resolvedTheme}
                </span>
              </div>
            </div>
          </div>
        </aside>

        <main id="main-content" className="min-w-0 space-y-6">
          {activeView === "projects" ? (
            <ProjectWorkspace
              onOpenExplorer={() => setActiveView("explorer")}
              onStartInvestigation={() => setActiveView("investigations")}
            />
          ) : activeView === "explorer" ? (
            <RepositoryExplorer />
          ) : activeView === "investigations" ? (
            <InvestigationWorkspace
              onNavigateExplorer={() => setActiveView("explorer")}
              llmConfigured={Boolean(health?.llm_configured)}
            />
          ) : (
            <section
              aria-labelledby="health-heading"
              className="rounded-xl border border-edge bg-surface p-6"
            >
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <h2
                    id="health-heading"
                    className="text-lg font-semibold text-fg"
                  >
                    Backend &amp; Database Connection
                  </h2>
                  <p className="mt-1 text-sm text-fg-secondary">
                    Live status reported directly by{" "}
                    <code className="rounded bg-surface-secondary px-1.5 py-0.5 font-mono text-xs text-fg">
                      GET /api/health
                    </code>
                    .
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void refresh()}
                  disabled={loading}
                  className="dp-focus inline-flex items-center gap-2 rounded-lg border border-edge bg-btn-secondary px-3.5 py-2 text-sm font-medium text-btn-secondary-fg transition-colors hover:bg-btn-secondary-hover disabled:cursor-not-allowed disabled:bg-disabled disabled:text-disabled-fg"
                >
                  <RefreshCw
                    className={`h-4 w-4 ${loading ? "animate-spin" : ""}`}
                    aria-hidden="true"
                  />
                  {loading ? "Checking..." : "Refresh Health Check"}
                </button>
              </div>

              {error && (
                <div
                  role="alert"
                  className="mt-5 flex items-start gap-3 rounded-lg border border-status-danger-edge bg-status-danger-bg p-4 text-sm text-status-danger-fg"
                >
                  <AlertTriangle
                    className="mt-0.5 h-4 w-4 shrink-0"
                    aria-hidden="true"
                  />
                  <div>
                    <p className="font-medium">
                      Unable to connect to the FastAPI backend
                    </p>
                    <p className="mt-1 text-xs opacity-90">{error}</p>
                    <p className="mt-2 text-xs text-fg-secondary">
                      Start the backend server on{" "}
                      <code className="font-mono text-fg">
                        http://127.0.0.1:8000
                      </code>{" "}
                      and retry.
                    </p>
                  </div>
                </div>
              )}

              {!error && health && (
                <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                  <div className="rounded-lg border border-edge bg-surface-secondary p-4">
                    <div className="flex items-center gap-2 text-xs font-medium text-fg-secondary">
                      <ShieldCheck className="h-4 w-4 text-fg" aria-hidden="true" />
                      API Service
                    </div>
                    <p className="mt-2 font-mono text-base font-semibold text-fg">
                      {health.status}
                    </p>
                    <p className="mt-1 text-xs text-fg-muted">
                      {health.app_name} v{health.version} ({health.environment})
                    </p>
                  </div>

                  <div className="rounded-lg border border-edge bg-surface-secondary p-4">
                    <div className="flex items-center gap-2 text-xs font-medium text-fg-secondary">
                      <Database
                        className="h-4 w-4 text-status-success-fg"
                        aria-hidden="true"
                      />
                      SQLite Database
                    </div>
                    <p className="mt-2 font-mono text-base font-semibold text-fg">
                      {health.database}
                    </p>
                    <p className="mt-1 text-xs text-fg-muted">
                      Verified via <code className="font-mono">SELECT 1</code>
                    </p>
                  </div>

                  <div className="rounded-lg border border-edge bg-surface-secondary p-4">
                    <div className="flex items-center gap-2 text-xs font-medium text-fg-secondary">
                      <Cpu
                        className="h-4 w-4 text-status-warning-fg"
                        aria-hidden="true"
                      />
                      Analysis Mode
                    </div>
                    <p className="mt-2 font-mono text-base font-semibold text-fg">
                      {health.analysis_mode}
                    </p>
                    <p className="mt-1 text-xs text-fg-muted">
                      {health.llm_configured
                        ? "LLM API key configured"
                        : "No API key set — limited deterministic mode"}
                    </p>
                  </div>
                </div>
              )}

              {health && (
                <p className="mt-4 text-xs text-fg-muted">
                  Last verified:{" "}
                  <span className="font-mono text-fg-secondary">
                    {health.timestamp}
                  </span>
                </p>
              )}
            </section>
          )}
        </main>
      </div>
    </div>
  );
}
