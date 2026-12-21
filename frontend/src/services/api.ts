import type { HealthStatus } from "../types/health";
import type {
  EvidenceRecord,
  Investigation,
  InvestigationCreatePayload,
  InvestigationGitHistory,
  TimelineEvent,
} from "../types/investigation";
import type { ProposedPatch } from "../types/patch";
import type {
  FileExcerpt,
  ProjectSummary,
  RepositorySearchResult,
  RepositoryTree,
} from "../types/project";
import type {
  InvestigationReport,
  InvestigationTests,
  TestExecution,
} from "../types/verification";

const API_BASE = import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") ?? "";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      Accept: "application/json",
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
  });

  if (!response.ok) {
    let detail = `Request failed with HTTP ${response.status}`;
    try {
      const errorPayload = (await response.json()) as { detail?: string };
      if (typeof errorPayload?.detail === "string" && errorPayload.detail.trim()) {
        detail = errorPayload.detail;
      }
    } catch {
      // Fall back to HTTP status error if body is not JSON.
    }
    throw new ApiError(detail, response.status);
  }

  return (await response.json()) as T;
}

export function fetchHealth(signal?: AbortSignal): Promise<HealthStatus> {
  return requestJson<HealthStatus>("/api/health", { method: "GET", signal });
}

export function listProjects(signal?: AbortSignal): Promise<ProjectSummary[]> {
  return requestJson<ProjectSummary[]>("/api/projects", { method: "GET", signal });
}

export function registerProject(
  repoPath: string,
  name?: string
): Promise<ProjectSummary> {
  return requestJson<ProjectSummary>("/api/projects", {
    method: "POST",
    body: JSON.stringify({
      repo_path: repoPath,
      name: name?.trim() ? name.trim() : null,
    }),
  });
}

export function getProjectOverview(
  projectId: string,
  signal?: AbortSignal
): Promise<ProjectSummary> {
  return requestJson<ProjectSummary>(
    `/api/projects/${encodeURIComponent(projectId)}`,
    { method: "GET", signal }
  );
}

export function getProjectFiles(
  projectId: string,
  signal?: AbortSignal
): Promise<RepositoryTree> {
  return requestJson<RepositoryTree>(
    `/api/projects/${encodeURIComponent(projectId)}/files`,
    { method: "GET", signal }
  );
}

export function searchProjectCode(
  projectId: string,
  query: string,
  options?: { limit?: number; caseSensitive?: boolean; signal?: AbortSignal }
): Promise<RepositorySearchResult> {
  const params = new URLSearchParams({
    q: query,
    limit: String(options?.limit ?? 50),
    case_sensitive: String(options?.caseSensitive ?? false),
  });
  return requestJson<RepositorySearchResult>(
    `/api/projects/${encodeURIComponent(projectId)}/search?${params.toString()}`,
    { method: "GET", signal: options?.signal }
  );
}

export function readProjectFile(
  projectId: string,
  filePath: string,
  signal?: AbortSignal
): Promise<FileExcerpt> {
  const params = new URLSearchParams({ path: filePath });
  return requestJson<FileExcerpt>(
    `/api/projects/${encodeURIComponent(projectId)}/file?${params.toString()}`,
    { method: "GET", signal }
  );
}

export function createInvestigation(
  payload: InvestigationCreatePayload
): Promise<Investigation> {
  return requestJson<Investigation>("/api/investigations", {
    method: "POST",
    body: JSON.stringify({
      project_id: payload.project_id,
      bug_report: payload.bug_report,
      title: payload.title?.trim() ? payload.title.trim() : null,
      expected_behavior: payload.expected_behavior?.trim()
        ? payload.expected_behavior.trim()
        : null,
    }),
  });
}

export function listInvestigations(
  projectId?: string,
  signal?: AbortSignal
): Promise<Investigation[]> {
  const query = projectId
    ? `?project_id=${encodeURIComponent(projectId)}`
    : "";
  return requestJson<Investigation[]>(`/api/investigations${query}`, {
    method: "GET",
    signal,
  });
}

