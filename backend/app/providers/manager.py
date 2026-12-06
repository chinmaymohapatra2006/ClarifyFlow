"""Central AIProviderManager coordinating retries, controlled fallback, limits, and telemetry."""

import asyncio
import logging
import random
import time
from collections import deque
from datetime import UTC, datetime
from typing import TypeVar

from pydantic import BaseModel

from app.providers.base import AIProviderKind, StructuredAIProvider
from app.providers.contracts import AIRequest, AIResult, AITelemetryRecord
from app.providers.errors import (
    AIInfrastructureError,
    ProviderNotConfigured,
    StructuredOutputValidationFailure,
    UnexpectedProviderFailure,
    UnsupportedModelCapability,
    UsageLimitExceeded,
)

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class AIProviderManager:
    """Coordinates primary/fallback inference without engine-specific domain logic."""

    def __init__(
        self,
        *,
        providers: dict[AIProviderKind, StructuredAIProvider],
        primary_provider: AIProviderKind = AIProviderKind.GEMINI,
        fallback_provider: AIProviderKind | None = AIProviderKind.GROQ,
        enable_fallback: bool = True,
        mock_mode: bool = False,
        max_retries: int = 2,
        max_validation_retries: int = 1,
        base_backoff_seconds: float = 0.25,
        max_backoff_seconds: float = 4.0,
        max_input_chars: int = 80000,
        max_input_messages: int = 20,
        max_concurrent_requests: int = 3,
    ) -> None:
        self._providers = providers
        self._primary_provider = primary_provider
        self._fallback_provider = fallback_provider
        self._enable_fallback = enable_fallback
        self._mock_mode = mock_mode
        self._max_retries = max_retries
        self._max_validation_retries = max_validation_retries
        self._base_backoff = base_backoff_seconds
        self._max_backoff = max_backoff_seconds
        self._max_input_chars = max_input_chars
        self._max_input_messages = max_input_messages
        self._semaphore = asyncio.Semaphore(max_concurrent_requests)
        self._telemetry: deque[AITelemetryRecord] = deque(maxlen=200)

    @property
    def recent_telemetry(self) -> list[AITelemetryRecord]:
        """Return sanitized operational telemetry records."""
        return list(self._telemetry)

    def _enforce_input_limits(self, request: AIRequest) -> None:
        if len(request.input_messages) > self._max_input_messages:
            raise UsageLimitExceeded(
                f"Request exceeds maximum input message count ({self._max_input_messages})."
            )
        total_chars = len(request.system_instructions) + sum(
            len(msg.content) for msg in request.input_messages
        )
        if total_chars > self._max_input_chars:
            raise UsageLimitExceeded(
                f"Request exceeds maximum input character budget ({self._max_input_chars})."
            )

    def _resolve_primary_kind(self, request: AIRequest) -> AIProviderKind:
        if self._mock_mode:
            return AIProviderKind.MOCK
        return request.provider_preference or self._primary_provider

    def _compute_delay(self, attempt: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return min(retry_after, self._max_backoff)
        exp = self._base_backoff * (2**attempt)
        jitter = random.uniform(0.0, self._base_backoff * 0.5)
        return min(exp + jitter, self._max_backoff)

    async def _invoke_with_retries(
        self,
        provider: StructuredAIProvider,
        request: AIRequest,
        response_model: type[T],
    ) -> tuple[AIResult[T], int]:
        if not provider.supports_schema(response_model):
            raise UnsupportedModelCapability(
                f"Provider '{provider.kind.value}' model '{provider.model_id}' does not support "
                f"schema '{response_model.__name__}'.",
                provider=provider.kind.value,
            )

        attempts = 0
        validation_attempts = 0
        while True:
            try:
                result = await provider.generate_structured(request, response_model)
                return result, attempts
            except StructuredOutputValidationFailure as exc:
                if validation_attempts < self._max_validation_retries:
                    validation_attempts += 1
                    attempts += 1
                    continue
                exc.retry_count = attempts  # type: ignore[attr-defined]
                raise
            except AIInfrastructureError as exc:
                if exc.retryable and attempts < self._max_retries:
                    delay = self._compute_delay(attempts, exc.retry_after_seconds)
                    attempts += 1
                    if delay > 0:
                        await asyncio.sleep(delay)
                    continue
                exc.retry_count = attempts  # type: ignore[attr-defined]
                raise
            except Exception as exc:
                wrapped = UnexpectedProviderFailure(
                    f"Unexpected error from provider '{provider.kind.value}': "
                    f"{type(exc).__name__}.",
                    provider=provider.kind.value,
                )
                wrapped.retry_count = attempts  # type: ignore[attr-defined]
                raise wrapped from exc

    async def execute_structured(
        self,
        request: AIRequest,
        response_model: type[T],
    ) -> AIResult[T]:
        """Validate request limits, run inference with bounded retries/fallback, and log safely."""
        started_at = datetime.now(UTC)
        started_mono = time.monotonic()

        self._enforce_input_limits(request)

        primary_kind = self._resolve_primary_kind(request)
        primary = self._providers.get(primary_kind)
        if primary is None:
            raise ProviderNotConfigured(
                f"Primary provider '{primary_kind.value}' is not registered.",
                provider=primary_kind.value,
            )

        total_retries = 0
        fallback_used = False
        used_provider = primary_kind
        used_model = primary.model_id

        async with self._semaphore:
            try:
                result, retries = await self._invoke_with_retries(primary, request, response_model)
                total_retries += retries
                final_result = result.model_copy(
                    update={"retry_count": total_retries, "fallback_used": False}
                )
            except AIInfrastructureError as primary_exc:
                total_retries += int(getattr(primary_exc, "retry_count", 0))
                should_fallback = (
                    not self._mock_mode
                    and self._enable_fallback
                    and self._fallback_provider is not None
                    and self._fallback_provider != primary_kind
                    and primary_exc.fallback_eligible
                )

                if not should_fallback or self._fallback_provider is None:
                    self._record_telemetry(
                        request=request,
                        provider=used_provider,
                        model=used_model,
                        started_at=started_at,
                        started_mono=started_mono,
                        success=False,
                        error_category=primary_exc.code,
                        retry_count=total_retries,
                        fallback_used=False,
                    )
                    raise

                fallback = self._providers.get(self._fallback_provider)
                if fallback is None:
                    self._record_telemetry(
                        request=request,
                        provider=used_provider,
                        model=used_model,
                        started_at=started_at,
                        started_mono=started_mono,
                        success=False,
                        error_category=primary_exc.code,
                        retry_count=total_retries,
                        fallback_used=False,
                    )
                    raise primary_exc from None

                fallback_used = True
                used_provider = fallback.kind
                used_model = fallback.model_id

                try:
                    fb_result, fb_retries = await self._invoke_with_retries(
                        fallback, request, response_model
                    )
                    total_retries += fb_retries
                    final_result = fb_result.model_copy(
                        update={"retry_count": total_retries, "fallback_used": True}
                    )
                except ProviderNotConfigured:
                    # Fallback has no API key configured -> surface original primary failure
                    self._record_telemetry(
                        request=request,
                        provider=primary_kind,
                        model=primary.model_id,
                        started_at=started_at,
                        started_mono=started_mono,
                        success=False,
                        error_category=primary_exc.code,
                        retry_count=total_retries,
                        fallback_used=False,
                    )
                    raise primary_exc from None
                except AIInfrastructureError as fb_exc:
                    total_retries += int(getattr(fb_exc, "retry_count", 0))
                    self._record_telemetry(
                        request=request,
                        provider=used_provider,
                        model=used_model,
                        started_at=started_at,
                        started_mono=started_mono,
                        success=False,
                        error_category=fb_exc.code,
                        retry_count=total_retries,
                        fallback_used=True,
                    )
                    raise

        self._record_telemetry(
            request=request,
            provider=final_result.provider,
            model=final_result.model,
            started_at=started_at,
            started_mono=started_mono,
            success=True,
            error_category=None,
            retry_count=total_retries,
            fallback_used=fallback_used,
            input_tokens=final_result.usage.input_tokens,
            output_tokens=final_result.usage.output_tokens,
        )
        return final_result

    def _record_telemetry(
        self,
        *,
        request: AIRequest,
        provider: AIProviderKind | None,
        model: str | None,
        started_at: datetime,
        started_mono: float,
        success: bool,
        error_category: str | None,
        retry_count: int,
        fallback_used: bool,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> None:
        latency_ms = max(0, int((time.monotonic() - started_mono) * 1000))
        record = AITelemetryRecord(
            request_id=request.request_id,
            engine_name=request.engine_name,
            task_name=request.task_name,
            provider=provider,
            model=model,
            prompt_version=request.prompt_version,
            started_at=started_at,
            completed_at=datetime.now(UTC),
            latency_ms=latency_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            success=success,
            error_category=error_category,
            retry_count=retry_count,
            fallback_used=fallback_used,
        )
        self._telemetry.append(record)
        logger.info(
            "AI request completed request_id=%s engine=%s provider=%s "
            "success=%s error=%s fallback=%s latency_ms=%s",
            record.request_id,
            record.engine_name.value,
            record.provider.value if record.provider else "none",
            record.success,
            record.error_category or "none",
            record.fallback_used,
            record.latency_ms,
        )
