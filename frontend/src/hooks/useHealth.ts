import { useCallback, useEffect, useState } from "react";
import { fetchHealth } from "../services/api";
import type { HealthStatus } from "../types/health";

export interface UseHealthResult {
  health: HealthStatus | null;
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
}

export function useHealth(): UseHealthResult {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const loadHealth = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchHealth(signal);
      setHealth(data);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }
      const message =
        err instanceof Error ? err.message : "Unable to reach DevPilot backend.";
      setHealth(null);
      setError(message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadHealth(controller.signal);
    return () => controller.abort();
  }, [loadHealth]);

  const refresh = useCallback(async () => {
    await loadHealth();
  }, [loadHealth]);

  return { health, loading, error, refresh };
}
