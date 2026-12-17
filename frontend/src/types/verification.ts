export type TestRunStatus =
  | "passed"
  | "failed"
  | "timed_out"
  | "error"
  | "no_tests_collected";

export type VerificationStatus =
  | "unverified"
  | "failure_reproduced"
  | "verified_fixed"
  | "fix_failed";

export interface TestExecution {
  id: string;
  investigation_id: string;
  patch_id: string | null;
  patch_applied_at_run: boolean;
  command_display: string;
  selected_tests: string[];
  status: TestRunStatus;
  verification_status: VerificationStatus;
  exit_code: number | null;
  duration_ms: number;
  total_count: number;
  passed_count: number;
  failed_count: number;
  skipped_count: number;
  error_count: number;
  stdout: string;
  stderr: string;
  timed_out: boolean;
  isolation_note: string;
  created_at: string;
}

export interface InvestigationTests {
  investigation_id: string;
  available_test_files: string[];
  executions: TestExecution[];
}

export interface InvestigationReport {
  investigation_id: string;
  project_id: string;
  title: string;
  original_bug_report: string;
  expected_behavior: string | null;
  observed_evidence: {
    confirmed_facts: string[];
    observations: Array<{
      title: string;
      source_tool: string;
      file_path: string | null;
      line_start: number | null;
      line_end: number | null;
      summary: string;
    }>;
  };
  root_cause_hypothesis: string | null;
  confidence_and_limitations: {
    confidence_level: string;
    confidence_explanation: string;
    analysis_mode: string;
    llm_provider?: string | null;
    llm_model?: string | null;
    missing_information: string[];
  };
  files_inspected: string[];
  proposed_changes: {
    patch_id?: string;
    status: string;
    file_path?: string | null;
    generation_mode?: string;
    explanation: string;
    unified_diff?: string;
  };
  tests_executed: TestExecution[];
  verification_results: {
    verification_status: VerificationStatus;
    hypothesis_verified: boolean;
    summary: string;
    total_test_runs: number;
  };
  remaining_risks: string[];
  recommended_next_steps: string[];
  generated_at: string;
}
