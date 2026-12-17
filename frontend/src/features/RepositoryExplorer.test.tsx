import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RepositoryExplorer } from "./RepositoryExplorer";

const MOCK_PROJECT = {
  id: "proj-1",
  name: "checkout_service",
  repo_path: "D:\\sample\\checkout_service",
  detected_languages: [
    { language: "Python", file_count: 4 },
    { language: "Markdown", file_count: 1 },
  ],
  important_files: ["README.md", "pyproject.toml"],
  file_count: 5,
  read_only: true,
  inspection_note:
    "Read-only inspection: DevPilot does not execute or modify repository files in this mode.",
  created_at: "2026-12-06T00:00:00Z",
  updated_at: "2026-12-06T00:00:00Z",
};

const MOCK_TREE = {
  project_id: "proj-1",
  repo_path: "D:\\sample\\checkout_service",
  total_files: 3,
  total_directories: 1,
  truncated: false,
  excluded_dirs_applied: [".git", "node_modules"],
  root: {
    name: "checkout_service",
    path: "",
    type: "directory" as const,
    size_bytes: null,
    language: null,
    children: [
      {
        name: "src",
        path: "src",
        type: "directory" as const,
        size_bytes: null,
        language: null,
        children: [
          {
            name: "calculator.py",
            path: "src/calculator.py",
            type: "file" as const,
            size_bytes: 420,
            language: "Python",
            children: null,
          },
        ],
      },
      {
        name: "README.md",
        path: "README.md",
        type: "file" as const,
        size_bytes: 128,
        language: "Markdown",
        children: null,
      },
    ],
  },
};

const MOCK_SEARCH = {
  project_id: "proj-1",
  query: "calculate_order_total",
  total_matches: 1,
  truncated: false,
  files_scanned: 3,
  files_skipped: 0,
  matches: [
    {
      file_path: "src/calculator.py",
      line_number: 6,
      line_text: "def calculate_order_total(",
      language: "Python",
      snippet: [
        { line_number: 5, content: "", is_match: false },
        { line_number: 6, content: "def calculate_order_total(", is_match: true },
        { line_number: 7, content: "    items: list[LineItem],", is_match: false },
      ],
    },
  ],
};

describe("RepositoryExplorer", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows loading and error states when registering an invalid repository", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/projects") && (!init?.method || init.method === "GET")) {
        return { ok: true, status: 200, json: async () => [] } as Response;
      }
      if (url.endsWith("/api/projects") && init?.method === "POST") {
        return {
          ok: false,
          status: 400,
          json: async () => ({ detail: "Repository path must be an absolute local directory path." }),
        } as Response;
      }
      throw new Error(`Unexpected URL ${url}`);
    });

    render(<RepositoryExplorer />);

    await waitFor(() => {
      expect(screen.getByText(/No repositories registered yet/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Absolute repository folder path/i), {
      target: { value: "relative/path" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add Repository/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        "Repository path must be an absolute local directory path."
      );
    });
  });

  it("registers a repository, renders its directory tree, and displays code search results", async () => {
    let registered = false;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/projects") && (!init?.method || init.method === "GET")) {
        return {
          ok: true,
          status: 200,
          json: async () => (registered ? [MOCK_PROJECT] : []),
        } as Response;
      }
      if (url.endsWith("/api/projects") && init?.method === "POST") {
        registered = true;
        return { ok: true, status: 201, json: async () => MOCK_PROJECT } as Response;
      }
      if (url.endsWith("/api/projects/proj-1")) {
        return { ok: true, status: 200, json: async () => MOCK_PROJECT } as Response;
      }
      if (url.endsWith("/api/projects/proj-1/files")) {
        return { ok: true, status: 200, json: async () => MOCK_TREE } as Response;
      }
      if (url.includes("/api/projects/proj-1/search")) {
        return { ok: true, status: 200, json: async () => MOCK_SEARCH } as Response;
      }
      throw new Error(`Unexpected URL ${url}`);
    });

    render(<RepositoryExplorer />);

    await waitFor(() => {
      expect(screen.getByText(/No repositories registered yet/i)).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Absolute repository folder path/i), {
      target: { value: "D:\\sample\\checkout_service" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add Repository/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "checkout_service" })).toBeInTheDocument();
    });

    // Overview languages and important files
    expect(screen.getAllByText("Python").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByRole("button", { name: "pyproject.toml" })).toBeInTheDocument();

    // Directory tree renders folder and nested file
    expect(screen.getByText("src")).toBeInTheDocument();
    expect(screen.getByText("calculator.py")).toBeInTheDocument();

    // Toggle directory collapse and expand
    const srcButton = screen.getByRole("button", { name: /src/i });
    fireEvent.click(srcButton);
    expect(screen.queryByText("calculator.py")).not.toBeInTheDocument();
    fireEvent.click(srcButton);
    expect(screen.getByText("calculator.py")).toBeInTheDocument();

    // Execute search and verify file path, line number, and snippet
    fireEvent.change(screen.getByLabelText(/Search source code/i), {
      target: { value: "calculate_order_total" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Search$/i }));

    await waitFor(() => {
      expect(screen.getByText("src/calculator.py")).toBeInTheDocument();
    });
    expect(screen.getByText(/Line 6/i)).toBeInTheDocument();
    expect(screen.getByText(/def calculate_order_total\(/)).toBeInTheDocument();
  });
});
