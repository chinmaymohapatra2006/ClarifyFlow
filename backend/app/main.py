"""FastAPI application initialization for ClarifyFlow backend."""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    application = FastAPI(
        title="ClarifyFlow API",
        version=resolved_settings.app_version,
        description=(
            "Backend API for ClarifyFlow — AI-assisted requirements discovery, "
            "clarification, verification, and project brief generation."
        ),
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    register_exception_handlers(application)
    if settings is not None:
        application.dependency_overrides[get_settings] = lambda: resolved_settings
    application.include_router(api_router)

    logger.info(
        "ClarifyFlow backend initialized (environment=%s, version=%s)",
        resolved_settings.environment,
        resolved_settings.app_version,
    )
    return application


app = create_app()
