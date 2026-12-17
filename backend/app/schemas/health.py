"""Pydantic schemas for health and system status endpoints."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Health check response reflecting real backend and database state."""

    status: str
    app_name: str
    version: str
    environment: str
    database: str
    llm_configured: bool
    analysis_mode: str
    timestamp: str
