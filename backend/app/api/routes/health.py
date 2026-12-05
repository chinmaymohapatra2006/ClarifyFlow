"""Health check and non-sensitive configuration diagnostics endpoints."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, status
from pydantic import BaseModel

from app.core.auth import verify_supabase_access_token
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


class StorageModeResponse(BaseModel):
    """Non-sensitive runtime persistence mode advertised to the frontend."""

    storage_backend: Literal["memory", "supabase"]
    auth_required: bool


class AIHealthStatusResponse(BaseModel):
    """Non-sensitive AI provider configuration status (never implies live availability)."""

    primary_provider: Literal["gemini", "groq", "mock"]
    primary_configured: bool
    primary_model: str
    fallback_provider: Literal["groq", "gemini"] | None
    fallback_configured: bool
    fallback_model: str | None
    fallback_enabled: bool
    mock_mode: bool
    live_verified: bool = False


@router.get("/health", response_model=HealthResponse, summary="Service health check")
async def get_health(
    settings: Annotated[Settings, Depends(get_settings)],
) -> HealthResponse:
    """Return service status and version without exposing sensitive configuration."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
    )


@router.get(
    "/config/storage-mode",
    response_model=StorageModeResponse,
    summary="Active persistence mode",
)
async def get_storage_mode(
    settings: Annotated[Settings, Depends(get_settings)],
) -> StorageModeResponse:
    """Indicate whether local memory mode or authenticated Supabase mode is active."""
    return StorageModeResponse(
        storage_backend=settings.storage_backend,
        auth_required=settings.storage_backend == "supabase",
    )


@router.get(
    "/health/ai",
    response_model=AIHealthStatusResponse,
    summary="Safe AI provider configuration diagnostics",
)
async def get_ai_health(
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header()] = None,
) -> AIHealthStatusResponse:
    """Report AI configuration state without exposing API keys or spending tokens."""
    if settings.environment in {"production", "staging"}:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise AppError(
                "Authentication required for AI diagnostics in non-development environments.",
                code="UNAUTHORIZED",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        token = authorization.split(" ", 1)[1].strip()
        await verify_supabase_access_token(token, settings)

    def is_configured(kind: str | None) -> bool:
        if kind == "gemini":
            return bool(settings.gemini_api_key)
        if kind == "groq":
            return bool(settings.groq_api_key)
        if kind == "mock":
            return settings.ai_mock_mode or settings.ai_primary_provider == "mock"
        return False

    def model_for(kind: str | None) -> str | None:
        if kind == "gemini":
            return settings.gemini_model
        if kind == "groq":
            return settings.groq_model
        if kind == "mock":
            return "mock-deterministic-v1"
        return None

    return AIHealthStatusResponse(
        primary_provider=settings.ai_primary_provider,
        primary_configured=is_configured(settings.ai_primary_provider),
        primary_model=model_for(settings.ai_primary_provider) or settings.gemini_model,
        fallback_provider=settings.ai_fallback_provider,
        fallback_configured=is_configured(settings.ai_fallback_provider),
        fallback_model=model_for(settings.ai_fallback_provider),
        fallback_enabled=settings.ai_enable_fallback,
        mock_mode=settings.ai_mock_mode,
        live_verified=False,
    )
