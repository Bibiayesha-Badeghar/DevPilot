"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Typed runtime configuration for DevPilot backend."""

    model_config = SettingsConfigDict(
        env_prefix="DEVPILOT_",
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "DevPilot"
    app_version: str = "0.1.0"
    env: str = "development"
    debug: bool = False
    host: str = "127.0.0.1"
    port: int = 8000

    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'devpilot.db').as_posix()}"
    cors_origins: List[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    llm_provider: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_base_url: str = ""
    llm_timeout_seconds: float = 30.0
    llm_max_tool_steps: int = 4

    # Phase 2: Repository inspection limits
    max_file_size_bytes: int = 512 * 1024  # 512 KB
    max_tree_nodes: int = 2000
    max_tree_depth: int = 12
    max_search_results: int = 50
    max_snippet_chars: int = 400

    # Localization & multi-stage traversal limits
    max_candidate_files: int = 12
    max_inspected_files: int = 10
    max_snippets_per_file: int = 4
    max_relationship_depth: int = 2
    max_investigation_duration_seconds: float = 45.0

    # Phase 6: Controlled test execution limits
    test_timeout_seconds: int = 30
    max_test_output_chars: int = 40_000

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> List[str]:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(origin).strip() for origin in value if str(origin).strip()]
        return ["http://localhost:5173", "http://127.0.0.1:5173"]

    @property
    def llm_configured(self) -> bool:
        """Return True only when an LLM API key and provider/model are configured."""
        return bool(self.llm_api_key.strip())

    @property
    def analysis_mode(self) -> str:
        """Report the active analysis mode honestly."""
        return "llm_assisted" if self.llm_configured else "deterministic_limited"


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
