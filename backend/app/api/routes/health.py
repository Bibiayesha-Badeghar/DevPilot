"""Health-check endpoint for verifying backend and SQLite readiness."""

from datetime import datetime, timezone

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.db.database import check_db_connection
from app.schemas.health import HealthResponse

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse, summary="Check backend and database health")
def get_health() -> HealthResponse | JSONResponse:
    """Verify SQLite connectivity and return current backend capability status."""
    settings = get_settings()
    db_ok = check_db_connection()

    payload = HealthResponse(
        status="ok" if db_ok else "degraded",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.env,
        database="connected" if db_ok else "unreachable",
        llm_configured=settings.llm_configured,
        analysis_mode=settings.analysis_mode,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )

    if not db_ok:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(),
        )
    return payload
