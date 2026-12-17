import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";

describe("App smoke and navigation tests", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("displays connected backend status and system health view", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/health")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            status: "ok",
            app_name: "DevPilot",
            version: "0.1.0",
            environment: "development",
            database: "connected",
            llm_configured: false,
            analysis_mode: "deterministic_limited",
            timestamp: "2026-12-06T00:00:00+00:00",
          }),
        } as Response;
      }
      return {
        ok: true,
        status: 200,
        json: async () => [],
      } as Response;
    });

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Backend connected")).toBeInTheDocument();
    });
    expect(screen.getByText("connected")).toBeInTheDocument();
    expect(screen.getByText("deterministic_limited")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /System Health/i }));
    expect(screen.getByText("Backend & Database Connection")).toBeInTheDocument();
  });

  it("displays an error alert when the backend health endpoint fails", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Connection refused"));

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Backend unreachable")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /System Health/i }));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeInTheDocument();
    });
    expect(screen.getByText(/Connection refused/i)).toBeInTheDocument();
  });

  it("switches between dark, light, and system themes and persists preference", async () => {
    window.localStorage.clear();
    let listeners: Array<() => void> = [];
    let prefersDark = true;
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      value: vi.fn().mockImplementation((query: string) => ({
        matches: query.includes("dark") ? prefersDark : !prefersDark,
        media: query,
        addEventListener: (_event: string, cb: () => void) => {
          listeners.push(cb);
        },
        removeEventListener: (_event: string, cb: () => void) => {
          listeners = listeners.filter((fn) => fn !== cb);
        },
      })),
    });

    vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => [],
    } as Response);

    render(<App />);

    // System initially dark
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(document.documentElement.classList.contains("dark")).toBe(true);

    // Switch to Light
    fireEvent.click(screen.getByRole("radio", { name: /Light theme/i }));
    expect(window.localStorage.getItem("devpilot-theme")).toBe("light");
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(document.documentElement.classList.contains("dark")).toBe(false);

    // Switch to Dark
    fireEvent.click(screen.getByRole("radio", { name: /Dark theme/i }));
    expect(window.localStorage.getItem("devpilot-theme")).toBe("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(document.documentElement.classList.contains("dark")).toBe(true);

    // Switch to System and react to OS light mode change
    fireEvent.click(screen.getByRole("radio", { name: /System theme/i }));
    expect(window.localStorage.getItem("devpilot-theme")).toBe("system");
    prefersDark = false;
    listeners.forEach((cb) => cb());
    await waitFor(() => {
      expect(document.documentElement.dataset.theme).toBe("light");
    });
  });
});
