import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ProposedPatch } from "../types/patch";
import { PatchReviewPanel } from "./PatchReviewPanel";

const BASE_PATCH: ProposedPatch = {
  id: "patch-1",
  investigation_id: "inv-1",
  status: "pending_approval",
  file_path: "src/calculator.py",
  original_code: "a = 1\nb = 2\n",
  proposed_code: "a = 1\n",
  unified_diff: "--- a/src/calculator.py\n+++ b/src/calculator.py\n@@ -1,2 +1,1 @@\n a = 1\n-b = 2\n",
  original_sha256: "abc123",
  explanation: "Removed redundant assignment.",
  supporting_evidence: ["AST observed duplicate call"],
  potential_risks: ["Tests not executed yet"],
  generation_mode: "deterministic_ast",
  decision_note: null,
  backup_available: false,
  created_at: "2026-12-06T18:00:00Z",
  updated_at: "2026-12-06T18:00:00Z",
  applied_at: null,
  rolled_back_at: null,
};

describe("PatchReviewPanel", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders unified diff, toggles split view, and approves then rolls back patch", async () => {
    const onUpdated = vi.fn().mockResolvedValue(undefined);
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/approve")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ ...BASE_PATCH, status: "approved_applied", backup_available: true }),
        } as Response;
      }
      if (url.endsWith("/rollback")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ ...BASE_PATCH, status: "rolled_back", backup_available: true }),
        } as Response;
      }
      throw new Error(`Unexpected URL ${url}`);
    });

    const { rerender } = render(
      <PatchReviewPanel
        investigationId="inv-1"
        investigationStatus="completed"
        patch={BASE_PATCH}
        onPatchUpdated={onUpdated}
      />
    );

    expect(screen.getByText("pending_approval")).toBeInTheDocument();
    expect(screen.getByText("Removed redundant assignment.")).toBeInTheDocument();
    expect(screen.getByText("-b = 2")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Original \/ Proposed/i }));
    expect(screen.getByText("Original Code")).toBeInTheDocument();
    expect(screen.getByText("Proposed Code")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Approve & Apply Patch/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/investigations/inv-1/approve",
        expect.objectContaining({ method: "POST" })
      );
    });
    expect(onUpdated).toHaveBeenCalledTimes(1);

    rerender(
      <PatchReviewPanel
        investigationId="inv-1"
        investigationStatus="completed"
        patch={{ ...BASE_PATCH, status: "approved_applied", backup_available: true }}
        onPatchUpdated={onUpdated}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: /Rollback Patch/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/investigations/inv-1/rollback",
        expect.objectContaining({ method: "POST" })
      );
    });
  });

  it("rejects patch and displays backend error alerts", async () => {
    const onUpdated = vi.fn().mockResolvedValue(undefined);
    vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: false,
      status: 409,
      json: async () => ({ detail: "Target file changed on disk since patch generation." }),
    } as Response);

    render(
      <PatchReviewPanel
        investigationId="inv-1"
        investigationStatus="completed"
        patch={BASE_PATCH}
        onPatchUpdated={onUpdated}
      />
    );

    fireEvent.change(screen.getByLabelText(/Patch decision note/i), {
      target: { value: "Rejecting due to stale file" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Reject Patch/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        "Target file changed on disk since patch generation."
      );
    });
  });
});
