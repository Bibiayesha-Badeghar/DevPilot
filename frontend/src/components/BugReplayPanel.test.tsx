import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { BugReplayPanel } from "./BugReplayPanel";

const MOCK_INVESTIGATION = {
  id: "inv-1",
  project_id: "proj-1",
  title: "Duplicate discount in calculate_order_total",
  bug_report: "calculate_order_total returns 89.1 instead of 99.0",
  expected_behavior: "99.0",
  status: "completed" as const,
  current_step: "Complete",
  progress_percent: 100,
  analysis_mode: "deterministic_limited",
  llm_provider: "deterministic",
  llm_model: "rule-based-ast-v1",
  keywords: ["calculate_order_total"],
  confirmed_facts: ["5 inspectable files"],
  hypothesis: "apply_percentage_discount is called twice.",
  hypothesis_verified: true,
  confidence_level: "medium" as const,
  confidence_explanation: "Verified via pytest",
  missing_information: [],
  relevant_files: ["src/checkout/calculator.py"],
  error_message: null,
  created_at: "2026-12-17T10:00:00Z",
  updated_at: "2026-12-17T10:01:00Z",
  completed_at: "2026-12-17T10:01:00Z",
};

const MOCK_TIMELINE = [
  {
    id: "evt-1",
    investigation_id: "inv-1",
    sequence_number: 1,
    event_type: "investigation_created",
    status: "completed" as const,
    description: "Investigation queued.",
    file_path: null,
    details: {},
    created_at: "2026-12-17T10:00:00Z",
  },
  {
    id: "evt-2",
    investigation_id: "inv-1",
    sequence_number: 2,
    event_type: "execution_path_traced",
    status: "completed" as const,
    description: "Traced AST call graph.",
    file_path: "src/checkout/calculator.py",
    details: { direct_calls: 2 },
    created_at: "2026-12-17T10:00:05Z",
  },
  {
    id: "evt-3",
    investigation_id: "inv-1",
    sequence_number: 3,
    event_type: "verification_recorded",
    status: "completed" as const,
    description: "Verified fix with pytest.",
    file_path: "tests/test_calculator.py",
    details: { passed: 4 },
    created_at: "2026-12-17T10:01:00Z",
  },
];

describe("BugReplayPanel", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("steps forward and rewinds through recorded timeline frames and displays Git history", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/investigations/inv-1/git-history")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            investigation_id: "inv-1",
            git_available: true,
            files_queried: ["src/checkout/calculator.py"],
            commits: [
              {
                commit_hash: "abc123456789",
                short_hash: "abc1234",
                author: "Developer",
                committed_at: "2026-12-16T12:00:00Z",
                subject: "feat: apply tax and discount",
                files_touched: ["src/checkout/calculator.py"],
              },
            ],
            note: "Read-only commit log touching localized files.",
          }),
        } as Response;
      }
      throw new Error(`Unexpected URL ${url}`);
    });

    render(
      <BugReplayPanel
        investigation={MOCK_INVESTIGATION}
        timeline={MOCK_TIMELINE}
        patch={null}
        testsInfo={null}
      />
    );

    await waitFor(() => {
      expect(screen.getByText("abc1234")).toBeInTheDocument();
    });
    expect(screen.getByText("feat: apply tax and discount")).toBeInTheDocument();
    expect(screen.getByText(/Frame #1: investigation_created/i)).toBeInTheDocument();
    expect(screen.getByText("Step 1 / 3")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Next timeline step/i }));
    expect(screen.getByText(/Frame #2: execution_path_traced/i)).toBeInTheDocument();
    expect(screen.getByText("Step 2 / 3")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Next timeline step/i }));
    expect(screen.getByText(/Frame #3: verification_recorded/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Rewind to first step/i }));
    expect(screen.getByText(/Frame #1: investigation_created/i)).toBeInTheDocument();
    expect(screen.getByText("Step 1 / 3")).toBeInTheDocument();
  });

  it("handles non-Git repositories cleanly", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({
        investigation_id: "inv-1",
        git_available: false,
        files_queried: ["src/checkout/calculator.py"],
        commits: [],
        note: "Registered repository directory does not contain Git commit history.",
      }),
    } as Response);

    render(
      <BugReplayPanel
        investigation={MOCK_INVESTIGATION}
        timeline={MOCK_TIMELINE}
        patch={null}
        testsInfo={null}
      />
    );

    await waitFor(() => {
      expect(
        screen.getByText(/does not contain Git commit history/i)
      ).toBeInTheDocument();
    });
  });
});
