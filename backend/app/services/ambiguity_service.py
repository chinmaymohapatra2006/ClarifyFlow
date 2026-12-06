"""Server-side orchestration service and temporary run store for Engine 2."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, status

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.db.base import ProjectRepository, RepositoryError
from app.db.dependencies import get_project_repository
from app.db.memory import InMemoryProjectRepository
from app.db.workflow_stores import SupabaseAmbiguityRunStore
from app.engines.ambiguity import AmbiguityDetectionEngine, AmbiguityInput
from app.engines.extraction_prep import compute_source_fingerprint
from app.providers.errors import (
    AIInfrastructureError,
    AuthenticationFailure,
    ContentBlocked,
    ProviderNotConfigured,
    ProviderTimeout,
    ProviderUnavailable,
    RateLimitExceeded,
    StructuredOutputValidationFailure,
    UsageLimitExceeded,
)
from app.providers.manager import AIProviderManager
from app.schemas.ambiguity import (
    AmbiguityAnalysisResult,
    Engine3HandoffPayload,
    build_engine3_handoff,
)
from app.schemas.extraction import build_engine2_handoff
from app.services.extraction_service import ExtractionRunStore

MAX_AMBIGUITY_HISTORY_PER_PROJECT = 10


def _consume_unobserved_exception(fut: asyncio.Future[AmbiguityAnalysisResult]) -> None:
    if not fut.cancelled():
        fut.exception()


def _mark_analysis_stale(
    run: AmbiguityAnalysisResult, warning: str | None = None
) -> AmbiguityAnalysisResult:
    warnings = list(run.warnings)
    if warning:
        warnings = list(dict.fromkeys([*warnings, warning]))
    return run.model_copy(
        update={
            "is_stale": True,
            "analysis_status": "stale",
            "warnings": warnings,
        }
    )


class InMemoryAmbiguityRunStore:
    """Temporary session-scoped store holding historical Engine 2 analyses per owner/project."""

    def __init__(self) -> None:
        self._runs: dict[tuple[str, str], list[AmbiguityAnalysisResult]] = {}
        self._in_flight: dict[
            tuple[str, str, str, str], asyncio.Future[AmbiguityAnalysisResult]
        ] = {}

    async def save_run(self, owner_id: str, run: AmbiguityAnalysisResult) -> None:
        key = (owner_id, run.project_id)
        history = self._runs.setdefault(key, [])
        history.append(deepcopy(run))
        if len(history) > MAX_AMBIGUITY_HISTORY_PER_PROJECT:
            del history[:-MAX_AMBIGUITY_HISTORY_PER_PROJECT]

    async def get_latest_run(
        self, owner_id: str, project_id: str
    ) -> AmbiguityAnalysisResult | None:
        history = self._runs.get((owner_id, project_id))
        if not history:
            return None
        return deepcopy(history[-1])

    async def get_run_history(
        self, owner_id: str, project_id: str
    ) -> list[AmbiguityAnalysisResult]:
        history = self._runs.get((owner_id, project_id), [])
        return [deepcopy(item) for item in history]

    def get_in_flight(
        self,
        owner_id: str,
        project_id: str,
        extraction_run_id: str,
        source_fingerprint: str,
    ) -> asyncio.Future[AmbiguityAnalysisResult] | None:
        key = (owner_id, project_id, extraction_run_id, source_fingerprint)
        fut = self._in_flight.get(key)
        if fut is not None and fut.done():
            self._in_flight.pop(key, None)
            return None
        return fut

    def register_in_flight(
        self,
        owner_id: str,
        project_id: str,
        extraction_run_id: str,
        source_fingerprint: str,
    ) -> asyncio.Future[AmbiguityAnalysisResult]:
        key = (owner_id, project_id, extraction_run_id, source_fingerprint)
        fut: asyncio.Future[AmbiguityAnalysisResult] = (
            asyncio.get_running_loop().create_future()
        )
        fut.add_done_callback(_consume_unobserved_exception)
        self._in_flight[key] = fut
        return fut

    def clear_in_flight(
        self,
        owner_id: str,
        project_id: str,
        extraction_run_id: str,
        source_fingerprint: str,
    ) -> None:
        self._in_flight.pop((owner_id, project_id, extraction_run_id, source_fingerprint), None)

    async def clear(self) -> None:
        self._runs.clear()
        self._in_flight.clear()


AmbiguityRunStore = InMemoryAmbiguityRunStore | SupabaseAmbiguityRunStore


@lru_cache
def get_in_memory_ambiguity_run_store() -> InMemoryAmbiguityRunStore:
    """Return shared in-memory ambiguity analysis store."""
    return InMemoryAmbiguityRunStore()


def get_ambiguity_run_store(
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    repository: Annotated[ProjectRepository, Depends(get_project_repository)],
) -> AmbiguityRunStore:
    """Return memory or RLS-enforced Supabase ambiguity run store."""
    if settings.storage_backend == "memory" or isinstance(
        repository, InMemoryProjectRepository
    ):
        return get_in_memory_ambiguity_run_store()

    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise RuntimeError("Supabase persistence configuration is incomplete.")

    return SupabaseAmbiguityRunStore(
        supabase_url=settings.supabase_url,
        publishable_key=settings.supabase_publishable_key,
        access_token=current_user.access_token,
        timeout_seconds=settings.supabase_timeout_seconds,
    )


class AmbiguityService:
    """Authoritative backend service executing Engine 2 on validated Engine 1 runs."""

    def __init__(
        self,
        *,
        repository: ProjectRepository,
        extraction_run_store: ExtractionRunStore,
        provider_manager: AIProviderManager,
        ambiguity_run_store: AmbiguityRunStore,
    ) -> None:
        self._repository = repository
        self._extraction_run_store = extraction_run_store
        self._engine = AmbiguityDetectionEngine(provider_manager)
        self._ambiguity_run_store = ambiguity_run_store

    @staticmethod
    def _map_ai_error(exc: AIInfrastructureError) -> AppError:
        if isinstance(exc, RateLimitExceeded):
            return AppError(
                "Ambiguity analysis is temporarily rate-limited. "
                "Your project data and extracted requirements are preserved.",
                code=exc.code,
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        if isinstance(
            exc,
            ProviderUnavailable | ProviderTimeout | ProviderNotConfigured | AuthenticationFailure,
        ):
            return AppError(
                "Ambiguity analysis is temporarily unavailable. "
                "Your project information has been preserved.",
                code=exc.code,
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if isinstance(exc, UsageLimitExceeded):
            return AppError(
                exc.message,
                code=exc.code,
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        if isinstance(exc, StructuredOutputValidationFailure):
            return AppError(
                "The AI provider returned malformed ambiguity analysis output. "
                "Retry or check provider configuration.",
                code=exc.code,
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        if isinstance(exc, ContentBlocked):
            return AppError(
                "Ambiguity analysis was blocked by the AI provider safety filter.",
                code=exc.code,
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        return AppError(
            "Unable to analyze ambiguities right now. Your project data has been preserved.",
            code=exc.code,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    async def analyze_project_ambiguity(
        self,
        project_id: str,
        *,
        owner_id: str,
    ) -> AmbiguityAnalysisResult:
        """Validate latest extraction run, run Engine 2, and store reviewable results."""
        try:
            project = await self._repository.get_project(project_id, owner_id=owner_id)
        except RepositoryError as exc:
            raise AppError(
                "Unable to load project for ambiguity analysis.",
                code="REPOSITORY_ERROR",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

        if project is None:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        latest_extraction = await self._extraction_run_store.get_latest_run(owner_id, project_id)
        if latest_extraction is None:
            raise AppError(
                "Run requirement extraction (Engine 1) before running ambiguity analysis.",
                code="EXTRACTION_REQUIRED",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        current_fp = compute_source_fingerprint(project.sources)
        if (
            latest_extraction.is_stale
            or latest_extraction.source_fingerprint != current_fp
            or project.analysis_stale
        ):
            raise AppError(
                "Extracted requirements are stale relative to current sources. "
                "Re-run requirement extraction before running ambiguity analysis.",
                code="STALE_EXTRACTION_INPUT",
                status_code=status.HTTP_409_CONFLICT,
            )

        handoff = build_engine2_handoff(latest_extraction, project.sources)
        if not handoff.candidates:
            raise AppError(
                "Cannot run ambiguity analysis without extracted candidate requirements.",
                code="EMPTY_EXTRACTION_CANDIDATES",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        in_flight = self._ambiguity_run_store.get_in_flight(
            owner_id, project_id, latest_extraction.run_id, current_fp
        )
        if in_flight is not None:
            shared = await asyncio.shield(in_flight)
            return shared.model_copy(update={"reused_in_flight": True})

        owner_future = self._ambiguity_run_store.register_in_flight(
            owner_id, project_id, latest_extraction.run_id, current_fp
        )

        try:
            try:
                output = await self._engine.run(
                    AmbiguityInput(
                        project_id=project.project_id,
                        project_category=project.category,
                        sources=project.sources,
                        extraction_handoff=handoff,
                    )
                )
            except AIInfrastructureError as exc:
                mapped = self._map_ai_error(exc)
                if not owner_future.done():
                    owner_future.set_exception(mapped)
                raise mapped from exc

            result = output.to_analysis_result()

            post_project = await self._repository.get_project(project_id, owner_id=owner_id)
            if post_project is None:
                missing_err = AppError(
                    f"Project '{project_id}' was deleted while analysis was running.",
                    code="PROJECT_NOT_FOUND",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
                if not owner_future.done():
                    owner_future.set_exception(missing_err)
                raise missing_err

            post_fp = compute_source_fingerprint(post_project.sources)
            if post_fp != current_fp or post_project.revision != project.revision:
                result = _mark_analysis_stale(
                    result,
                    "Project sources were modified while ambiguity analysis was running. "
                    "Re-run extraction and analysis to refresh.",
                )

            await self._ambiguity_run_store.save_run(owner_id, result)
            if not owner_future.done():
                owner_future.set_result(result)
            return result
        except BaseException as exc:
            if not owner_future.done():
                if isinstance(exc, asyncio.CancelledError):
                    owner_future.cancel()
                else:
                    owner_future.set_exception(exc)
            raise
        finally:
            self._ambiguity_run_store.clear_in_flight(
                owner_id, project_id, latest_extraction.run_id, current_fp
            )

    async def get_latest_ambiguity_analysis(
        self,
        project_id: str,
        *,
        owner_id: str,
    ) -> AmbiguityAnalysisResult:
        """Return latest Engine 2 analysis run and flag staleness if sources changed."""
        project = await self._repository.get_project(project_id, owner_id=owner_id)
        if project is None:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        analysis = await self._ambiguity_run_store.get_latest_run(owner_id, project_id)
        if analysis is None:
            raise AppError(
                f"No ambiguity analysis found for project '{project_id}'.",
                code="AMBIGUITY_ANALYSIS_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        current_fp = compute_source_fingerprint(project.sources)
        latest_extraction = await self._extraction_run_store.get_latest_run(owner_id, project_id)
        if (
            analysis.source_fingerprint != current_fp
            or project.analysis_stale
            or (
                latest_extraction is not None
                and latest_extraction.run_id != analysis.extraction_run_id
            )
        ):
            return _mark_analysis_stale(analysis)

        return analysis

    async def build_handoff_for_project(
        self,
        project_id: str,
        *,
        owner_id: str,
    ) -> Engine3HandoffPayload:
        """Build a validated Engine 3 handoff contract from the latest Engine 2 run."""
        latest = await self.get_latest_ambiguity_analysis(project_id, owner_id=owner_id)
        return build_engine3_handoff(latest)
