import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { InvestigationReport, InvestigationTests, TestExecution } from "../types/verification";
import { InvestigationReportPanel } from "./InvestigationReportPanel";
import { TestRunnerPanel } from "./TestRunnerPanel";

const MOCK_TESTS_INFO: InvestigationTests = {
  investigation_id: "inv-1",
  available_test_files: ["tests/test_calculator.py"],
  executions: [],
};

const MOCK_EXECUTION: TestExecution = {
  id: "run-1",
  investigation_id: "inv-1",
  patch_id: "patch-1",
  patch_applied_at_run: true,
  command_display: "python -m pytest tests/test_calculator.py",
  selected_tests: ["tests/test_calculator.py"],
  status: "passed",
  verification_status: "verified_fixed",
  exit_code: 0,
  duration_ms: 42.5,
  total_count: 2,
  passed_count: 2,
  failed_count: 0,
  skipped_count: 0,
  error_count: 0,
  stdout: "2 passed in 0.04s",
  stderr: "",
  timed_out: false,
  isolation_note: "Allowlisted subprocess",
  created_at: "2026-12-06T18:30:00Z",
};

const MOCK_REPORT: InvestigationReport = {
  investigation_id: "inv-1",
  project_id: "proj-1",
  title: "Checkout discount bug",
  original_bug_report: "Order total applies discount twice.",
  expected_behavior: "99.0",
  observed_evidence: {
    confirmed_facts: ["Repository has 5 files."],
    observations: [],
  },
  root_cause_hypothesis: "Duplicate apply_percentage_discount call.",
  confidence_and_limitations: {
    confidence_level: "medium",
    confidence_explanation: "AST and tests confirm fix.",
    analysis_mode: "deterministic_limited",
    missing_information: [],
  },
  files_inspected: ["src/checkout/calculator.py"],
  proposed_changes: {
    patch_id: "patch-1",
    status: "approved_applied",
    file_path: "src/checkout/calculator.py",
    explanation: "Removed duplicate discount call.",
  },
  tests_executed: [MOCK_EXECUTION],
  verification_results: {
    verification_status: "verified_fixed",
    hypothesis_verified: true,
    summary: "Approved patch was applied and subsequent pytest execution passed all collected tests.",
    total_test_runs: 1,
  },
  remaining_risks: ["Deterministic mode without LLM semantic review."],
  recommended_next_steps: ["Review git diff and commit."],
  generated_at: "2026-12-06T18:31:00Z",
};

describe("TestRunnerPanel and InvestigationReportPanel", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("discovers tests, triggers pytest execution, and renders execution logs", async () => {
    const onTestsCompleted = vi.fn().mockResolvedValue(undefined);
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => MOCK_EXECUTION,
    } as Response);

    const { rerender } = render(
      <TestRunnerPanel
        investigationId="inv-1"
        testsInfo={MOCK_TESTS_INFO}
        onTestsCompleted={onTestsCompleted}
      />
    );

    const checkbox = screen.getByLabelText("tests/test_calculator.py");
    fireEvent.click(checkbox);
    fireEvent.click(screen.getByRole("button", { name: /Run Selected \(1\)/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/investigations/inv-1/run-tests",
        expect.objectContaining({ method: "POST" })
      );
    });
    expect(onTestsCompleted).toHaveBeenCalledTimes(1);

    rerender(
      <TestRunnerPanel
        investigationId="inv-1"
        testsInfo={{ ...MOCK_TESTS_INFO, executions: [MOCK_EXECUTION] }}
        onTestsCompleted={onTestsCompleted}
      />
    );

    expect(screen.getByText("verified_fixed")).toBeInTheDocument();
    expect(screen.getByText("2 passed")).toBeInTheDocument();
    expect(screen.getByText("2 passed in 0.04s")).toBeInTheDocument();
  });

  it("renders final investigation report sections", () => {
    const onRefresh = vi.fn().mockResolvedValue(undefined);
    render(<InvestigationReportPanel report={MOCK_REPORT} onRefreshReport={onRefresh} />);

    expect(screen.getByText("Final Investigation Report")).toBeInTheDocument();
    expect(screen.getByText("verified_fixed")).toBeInTheDocument();
    expect(screen.getByText(/Approved patch was applied/i)).toBeInTheDocument();
    expect(screen.getByText(/Review git diff and commit\./i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Refresh Report/i }));
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });

  it("renders helpful empty state when final report is not yet loaded", () => {
    const onRefresh = vi.fn().mockResolvedValue(undefined);
    render(<InvestigationReportPanel report={null} onRefreshReport={onRefresh} />);

    expect(
      screen.getByText("Final Investigation Report Unavailable")
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Load Final Report/i }));
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });
});
