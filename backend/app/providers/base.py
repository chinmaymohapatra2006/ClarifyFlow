"""Shared AI provider abstraction and legacy Prompt 1 compatibility contracts."""

from enum import StrEnum
from typing import TYPE_CHECKING, Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from app.providers.contracts import AIRequest, AIResult

T = TypeVar("T", bound=BaseModel)


class AIProviderKind(StrEnum):
    """Supported AI provider backends."""

    GEMINI = "gemini"
    GROQ = "groq"
    MOCK = "mock"


class ProviderRequest(BaseModel):
    """Legacy Prompt 1 prompt payload retained for boundary compatibility."""

    system_prompt: str = Field(..., min_length=1)
    user_prompt: str = Field(..., min_length=1)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_tokens: int = Field(default=2048, ge=1)


class ProviderResponse(BaseModel):
    """Legacy Prompt 1 text response retained for boundary compatibility."""

    provider: AIProviderKind
    model: str
    content: str


@runtime_checkable
class AIProvider(Protocol):
    """Legacy Prompt 1 protocol preserved for existing engine stub tests."""

    kind: AIProviderKind

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        ...


@runtime_checkable
class StructuredAIProvider(Protocol):
    """Canonical structured-output provider contract implemented by Gemini, Groq, and Mock."""

    kind: AIProviderKind
    model_id: str

    def supports_schema(self, response_model: type[BaseModel]) -> bool:
        """Return True if this provider/model supports strict structured output for the schema."""
        ...

    async def generate_structured(
        self,
        request: "AIRequest",
        response_model: type[T],
    ) -> "AIResult[T]":
        """Execute structured JSON inference and return a Pydantic-validated AIResult."""
        ...