export function getInvestigation(
  investigationId: string,
  signal?: AbortSignal
): Promise<Investigation> {
  return requestJson<Investigation>(
    `/api/investigations/${encodeURIComponent(investigationId)}`,
    { method: "GET", signal }
  );
}

export function getInvestigationTimeline(
  investigationId: string,
  signal?: AbortSignal
): Promise<TimelineEvent[]> {
  return requestJson<TimelineEvent[]>(
    `/api/investigations/${encodeURIComponent(investigationId)}/timeline`,
    { method: "GET", signal }
  );
}

export function getInvestigationEvidence(
  investigationId: string,
  signal?: AbortSignal
): Promise<EvidenceRecord[]> {
  return requestJson<EvidenceRecord[]>(
    `/api/investigations/${encodeURIComponent(investigationId)}/evidence`,
    { method: "GET", signal }
  );
}

export function getInvestigationGitHistory(
  investigationId: string,
  signal?: AbortSignal
): Promise<InvestigationGitHistory> {
  return requestJson<InvestigationGitHistory>(
    `/api/investigations/${encodeURIComponent(investigationId)}/git-history`,
    { method: "GET", signal }
  );
}

export async function getInvestigationPatch(
  investigationId: string,
  signal?: AbortSignal
): Promise<ProposedPatch | null> {
  try {
    return await requestJson<ProposedPatch>(
      `/api/investigations/${encodeURIComponent(investigationId)}/patch`,
      { method: "GET", signal }
    );
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) {
      return null;
    }
    throw err;
  }
}

export function generateInvestigationPatch(
  investigationId: string
): Promise<ProposedPatch> {
  return requestJson<ProposedPatch>(
    `/api/investigations/${encodeURIComponent(investigationId)}/patch/generate`,
    { method: "POST" }
  );
}

export function approveInvestigationPatch(
  investigationId: string,
  note?: string
): Promise<ProposedPatch> {
  return requestJson<ProposedPatch>(
    `/api/investigations/${encodeURIComponent(investigationId)}/approve`,
    {
      method: "POST",
      body: JSON.stringify({ note: note?.trim() ? note.trim() : null }),
    }
  );
}

export function rejectInvestigationPatch(
  investigationId: string,
  note?: string
): Promise<ProposedPatch> {
  return requestJson<ProposedPatch>(
    `/api/investigations/${encodeURIComponent(investigationId)}/reject`,
    {
      method: "POST",
      body: JSON.stringify({ note: note?.trim() ? note.trim() : null }),
    }
  );
}

export function rollbackInvestigationPatch(
  investigationId: string,
  note?: string
): Promise<ProposedPatch> {
  return requestJson<ProposedPatch>(
    `/api/investigations/${encodeURIComponent(investigationId)}/rollback`,
    {
      method: "POST",
      body: JSON.stringify({ note: note?.trim() ? note.trim() : null }),
    }
  );
}

export function getInvestigationTests(
  investigationId: string,
  signal?: AbortSignal
): Promise<InvestigationTests> {
  return requestJson<InvestigationTests>(
    `/api/investigations/${encodeURIComponent(investigationId)}/tests`,
    { method: "GET", signal }
  );
}

export function runInvestigationTests(
  investigationId: string,
  testPaths: string[] = []
): Promise<TestExecution> {
  return requestJson<TestExecution>(
    `/api/investigations/${encodeURIComponent(investigationId)}/run-tests`,
    {
      method: "POST",
      body: JSON.stringify({ test_paths: testPaths }),
    }
  );
}

export function getInvestigationReport(
  investigationId: string,
  signal?: AbortSignal
): Promise<InvestigationReport> {
  return requestJson<InvestigationReport>(
    `/api/investigations/${encodeURIComponent(investigationId)}/report`,
    { method: "GET", signal }
  );
}
