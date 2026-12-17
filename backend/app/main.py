"""FastAPI application entrypoint for DevPilot."""

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.health import router as health_router
from app.api.routes.investigations import router as investigations_router
from app.api.routes.projects import router as projects_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.database import init_db

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Initialize database and logging on startup."""
    settings = get_settings()
    configure_logging(debug=settings.debug)
    init_db()
    logger.info("DevPilot backend initialized (mode=%s)", settings.analysis_mode)
    yield
    logger.info("DevPilot backend shutting down")


def create_app() -> FastAPI:
    """Build and configure the FastAPI application instance."""
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Evidence-Driven Autonomous Software Debugging Agent API",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(health_router, prefix="/api")
    application.include_router(projects_router, prefix="/api")
    application.include_router(investigations_router, prefix="/api")
    return application


app = create_app()
