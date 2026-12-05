"""AI provider abstraction layer for ClarifyFlow engines."""

from app.providers.base import (
    AIProvider,
    AIProviderKind,
    ProviderRequest,
    ProviderResponse,
    StructuredAIProvider,
)
from app.providers.contracts import (
    AIInputMessage,
    AIRequest,
    AIResult,
    AITelemetryRecord,
    EngineName,
    TokenUsage,
)
from app.providers.dependencies import build_ai_provider_manager, get_ai_provider_manager
from app.providers.errors import (
    AIInfrastructureError,
    AuthenticationFailure,
    ContentBlocked,
    EmptyProviderResponse,
    InvalidProviderRequest,
    ProviderNotConfigured,
    ProviderTimeout,
    ProviderUnavailable,
    RateLimitExceeded,
    StructuredOutputValidationFailure,
    UnexpectedProviderFailure,
    UnsupportedModelCapability,
    UsageLimitExceeded,
)
from app.providers.gemini import GeminiProvider
from app.providers.groq import GroqProvider
from app.providers.manager import AIProviderManager
from app.providers.mock import MockProvider

__all__ = [
    "AIInfrastructureError",
    "AIInputMessage",
    "AIProvider",
    "AIProviderKind",
    "AIProviderManager",
    "AIRequest",
    "AIResult",
    "AITelemetryRecord",
    "AuthenticationFailure",
    "ContentBlocked",
    "EmptyProviderResponse",
    "EngineName",
    "GeminiProvider",
    "GroqProvider",
    "InvalidProviderRequest",
    "MockProvider",
    "ProviderNotConfigured",
    "ProviderRequest",
    "ProviderResponse",
    "ProviderTimeout",
    "ProviderUnavailable",
    "RateLimitExceeded",
    "StructuredAIProvider",
    "StructuredOutputValidationFailure",
    "TokenUsage",
    "UnexpectedProviderFailure",
    "UnsupportedModelCapability",
    "UsageLimitExceeded",
    "build_ai_provider_manager",
    "get_ai_provider_manager",
]
