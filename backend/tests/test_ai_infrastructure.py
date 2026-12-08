"""Unit tests for AI adapters (Gemini, Groq, Mock), structured output, and /api/health/ai."""

import asyncio
import json
from enum import StrEnum

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict

from app.core.config import Settings
from app.prompts import SMOKE_TEST_PROMPT, SmokeTestExtractionResult
from app.providers import (
    AIInputMessage,
    AIProviderKind,
    AIRequest,
    AuthenticationFailure,
    ContentBlocked,
    EmptyProviderResponse,
    EngineName,
    GeminiProvider,
    GroqProvider,
    InvalidProviderRequest,
    MockProvider,
    ProviderNotConfigured,
    ProviderTimeout,
    ProviderUnavailable,
    RateLimitExceeded,
    StructuredOutputValidationFailure,
    UnsupportedModelCapability,
)
from app.providers.structured_output import (
    parse_and_validate_json,
    to_gemini_response_schema,
    to_groq_strict_json_schema,
)
from app.schemas.ambiguity import LLMAmbiguityAnalysisResponse
from app.schemas.brief import LLMBriefWordingResponse
from app.schemas.clarification import LLMClarificationResponse
from app.schemas.extraction import LLMExtractionResponse
from app.schemas.reconciliation import LLMReconciliationResponse


class SampleSeverity(StrEnum):
    HIGH = "high"
    LOW = "low"


class NestedDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str
    severity: SampleSeverity


class StrictNestedModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    detail: NestedDetail


class FlexibleOptionalModel(BaseModel):
    title: str
    optional_note: str | None = None


def test_structured_output_validation_accepts_valid_and_rejects_malformed() -> None:
    valid_json = json.dumps(
        {
            "title": "Payment gateway",
            "detail": {"reason": "Not specified", "severity": "high"},
        }
    )
    parsed = parse_and_validate_json(valid_json, StrictNestedModel, provider="mock")
    assert parsed.detail.severity == SampleSeverity.HIGH

    # Markdown code fence stripping works safely
    fenced = f"```json\n{valid_json}\n```"
    assert parse_and_validate_json(fenced, StrictNestedModel).title == "Payment gateway"

    # Empty response
    with pytest.raises(EmptyProviderResponse):
        parse_and_validate_json("   ", StrictNestedModel)

    # Invalid JSON
    with pytest.raises(StructuredOutputValidationFailure):
        parse_and_validate_json("{bad-json", StrictNestedModel)

    # Missing required field
    with pytest.raises(StructuredOutputValidationFailure):
        parse_and_validate_json('{"title": "Only title"}', StrictNestedModel)

    # Invalid enum
    with pytest.raises(StructuredOutputValidationFailure):
        parse_and_validate_json(
            '{"title": "X", "detail": {"reason": "Y", "severity": "unknown"}}',
            StrictNestedModel,
        )

    # Extra prohibited field
    with pytest.raises(StructuredOutputValidationFailure):
        parse_and_validate_json(
            '{"title": "X", "extra": 1, "detail": {"reason": "Y", "severity": "high"}}',
            StrictNestedModel,
        )


def test_schema_compatibility_adapters_for_gemini_and_groq() -> None:
    gemini_schema = to_gemini_response_schema(StrictNestedModel)
    assert gemini_schema["type"] == "OBJECT"
    assert gemini_schema["properties"]["detail"]["type"] == "OBJECT"

    groq_schema = to_groq_strict_json_schema(StrictNestedModel)
    assert groq_schema["additionalProperties"] is False
    assert groq_schema["properties"]["detail"]["additionalProperties"] is False

    # Model with non-required optional field is rejected by Groq strict mode without weakening
    with pytest.raises(UnsupportedModelCapability):
        to_groq_strict_json_schema(FlexibleOptionalModel)


