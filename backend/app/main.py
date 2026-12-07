"""FastAPI application initialization for ClarifyFlow backend."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.http_clients import close_shared_async_clients
from app.core.logging import configure_logging
from app.core.rate_limit import RateLimitExceededError, SlidingWindowRateLimiter
from app.core.security import SecurityHardeningMiddleware

logger = logging.getLogger(__name__)


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    try:
        yield
    finally:
        await close_shared_async_clients()


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    docs_enabled = resolved_settings.resolved_docs_enabled
    application = FastAPI(
        title="ClarifyFlow API",
        version=resolved_settings.app_version,
        description=(
            "Backend API for ClarifyFlow — AI-assisted requirements discovery, "
            "clarification, verification, and project brief generation."
        ),
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
        lifespan=_lifespan,
    )

    application.state.rate_limiter = SlidingWindowRateLimiter.from_settings(resolved_settings)

    # Starlette executes add_middleware LIFO; add Security first so CORS stays outermost.
    application.add_middleware(
        SecurityHardeningMiddleware,
        environment=resolved_settings.environment,
        max_body_bytes=resolved_settings.max_request_body_bytes,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept", "X-Request-Id"],
        expose_headers=["X-Request-Id", "Retry-After"],
    )

    @application.exception_handler(RateLimitExceededError)
    async def rate_limit_handler(
        _request: Request, exc: RateLimitExceededError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            headers={
                "Retry-After": str(exc.retry_after_seconds),
                "X-RateLimit-Limit": str(exc.limit),
                "X-RateLimit-Window": str(exc.window_seconds),
            },
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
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
