"""Groq structured-output provider adapter via OpenAI-compatible Chat Completions REST API."""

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
    InvalidProviderRequest,
    ProviderNotConfigured,
    ProviderTimeout,
    ProviderUnavailable,
    RateLimitExceeded,
    UnexpectedProviderFailure,
    UnsupportedModelCapability,
)
from app.providers.structured_output import parse_and_validate_json, to_groq_strict_json_schema

T = TypeVar("T", bound=BaseModel)

_GROQ_BASE_URL = "https://api.groq.com/openai/v1"

# Verified Groq models supporting strict json_schema constrained decoding
SUPPORTED_GROQ_STRICT_JSON_MODELS = frozenset(
    {
        "meta-llama/llama-4-scout-17b-16e-instruct",
        "meta-llama/llama-4-maverick-17b-128e-instruct",
        "moonshotai/kimi-k2-instruct",
        "openai/gpt-oss-20b",
        "openai/gpt-oss-120b",
    }
)


def _parse_retry_after(header_val: str | None) -> float | None:
    if not header_val:
        return None
    try:
        parsed = float(header_val.strip())
        return parsed if parsed >= 0 else None
    except ValueError:
        return None


class GroqProvider:
    """Async adapter for Groq Chat Completions with strict json_schema verification."""

    kind = AIProviderKind.GROQ

    def __init__(
        self,
        *,
        api_key: str | None,
        model_id: str = "meta-llama/llama-4-scout-17b-16e-instruct",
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
        if self.model_id not in SUPPORTED_GROQ_STRICT_JSON_MODELS:
            return False
        try:
            to_groq_strict_json_schema(response_model)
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
                "Groq API key is not configured.",
                provider=self.kind.value,
            )

        if self.model_id not in SUPPORTED_GROQ_STRICT_JSON_MODELS:
            raise UnsupportedModelCapability(
                f"Groq model '{self.model_id}' does not support strict json_schema output.",
                provider=self.kind.value,
            )

        strict_schema = to_groq_strict_json_schema(response_model)
        timeout = request.timeout_seconds or self._default_timeout
        max_tokens = request.max_output_tokens or self._default_max_output_tokens

        messages: list[dict[str, str]] = [
            {"role": "system", "content": request.system_instructions},
            *[
                {"role": "user", "content": msg.content}
                for msg in request.input_messages
            ],
        ]

        body: dict[str, Any] = {
            "model": self.model_id,
            "messages": messages,
            "temperature": request.temperature,
            "max_tokens": max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": response_model.__name__,
                    "strict": True,
                    "schema": strict_schema,
                },
            },
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        started = time.monotonic()
        try:
            if self._transport is not None:
                async with httpx.AsyncClient(
                    base_url=_GROQ_BASE_URL,
                    timeout=timeout,
                    transport=self._transport,
                ) as client:
                    response = await client.post("/chat/completions", headers=headers, json=body)
            else:
                client = get_shared_async_client(
                    "groq",
                    base_url=_GROQ_BASE_URL,
                    timeout_seconds=timeout,
                )
                response = await client.post(
                    "/chat/completions", headers=headers, json=body, timeout=timeout
                )
        except httpx.TimeoutException as exc:
            raise ProviderTimeout(
                "Groq request timed out.",
                provider=self.kind.value,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(
                f"Unable to reach Groq API ({type(exc).__name__}).",
                provider=self.kind.value,
            ) from exc

        latency_ms = max(0, int((time.monotonic() - started) * 1000))
        self._raise_for_http_status(response)

        try:
            payload = response.json()
        except ValueError as exc:
            raise UnexpectedProviderFailure(
                "Groq returned a non-JSON HTTP payload.",
                provider=self.kind.value,
            ) from exc

        choices = payload.get("choices") or []
        if not choices:
            raise ProviderUnavailable(
                "Groq returned no completion choices.",
                provider=self.kind.value,
            )

        first = choices[0]
        if first.get("finish_reason") == "content_filter":
            raise ContentBlocked(
                "Groq blocked output due to content filter.",
                provider=self.kind.value,
            )

        raw_text = (first.get("message") or {}).get("content")
        validated = parse_and_validate_json(raw_text, response_model, provider=self.kind.value)

        usage_meta = payload.get("usage") or {}
        usage = TokenUsage(
            input_tokens=usage_meta.get("prompt_tokens"),
            output_tokens=usage_meta.get("completion_tokens"),
            total_tokens=usage_meta.get("total_tokens"),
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
                "Groq authentication failed. Check GROQ_API_KEY.",
                provider=self.kind.value,
            )
        if code == 429:
            raise RateLimitExceeded(
                "Groq rate limit exceeded.",
                provider=self.kind.value,
                retry_after_seconds=_parse_retry_after(response.headers.get("retry-after")),
            )
        if code == 404:
            raise UnsupportedModelCapability(
                f"Configured Groq model '{self.model_id}' was not found.",
                provider=self.kind.value,
            )
        if code == 400:
            raise InvalidProviderRequest(
                "Groq rejected the request payload or strict schema.",
                provider=self.kind.value,
            )
        if code in {500, 502, 503, 504}:
            raise ProviderUnavailable(
                f"Groq service returned temporary HTTP {code}.",
                provider=self.kind.value,
            )
        raise UnexpectedProviderFailure(
            f"Groq returned unexpected HTTP {code}.",
            provider=self.kind.value,
        )
