import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InvestigationWorkspace } from "./InvestigationWorkspace";

const MOCK_PROJECT = {
  id: "proj-1",
  name: "checkout_service",
  repo_path: "D:\\sample\\checkout_service",
  detected_languages: [{ language: "Python", file_count: 4 }],
  important_files: ["README.md"],
  file_count: 5,
  read_only: true,
  inspection_note: "Read-only inspection",
  created_at: "2026-12-06T00:00:00Z",
  updated_at: "2026-12-06T00:00:00Z",
};

const MOCK_INVESTIGATION = {
  id: "inv-1",
  project_id: "proj-1",
  title: "calculate_order_total applies discount twice",
  bug_report: "calculate_order_total returns 89.1 instead of 99.0 for 10% discount.",
  expected_behavior: "Expected 99.0 for subtotal 100 with 10% discount and 10% tax.",
  status: "completed" as const,
  current_step: "Investigation complete (deterministic limited mode)",
  progress_percent: 100,
  analysis_mode: "deterministic_limited",
  llm_provider: "deterministic",
  llm_model: "rule-based-ast-v1",
  keywords: ["calculate_order_total", "discount"],
  confirmed_facts: ["Repository contains 5 inspectable files."],
  hypothesis:
    "Unverified hypothesis (Deterministic Limited Mode): In src/checkout/calculator.py, function `calculate_order_total` invokes `apply_percentage_discount` 2 times.",
  hypothesis_verified: false,
  confidence_level: "medium" as const,
  confidence_explanation: "Matched symbol and repeated call in AST.",
  missing_information: ["Tests have not been executed yet."],
  relevant_files: ["src/checkout/calculator.py"],
  error_message: null,
  created_at: "2026-12-06T12:00:00Z",
  updated_at: "2026-12-06T12:00:02Z",
  completed_at: "2026-12-06T12:00:02Z",
};

const MOCK_TIMELINE = [
  {
    id: "evt-1",
    investigation_id: "inv-1",
    sequence_number: 1,
    event_type: "investigation_created",
    status: "completed" as const,
    description: "Investigation created and queued for execution.",
    file_path: null,
    details: { project_id: "proj-1" },
    created_at: "2026-12-06T12:00:00Z",
  },
  {
    id: "evt-2",
    investigation_id: "inv-1",
    sequence_number: 2,
    event_type: "execution_path_traced",
    status: "completed" as const,
    description: "Traced static AST function call relationships.",
    file_path: "src/checkout/calculator.py",
    details: {
      repeated_calls: [{ callee: "apply_percentage_discount", count: 2 }],
      direct_calls: [
        "src/checkout/calculator.py:calculate_order_total -> src/checkout/pricing.py:apply_percentage_discount (L11)",
      ],
      inferred_relationships: [
        "templates/result.html:js_fetch (L174) -> app.py:feedback (L323)",
      ],
      workflow_map: {
        feedback_to_training_link: {
          connected: true,
          explanation: "Static code evidence connects feedback store to training.",
        },
      },
    },
    created_at: "2026-12-06T12:00:01Z",
  },
  {
    id: "evt-3",
    investigation_id: "inv-1",
    sequence_number: 3,
    event_type: "relevant_files_identified",
    status: "completed" as const,
    description: "Ranked 1 candidate file.",
    file_path: "src/checkout/calculator.py",
    details: {
      ranked_candidates: [
        {
          file_path: "src/checkout/calculator.py",
          score: 8.5,
          file_role: "implementation",
          architectural_role: "service",
          selection_reason: "Implementation (service): matched identifier(s) calculate_order_total",
        },
      ],
    },
    created_at: "2026-12-06T12:00:01Z",
  },
  {
    id: "evt-4",
    investigation_id: "inv-1",
    sequence_number: 4,
    event_type: "coverage_reviewed",
    status: "completed" as const,
    description: "Coverage review complete.",
    file_path: null,
    details: {
      inspected_files: ["src/checkout/calculator.py"],
      uninspected_candidates: [],
      missing_layers: ["tests not yet executed"],
      limits_reached: [],
    },
    created_at: "2026-12-06T12:00:02Z",
  },
];

const MOCK_EVIDENCE = [
  {
    id: "ev-1",
    investigation_id: "inv-1",
    epistemic_category: "observed_evidence" as const,
    source_tool: "inspect_code",
    title: "Repeated call to `apply_percentage_discount`",
    summary: "Static AST observed apply_percentage_discount invoked 2 times.",
    file_path: "src/checkout/calculator.py",
    line_start: 11,
    line_end: 13,
    snippet: [
      { line_number: 11, content: "    discounted = apply_percentage_discount(subtotal, discount_rate)", is_match: false },
      { line_number: 13, content: "    discounted_again = apply_percentage_discount(discounted, discount_rate)", is_match: false },
    ],
    relevance_score: 8.0,
    created_at: "2026-12-06T12:00:01Z",
  },
];

