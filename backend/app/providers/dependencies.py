"""Dependency providers for the shared AIProviderManager."""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from app.core.config import Settings, get_settings
from app.providers.base import AIProviderKind, StructuredAIProvider
from app.providers.gemini import GeminiProvider
from app.providers.groq import GroqProvider
from app.providers.manager import AIProviderManager
from app.providers.mock import MockProvider


def build_ai_provider_manager(settings: Settings) -> AIProviderManager:
    """Construct an AIProviderManager from centralized backend Settings."""
    providers: dict[AIProviderKind, StructuredAIProvider] = {
        AIProviderKind.GEMINI: GeminiProvider(
            api_key=settings.gemini_api_key,
            model_id=settings.gemini_model,
            default_timeout_seconds=settings.ai_request_timeout_seconds,
            default_max_output_tokens=settings.ai_max_output_tokens,
        ),
        AIProviderKind.GROQ: GroqProvider(
            api_key=settings.groq_api_key,
            model_id=settings.groq_model,
            default_timeout_seconds=settings.ai_request_timeout_seconds,
            default_max_output_tokens=settings.ai_max_output_tokens,
        ),
    }

    if settings.environment in {"development", "test"} and (
        settings.ai_mock_mode or settings.ai_primary_provider == "mock"
    ):
        providers[AIProviderKind.MOCK] = MockProvider(use_demo_fallback=True)

    return AIProviderManager(
        providers=providers,
        primary_provider=AIProviderKind(settings.ai_primary_provider),
        fallback_provider=(
            AIProviderKind(settings.ai_fallback_provider)
            if settings.ai_fallback_provider
            else None
        ),
        enable_fallback=settings.ai_enable_fallback,
        mock_mode=settings.ai_mock_mode and settings.environment in {"development", "test"},
        max_retries=settings.ai_max_retries,
        max_input_chars=settings.ai_max_input_chars,
        max_input_messages=settings.ai_max_input_messages,
        max_concurrent_requests=settings.ai_max_concurrent_requests,
    )


@lru_cache(maxsize=8)
def _cached_ai_provider_manager(
    environment: str,
    ai_primary_provider: str,
    ai_fallback_provider: str | None,
    ai_enable_fallback: bool,
    gemini_api_key: str | None,
    gemini_model: str,
    groq_api_key: str | None,
    groq_model: str,
    ai_request_timeout_seconds: float,
    ai_max_retries: int,
    ai_max_input_chars: int,
    ai_max_input_messages: int,
    ai_max_output_tokens: int,
    ai_max_concurrent_requests: int,
    ai_mock_mode: bool,
) -> AIProviderManager:
    """Cache AIProviderManager per settings signature so semaphore & telemetry persist."""
    return build_ai_provider_manager(
        Settings.model_construct(
            environment=environment,
            ai_primary_provider=ai_primary_provider,
            ai_fallback_provider=ai_fallback_provider,
            ai_enable_fallback=ai_enable_fallback,
            gemini_api_key=gemini_api_key,
            gemini_model=gemini_model,
            groq_api_key=groq_api_key,
            groq_model=groq_model,
            ai_request_timeout_seconds=ai_request_timeout_seconds,
            ai_max_retries=ai_max_retries,
            ai_max_input_chars=ai_max_input_chars,
            ai_max_input_messages=ai_max_input_messages,
            ai_max_output_tokens=ai_max_output_tokens,
            ai_max_concurrent_requests=ai_max_concurrent_requests,
            ai_mock_mode=ai_mock_mode,
        )
    )


def get_ai_provider_manager(
    settings: Annotated[Settings, Depends(get_settings)],
) -> AIProviderManager:
    """FastAPI dependency returning a shared, configured AIProviderManager."""
    return _cached_ai_provider_manager(
        settings.environment,
        settings.ai_primary_provider,
        settings.ai_fallback_provider,
        settings.ai_enable_fallback,
        settings.gemini_api_key,
        settings.gemini_model,
        settings.groq_api_key,
        settings.groq_model,
        settings.ai_request_timeout_seconds,
        settings.ai_max_retries,
        settings.ai_max_input_chars,
        settings.ai_max_input_messages,
        settings.ai_max_output_tokens,
        settings.ai_max_concurrent_requests,
        settings.ai_mock_mode,
    )
