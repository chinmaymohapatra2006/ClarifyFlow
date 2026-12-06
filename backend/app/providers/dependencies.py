"""Dependency providers for the shared AIProviderManager."""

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


def get_ai_provider_manager(
    settings: Annotated[Settings, Depends(get_settings)],
) -> AIProviderManager:
    """FastAPI dependency returning a configured AIProviderManager."""
    return build_ai_provider_manager(settings)
