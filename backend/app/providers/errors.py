"""Normalized AI infrastructure exception hierarchy."""


class AIInfrastructureError(Exception):
    """Base error raised by AI provider adapters and AIProviderManager."""

    code = "AI_INFRASTRUCTURE_ERROR"
    retryable = False
    fallback_eligible = False

    def __init__(
        self,
        message: str,
        *,
        provider: str | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.provider = provider
        self.retry_after_seconds = retry_after_seconds


class ProviderNotConfigured(AIInfrastructureError):
    code = "PROVIDER_NOT_CONFIGURED"
    retryable = False
    fallback_eligible = False


class AuthenticationFailure(AIInfrastructureError):
    code = "AUTHENTICATION_FAILURE"
    retryable = False
    fallback_eligible = False


class RateLimitExceeded(AIInfrastructureError):
    code = "RATE_LIMIT_EXCEEDED"
    retryable = True
    fallback_eligible = True


class ProviderUnavailable(AIInfrastructureError):
    code = "PROVIDER_UNAVAILABLE"
    retryable = True
    fallback_eligible = True


class ProviderTimeout(AIInfrastructureError):
    code = "PROVIDER_TIMEOUT"
    retryable = True
    fallback_eligible = True


class InvalidProviderRequest(AIInfrastructureError):
    code = "INVALID_PROVIDER_REQUEST"
    retryable = False
    fallback_eligible = False


class UnsupportedModelCapability(AIInfrastructureError):
    code = "UNSUPPORTED_MODEL_CAPABILITY"
    retryable = False
    fallback_eligible = False


class EmptyProviderResponse(AIInfrastructureError):
    code = "EMPTY_PROVIDER_RESPONSE"
    retryable = True
    fallback_eligible = True


class StructuredOutputValidationFailure(AIInfrastructureError):
    code = "STRUCTURED_OUTPUT_VALIDATION_FAILURE"
    retryable = False
    fallback_eligible = False


class ContentBlocked(AIInfrastructureError):
    code = "CONTENT_BLOCKED"
    retryable = False
    fallback_eligible = False


class UsageLimitExceeded(AIInfrastructureError):
    code = "USAGE_LIMIT_EXCEEDED"
    retryable = False
    fallback_eligible = False


class UnexpectedProviderFailure(AIInfrastructureError):
    code = "UNEXPECTED_PROVIDER_FAILURE"
    retryable = False
    fallback_eligible = False
