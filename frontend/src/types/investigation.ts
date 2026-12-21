import type { SnippetLine } from "./project";

export type InvestigationStatus = "pending" | "running" | "completed" | "failed";
export type TimelineStatus = "completed" | "failed" | "running" | "pending";
export type ConfidenceLevel = "insufficient" | "low" | "medium" | "high";

export interface Investigation {
  id: string;
  project_id: string;
  title: string;
  bug_report: string;
  expected_behavior: string | null;
  status: InvestigationStatus;
  current_step: string;
  progress_percent: number;
  analysis_mode: string;
  llm_provider: string | null;
  llm_model: string | null;
  keywords: string[];
  confirmed_facts: string[];
  hypothesis: string | null;
  hypothesis_verified: boolean;
  confidence_level: ConfidenceLevel;
  confidence_explanation: string;
  missing_information: string[];
  relevant_files: string[];
  error_message: string | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface TimelineEvent {
  id: string;
  investigation_id: string;
  sequence_number: number;
  event_type: string;
  status: TimelineStatus;
  description: string;
  file_path: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface EvidenceRecord {
  id: string;
  investigation_id: string;
  epistemic_category: "confirmed_fact" | "observed_evidence";
  source_tool: string;
  title: string;
  summary: string;
  file_path: string | null;
  line_start: number | null;
  line_end: number | null;
  snippet: SnippetLine[];
  relevance_score: number;
  created_at: string;
}

export interface InvestigationCreatePayload {
  project_id: string;
  bug_report: string;
  title?: string;
  expected_behavior?: string;
}

export interface GitCommitRecord {
  commit_hash: string;
  short_hash: string;
  author: string;
  committed_at: string;
  subject: string;
  files_touched: string[];
}

export interface InvestigationGitHistory {
  investigation_id: string;
  git_available: boolean;
  files_queried: string[];
  commits: GitCommitRecord[];
  note: string;
}
