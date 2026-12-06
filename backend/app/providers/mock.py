"""Deterministic Mock Provider for isolated testing and failure simulation."""

from collections.abc import Callable
from typing import Any, Literal, TypeVar

from pydantic import BaseModel

from app.providers.base import AIProviderKind
from app.providers.contracts import AIRequest, AIResult, TokenUsage
from app.providers.errors import (
    AuthenticationFailure,
    ContentBlocked,
    ProviderTimeout,
    ProviderUnavailable,
    RateLimitExceeded,
    UnexpectedProviderFailure,
    UnsupportedModelCapability,
)
from app.providers.mock_demo_fixtures import synthesize_demo_fixture
from app.providers.structured_output import parse_and_validate_json

T = TypeVar("T", bound=BaseModel)

MockScenario = Literal[
    "success",
    "invalid_json",
    "schema_invalid",
    "auth_error",
    "rate_limit",
    "timeout",
    "unavailable",
    "empty",
    "unsupported_schema",
    "content_blocked",
    "unexpected",
]


class MockProvider:
    """Predictable, offline provider adapter supporting success and failure fixtures."""

    kind = AIProviderKind.MOCK

    def __init__(
        self,
        *,
        model_id: str = "mock-deterministic-v1",
        scenario: MockScenario = "success",
        fixtures: dict[str, str | dict[str, Any]] | None = None,
        scenario_sequence: list[MockScenario] | None = None,
        on_call: Callable[[AIRequest], None] | None = None,
        use_demo_fallback: bool = False,
    ) -> None:
        self.model_id = model_id
        self._scenario = scenario
        self._fixtures = fixtures or {}
        self._scenario_sequence = list(scenario_sequence) if scenario_sequence else None
        self._on_call = on_call
        self._use_demo_fallback = use_demo_fallback
        self.call_history: list[AIRequest] = []

    def supports_schema(self, response_model: type[BaseModel]) -> bool:
        return self._scenario != "unsupported_schema"

    def _next_scenario(self) -> MockScenario:
        if self._scenario_sequence:
            return self._scenario_sequence.pop(0)
        return self._scenario

    async def generate_structured(
        self,
        request: AIRequest,
        response_model: type[T],
    ) -> AIResult[T]:
        self.call_history.append(request)
        if self._on_call is not None:
            self._on_call(request)

        active = self._next_scenario()

        if active == "auth_error":
            raise AuthenticationFailure("Simulated authentication failure.", provider="mock")
        if active == "rate_limit":
            raise RateLimitExceeded(
                "Simulated rate limit exceeded.",
                provider="mock",
                retry_after_seconds=0.0,
            )
        if active == "timeout":
            raise ProviderTimeout("Simulated provider timeout.", provider="mock")
        if active == "unavailable":
            raise ProviderUnavailable("Simulated provider unavailable.", provider="mock")
        if active == "unsupported_schema":
            raise UnsupportedModelCapability(
                "Simulated unsupported schema capability.",
                provider="mock",
            )
        if active == "content_blocked":
            raise ContentBlocked("Simulated safety block.", provider="mock")
        if active == "unexpected":
            raise UnexpectedProviderFailure("Simulated unexpected failure.", provider="mock")
        if active == "empty":
            parse_and_validate_json("", response_model, provider="mock")
        if active == "invalid_json":
            parse_and_validate_json("{not-valid-json", response_model, provider="mock")
        if active == "schema_invalid":
            parse_and_validate_json('{"unexpected_only": 123}', response_model, provider="mock")

        fixture = self._fixtures.get(request.task_name)
        if fixture is None:
            if request.task_name == "infrastructure_smoke_test":
                fixture = {
                    "project_category": "mobile_app_development",
                    "stated_platform": "Android",
                    "evidence_phrase": "mobile application for Android",
                }
            elif self._use_demo_fallback:
                fixture = synthesize_demo_fixture(request)
        if fixture is None:
            raise UnexpectedProviderFailure(
                f"No deterministic mock fixture registered for task '{request.task_name}'.",
                provider="mock",
            )

        if isinstance(fixture, dict):
            validated = response_model.model_validate(fixture)
        else:
            validated = parse_and_validate_json(fixture, response_model, provider="mock")

        return AIResult(
            request_id=request.request_id,
            provider=self.kind,
            model=self.model_id,
            status="success",
            data=validated,
            usage=TokenUsage(input_tokens=None, output_tokens=None, total_tokens=None),
            latency_ms=1,
            fallback_used=False,
            retry_count=0,
            prompt_version=request.prompt_version,
        )