def test_gemini_adapter_success_and_error_mappings() -> None:
    request = SMOKE_TEST_PROMPT.build_request(
        [("SRC-1", "I need a mobile application for Android.")],
        context_metadata={"project_id": "proj_1"},
    )

    async def run() -> None:
        # Missing key -> ProviderNotConfigured
        unconfigured = GeminiProvider(api_key=None)
        with pytest.raises(ProviderNotConfigured):
            await unconfigured.generate_structured(request, SmokeTestExtractionResult)

        # Success response
        def ok_handler(req: httpx.Request) -> httpx.Response:
            assert req.headers["x-goog-api-key"] == "gemini-test-key"
            body = json.loads(req.content.decode("utf-8"))
            assert body["generationConfig"]["responseMimeType"] == "application/json"
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "project_category": "mobile_app_development",
                                                "stated_platform": "Android",
                                                "evidence_phrase": "mobile application for Android",
                                            }
                                        )
                                    }
                                ]
                            },
                        }
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 42,
                        "candidatesTokenCount": 18,
                        "totalTokenCount": 60,
                    },
                },
            )

        provider = GeminiProvider(
            api_key="gemini-test-key",
            transport=httpx.MockTransport(ok_handler),
        )
        res = await provider.generate_structured(request, SmokeTestExtractionResult)
        assert res.provider == AIProviderKind.GEMINI
        assert res.data.stated_platform == "Android"
        assert res.usage.input_tokens == 42
        assert res.usage.output_tokens == 18

        # Error mappings
        error_cases: list[tuple[httpx.Response, type[Exception]]] = [
            (httpx.Response(401, json={}), AuthenticationFailure),
            (httpx.Response(429, headers={"Retry-After": "3"}, json={}), RateLimitExceeded),
            (httpx.Response(400, json={}), InvalidProviderRequest),
            (httpx.Response(404, json={}), UnsupportedModelCapability),
            (httpx.Response(503, json={}), ProviderUnavailable),
            (
                httpx.Response(200, json={"candidates": [{"finishReason": "SAFETY"}]}),
                ContentBlocked,
            ),
        ]
        for resp, expected_exc in error_cases:
            err_provider = GeminiProvider(
                api_key="k",
                transport=httpx.MockTransport(lambda _r, response=resp: response),
            )
            with pytest.raises(expected_exc):
                await err_provider.generate_structured(request, SmokeTestExtractionResult)

        def raise_timeout(req: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timeout", request=req)

        timeout_provider = GeminiProvider(
            api_key="k",
            transport=httpx.MockTransport(raise_timeout),
        )
        with pytest.raises(ProviderTimeout):
            await timeout_provider.generate_structured(request, SmokeTestExtractionResult)

    asyncio.run(run())


def test_groq_adapter_success_and_capability_checks() -> None:
    request = SMOKE_TEST_PROMPT.build_request(
        [("SRC-1", "I need a mobile application for Android.")],
    )

    async def run() -> None:
        # Unsupported Groq model rejected before calling API
        unsupported_model = GroqProvider(api_key="k", model_id="legacy-unverified-model")
        assert unsupported_model.supports_schema(SmokeTestExtractionResult) is False
        with pytest.raises(UnsupportedModelCapability):
            await unsupported_model.generate_structured(request, SmokeTestExtractionResult)

        def ok_handler(req: httpx.Request) -> httpx.Response:
            assert req.headers["authorization"] == "Bearer groq-test-key"
            body = json.loads(req.content.decode("utf-8"))
            assert body["response_format"]["type"] == "json_schema"
            assert body["response_format"]["json_schema"]["strict"] is True
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {
                                "content": json.dumps(
                                    {
                                        "project_category": "mobile_app_development",
                                        "stated_platform": "Android",
                                        "evidence_phrase": "mobile application for Android",
                                    }
                                )
                            },
                        }
                    ],
                    "usage": {"prompt_tokens": 30, "completion_tokens": 15, "total_tokens": 45},
                },
            )

        provider = GroqProvider(
            api_key="groq-test-key",
            transport=httpx.MockTransport(ok_handler),
        )
        res = await provider.generate_structured(request, SmokeTestExtractionResult)
        assert res.provider == AIProviderKind.GROQ
        assert res.data.stated_platform == "Android"
        assert res.usage.input_tokens == 30

    asyncio.run(run())


def test_mock_provider_deterministic_smoke_test_and_ai_health_endpoint(
    client: TestClient,
) -> None:
    async def run() -> None:
        mock = MockProvider(scenario="success")
        req = SMOKE_TEST_PROMPT.build_request(
            [("SRC-1", "I need a mobile application for Android.")]
        )
        res = await mock.generate_structured(req, SmokeTestExtractionResult)
        assert res.provider == AIProviderKind.MOCK
        assert res.data.stated_platform == "Android"
        assert res.usage.input_tokens is None

    asyncio.run(run())

    health_ai = client.get("/api/health/ai")
    assert health_ai.status_code == 200
    body = health_ai.json()
    assert body["primary_provider"] == "gemini"
    assert body["live_verified"] is False
    assert "super-secret" not in health_ai.text


def test_production_settings_reject_mock_mode() -> None:
    with pytest.raises(ValueError, match="Mock AI provider cannot be enabled"):
        Settings(
            environment="production",
            storage_backend="supabase",
            supabase_url="https://example.supabase.co",
            supabase_publishable_key="sb_pub",
            ai_mock_mode=True,
        )

    # Sensitive metadata keys rejected in AIRequest
    with pytest.raises(ValueError, match="Sensitive key"):
        AIRequest(
            engine_name=EngineName.SMOKE_TEST,
            task_name="test",
            system_instructions="Do task",
            input_messages=[AIInputMessage(content="hello")],
            context_metadata={"api_key": "secret"},
        )


def test_all_engine_schemas_compatible_with_gemini_and_groq() -> None:
    gemini = GeminiProvider(api_key="test-key")
    groq = GroqProvider(api_key="test-key")
    schemas = (
        LLMExtractionResponse,
        LLMAmbiguityAnalysisResponse,
        LLMClarificationResponse,
        LLMReconciliationResponse,
        LLMBriefWordingResponse,
    )
    for schema in schemas:
        assert gemini.supports_schema(schema) is True
        assert groq.supports_schema(schema) is True
        gemini_schema = to_gemini_response_schema(schema)
        groq_schema = to_groq_strict_json_schema(schema)
        assert gemini_schema.get("type") == "OBJECT"
        assert groq_schema.get("additionalProperties") is False
