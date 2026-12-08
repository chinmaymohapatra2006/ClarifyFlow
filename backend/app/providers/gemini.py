"""Google Gemini structured-output provider adapter via official v1beta REST API."""

import time
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel

from app.core.http_clients import get_shared_async_client
from app.providers.base import AIProviderKind
from app.providers.contracts import AIRequest, AIResult, TokenUsage
from app.providers.errors import (
    AuthenticationFailure,
    ContentBlocked,
    EmptyProviderResponse,
    InvalidProviderRequest,
    ProviderNotConfigured,
    ProviderTimeout,
    ProviderUnavailable,
    RateLimitExceeded,
    UnexpectedProviderFailure,
    UnsupportedModelCapability,
)
from app.providers.structured_output import parse_and_validate_json, to_gemini_response_schema

T = TypeVar("T", bound=BaseModel)

_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
_BLOCKED_FINISH_REASONS = frozenset(
    {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII"}
)


def _parse_retry_after(header_val: str | None) -> float | None:
    if not header_val:
        return None
    try:
        parsed = float(header_val.strip())
        return parsed if parsed >= 0 else None
    except ValueError:
        return None


class GeminiProvider:
    """Async adapter for Google Gemini generateContent with structured JSON output."""

    kind = AIProviderKind.GEMINI

    def __init__(
        self,
        *,
        api_key: str | None,
        model_id: str = "gemini-2.5-flash",
        default_timeout_seconds: float = 30.0,
        default_max_output_tokens: int = 2048,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self.model_id = model_id
        self._default_timeout = default_timeout_seconds
        self._default_max_output_tokens = default_max_output_tokens
        self._transport = transport

    def supports_schema(self, response_model: type[BaseModel]) -> bool:
        try:
            to_gemini_response_schema(response_model)
            return True
        except UnsupportedModelCapability:
            return False

    async def generate_structured(
        self,
        request: AIRequest,
        response_model: type[T],
    ) -> AIResult[T]:
        if not self._api_key:
            raise ProviderNotConfigured(
                "Gemini API key is not configured.",
                provider=self.kind.value,
            )

        schema_dict = to_gemini_response_schema(response_model)
        timeout = request.timeout_seconds or self._default_timeout
        max_tokens = request.max_output_tokens or self._default_max_output_tokens

        body: dict[str, Any] = {
            "systemInstruction": {
                "parts": [{"text": request.system_instructions}],
            },
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": msg.content} for msg in request.input_messages],
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": schema_dict,
                "temperature": request.temperature,
                "maxOutputTokens": max_tokens,
            },
        }

        endpoint = f"/models/{self.model_id}:generateContent"
        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        started = time.monotonic()

        try:
            if self._transport is not None:
                async with httpx.AsyncClient(
                    base_url=_GEMINI_BASE_URL,
                    timeout=timeout,
                    transport=self._transport,
                ) as client:
                    response = await client.post(endpoint, headers=headers, json=body)
            else:
                client = get_shared_async_client(
                    "gemini",
                    base_url=_GEMINI_BASE_URL,
                    timeout_seconds=timeout,
                )
                response = await client.post(
                    endpoint, headers=headers, json=body, timeout=timeout
                )
        except httpx.TimeoutException as exc:
            raise ProviderTimeout(
                "Gemini request timed out.",
                provider=self.kind.value,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(
                f"Unable to reach Gemini API ({type(exc).__name__}).",
                provider=self.kind.value,
            ) from exc

        latency_ms = max(0, int((time.monotonic() - started) * 1000))
        self._raise_for_http_status(response)

        try:
            payload = response.json()
        except ValueError as exc:
            raise UnexpectedProviderFailure(
                "Gemini returned a non-JSON HTTP payload.",
                provider=self.kind.value,
            ) from exc

        prompt_feedback = payload.get("promptFeedback") or {}
        if prompt_feedback.get("blockReason"):
            raise ContentBlocked(
                "Gemini blocked the request due to safety policy.",
                provider=self.kind.value,
            )

        candidates = payload.get("candidates") or []
        if not candidates:
            raise EmptyProviderResponse(
                "Gemini returned no candidate responses.",
                provider=self.kind.value,
            )

        first = candidates[0]
        finish_reason = str(first.get("finishReason") or "").upper()
        if finish_reason in _BLOCKED_FINISH_REASONS:
            raise ContentBlocked(
                f"Gemini blocked output generation ({finish_reason}).",
                provider=self.kind.value,
            )

        parts = (first.get("content") or {}).get("parts") or []
        raw_text = "".join(
            str(part.get("text", "")) for part in parts if isinstance(part, dict)
        )
        validated = parse_and_validate_json(raw_text, response_model, provider=self.kind.value)

        usage_meta = payload.get("usageMetadata") or {}
        usage = TokenUsage(
            input_tokens=usage_meta.get("promptTokenCount"),
            output_tokens=usage_meta.get("candidatesTokenCount"),
            total_tokens=usage_meta.get("totalTokenCount"),
        )

        return AIResult(
            request_id=request.request_id,
            provider=self.kind,
            model=self.model_id,
            status="success",
            data=validated,
            usage=usage,
            latency_ms=latency_ms,
            fallback_used=False,
            retry_count=0,
            prompt_version=request.prompt_version,
        )

    def _raise_for_http_status(self, response: httpx.Response) -> None:
        code = response.status_code
        if code < 400:
            return
        if code in {401, 403}:
            raise AuthenticationFailure(
                "Gemini authentication failed. Check GEMINI_API_KEY.",
                provider=self.kind.value,
            )
        if code == 429:
            raise RateLimitExceeded(
                "Gemini rate limit exceeded.",
                provider=self.kind.value,
                retry_after_seconds=_parse_retry_after(response.headers.get("retry-after")),
            )
        if code == 404:
            raise UnsupportedModelCapability(
                f"Configured Gemini model '{self.model_id}' was not found.",
                provider=self.kind.value,
            )
        if code == 400:
            raise InvalidProviderRequest(
                "Gemini rejected the request payload or schema.",
                provider=self.kind.value,
            )
        if code in {500, 502, 503, 504}:
            raise ProviderUnavailable(
                f"Gemini service returned temporary HTTP {code}.",
                provider=self.kind.value,
            )
        raise UnexpectedProviderFailure(
            f"Gemini returned unexpected HTTP {code}.",
            provider=self.kind.value,
        )
