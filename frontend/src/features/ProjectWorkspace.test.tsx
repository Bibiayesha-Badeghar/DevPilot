import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProjectWorkspace } from "./ProjectWorkspace";

describe("ProjectWorkspace", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders registered projects and recent investigations with working navigation", async () => {
    const onOpenExplorer = vi.fn();
    const onStartInvestigation = vi.fn();

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/projects")) {
        return {
          ok: true,
          status: 200,
          json: async () => [
            {
              id: "proj-1",
              name: "checkout_service",
              repo_path: "D:\\sample\\checkout_service",
              detected_languages: [{ language: "Python", file_count: 4 }],
              important_files: ["README.md"],
              file_count: 5,
              read_only: true,
              inspection_note: "Read-only",
              created_at: "2026-12-06T00:00:00Z",
              updated_at: "2026-12-06T00:00:00Z",
            },
          ],
        } as Response;
      }
      if (url.includes("/api/investigations")) {
        return {
          ok: true,
          status: 200,
          json: async () => [
            {
              id: "inv-1",
              project_id: "proj-1",
              title: "Duplicate discount bug",
              bug_report: "Returns 89.1 instead of 99.0",
              expected_behavior: "99.0",
              status: "completed",
              current_step: "Complete",
              progress_percent: 100,
              analysis_mode: "deterministic_limited",
              llm_provider: "deterministic",
              llm_model: "rule-based-ast-v1",
              keywords: ["discount"],
              confirmed_facts: [],
              hypothesis: "Duplicate call",
              hypothesis_verified: true,
              confidence_level: "medium",
              confidence_explanation: "AST + pytest",
              missing_information: [],
              relevant_files: ["src/checkout/calculator.py"],
              error_message: null,
              created_at: "2026-12-06T01:00:00Z",
              updated_at: "2026-12-06T01:01:00Z",
              completed_at: "2026-12-06T01:01:00Z",
            },
          ],
        } as Response;
      }
      throw new Error(`Unexpected URL ${url}`);
    });

    render(
      <ProjectWorkspace
        onOpenExplorer={onOpenExplorer}
        onStartInvestigation={onStartInvestigation}
      />
    );

    await waitFor(() => {
      expect(screen.getByText("Duplicate discount bug")).toBeInTheDocument();
    });
    expect(screen.getByText("Python (4)")).toBeInTheDocument();
    expect(screen.getByText("Verified")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Repository Explorer/i }));
    expect(onOpenExplorer).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: /Investigations/i }));
    expect(onStartInvestigation).toHaveBeenCalledTimes(1);
  });
});