describe("InvestigationWorkspace", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows empty guidance when no repositories are registered", async () => {
    const onNavigate = vi.fn();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/projects") || url.includes("/api/investigations")) {
        return { ok: true, status: 200, json: async () => [] } as Response;
      }
      throw new Error(`Unexpected URL ${url}`);
    });

    render(<InvestigationWorkspace onNavigateExplorer={onNavigate} />);

    await waitFor(() => {
      expect(screen.getByText(/No repositories are registered yet/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Go to Repository Explorer/i }));
    expect(onNavigate).toHaveBeenCalledTimes(1);
  });

  it("submits a bug report, displays live investigation evidence, and expands timeline details", async () => {
    let created = false;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/projects")) {
        return { ok: true, status: 200, json: async () => [MOCK_PROJECT] } as Response;
      }
      if (url.endsWith("/api/investigations") && (!init?.method || init.method === "GET")) {
        return {
          ok: true,
          status: 200,
          json: async () => (created ? [MOCK_INVESTIGATION] : []),
        } as Response;
      }
      if (url.endsWith("/api/investigations") && init?.method === "POST") {
        created = true;
        return { ok: true, status: 201, json: async () => MOCK_INVESTIGATION } as Response;
      }
      if (url.endsWith("/api/investigations/inv-1")) {
        return { ok: true, status: 200, json: async () => MOCK_INVESTIGATION } as Response;
      }
      if (url.endsWith("/api/investigations/inv-1/timeline")) {
        return { ok: true, status: 200, json: async () => MOCK_TIMELINE } as Response;
      }
      if (url.endsWith("/api/investigations/inv-1/evidence")) {
        return { ok: true, status: 200, json: async () => MOCK_EVIDENCE } as Response;
      }
      throw new Error(`Unexpected URL ${url}`);
    });

    render(<InvestigationWorkspace />);

    await waitFor(() => {
      expect(screen.getByLabelText(/Target Repository/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Bug Report/i), {
      target: { value: "calculate_order_total applies discount twice." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Start Investigation/i }));

    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: /calculate_order_total applies discount twice/i })
      ).toBeInTheDocument();
    });

    // Epistemic sections visible
    expect(screen.getByText(/Confidence: medium/i)).toBeInTheDocument();
    expect(screen.getByText("Unverified")).toBeInTheDocument();
    expect(screen.getByText(/Candidate Selection & Inspection Status/i)).toBeInTheDocument();
    expect(screen.getByText("Inspected")).toBeInTheDocument();
    expect(screen.getByText(/Workflow & Relationship Breakdown/i)).toBeInTheDocument();
    expect(screen.getByText(/Coverage & Unresolved Investigation Paths/i)).toBeInTheDocument();
    expect(screen.getByText("Feedback Link: true")).toBeInTheDocument();
    expect(screen.getByText(/Repository contains 5 inspectable files\./i)).toBeInTheDocument();
    expect(screen.getByText(/Tests have not been executed yet\./i)).toBeInTheDocument();

    // Expand second timeline event to inspect details payload
    const timelineButtons = screen.getAllByRole("button", { name: /execution_path_traced/i });
    fireEvent.click(timelineButtons[0]);
    expect(screen.getByText(/Event ID: evt-2/i)).toBeInTheDocument();
    expect(screen.getByText(/"callee": "apply_percentage_discount"/i)).toBeInTheDocument();
  });

  it("displays LLM Assisted Mode status when an LLM provider is configured", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/projects")) {
        return { ok: true, status: 200, json: async () => [MOCK_PROJECT] } as Response;
      }
      if (url.includes("/api/investigations")) {
        return {
          ok: true,
          status: 200,
          json: async () => [
            {
              ...MOCK_INVESTIGATION,
              analysis_mode: "llm_assisted",
              llm_provider: "gemini",
              llm_model: "gemini-2.5-flash",
            },
          ],
        } as Response;
      }
      throw new Error(`Unexpected URL ${url}`);
    });

    render(<InvestigationWorkspace llmConfigured={true} />);

    await waitFor(() => {
      expect(screen.getByText("LLM Assisted Mode Active")).toBeInTheDocument();
    });
  });
});
