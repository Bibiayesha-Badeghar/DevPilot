export interface HealthStatus {
  status: "ok" | "degraded" | string;
  app_name: string;
  version: string;
  environment: string;
  database: string;
  llm_configured: boolean;
  analysis_mode: "llm_assisted" | "deterministic_limited" | string;
  timestamp: string;
}
