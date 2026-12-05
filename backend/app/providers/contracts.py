"""Canonical AI request, result, usage, and sanitized telemetry contracts."""

from datetime import datetime
from enum import StrEnum
from typing import Generic, Literal, TypeVar
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator

from app.providers.base import AIProviderKind

T = TypeVar("T", bound=BaseModel)

SENSITIVE_METADATA_KEYS = frozenset(
    {
        "api_key",
        "access_token",
        "authorization",
        "client_content",
        "raw_prompt",
        "secret",
        "service_role_key",
    }
)


class EngineName(StrEnum):
    """Controlled ClarifyFlow engine identifiers."""

    EXTRACTION = "extraction"
    AMBIGUITY = "ambiguity"
    CLARIFICATION = "clarification"
    BRIEF_WORDING = "brief_wording"
    SMOKE_TEST = "smoke_test"


class AIInputMessage(BaseModel):
    """Delimited untrusted input message passed to an AI provider."""

    role: Literal["user", "source_data"] = Field(default="source_data")
    source_id: str | None = Field(default=None, max_length=64)
    content: str = Field(..., min_length=1)

    @field_validator("content")
    @classmethod
    def content_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Input message content cannot be blank.")
        return value


class AIRequest(BaseModel):
    """Canonical provider-agnostic inference request."""

    request_id: str = Field(default_factory=lambda: f"ai_{uuid4().hex[:12]}")
    engine_name: EngineName
    task_name: str = Field(..., min_length=1, max_length=100)
    system_instructions: str = Field(..., min_length=1)
    input_messages: list[AIInputMessage] = Field(..., min_length=1)
    prompt_version: str = Field(default="v1", min_length=1, max_length=32)
    timeout_seconds: float | None = Field(default=None, gt=0.0, le=120.0)
    max_output_tokens: int | None = Field(default=None, ge=64, le=16384)
    temperature: float = Field(default=0.0, ge=0.0, le=1.0)
    provider_preference: AIProviderKind | None = Field(default=None)
    context_metadata: dict[str, str] = Field(default_factory=dict)

    @field_validator("system_instructions")
    @classmethod
    def instructions_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("system_instructions cannot be blank.")
        return value

    @field_validator("context_metadata")
    @classmethod
    def sanitize_metadata_keys(cls, value: dict[str, str]) -> dict[str, str]:
        for key in value:
            if key.lower() in SENSITIVE_METADATA_KEYS:
                raise ValueError(f"Sensitive key '{key}' is not permitted in context_metadata.")
        return value


class TokenUsage(BaseModel):
    """Reported token usage; unavailable values remain None rather than invented."""

    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)


class AIResult(BaseModel, Generic[T]):
    """Normalized structured inference result returned by AIProviderManager."""

    request_id: str
    provider: AIProviderKind
    model: str
    status: Literal["success"] = "success"
    data: T
    usage: TokenUsage = Field(default_factory=TokenUsage)
    latency_ms: int = Field(default=0, ge=0)
    fallback_used: bool = Field(default=False)
    retry_count: int = Field(default=0, ge=0)
    prompt_version: str = Field(default="v1")


class AITelemetryRecord(BaseModel):
    """Sanitized operational telemetry without prompts, client text, or credentials."""

    request_id: str
    engine_name: EngineName
    task_name: str
    provider: AIProviderKind | None = None
    model: str | None = None
    prompt_version: str
    started_at: datetime
    completed_at: datetime
    latency_ms: int = Field(ge=0)
    input_tokens: int | None = None
    output_tokens: int | None = None
    success: bool
    error_category: str | None = None
    retry_count: int = Field(default=0, ge=0)
    fallback_used: bool = Field(default=False)
