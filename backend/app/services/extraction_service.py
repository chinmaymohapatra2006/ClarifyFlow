"""Server-side orchestration service and temporary run store for Engine 1."""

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
from app.db.workflow_stores import SupabaseExtractionRunStore
from app.engines.extraction import ExtractionInput, RequirementExtractionEngine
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
from app.schemas.extraction import (
    Engine2HandoffPayload,
    ExtractionRunResult,
    build_engine2_handoff,
)

MAX_RUN_HISTORY_PER_PROJECT = 10


def _consume_unobserved_exception(fut: asyncio.Future[ExtractionRunResult]) -> None:
    if not fut.cancelled():
        fut.exception()


def _mark_run_stale(run: ExtractionRunResult, warning: str | None = None) -> ExtractionRunResult:
    stale_candidates = [
        cand.model_copy(update={"validation_outcome": "stale", "needs_human_review": True})
        for cand in run.candidates
    ]
    warnings = list(run.warnings)
    if warning:
        warnings = list(dict.fromkeys([*warnings, warning]))
    return run.model_copy(
        update={
            "is_stale": True,
            "extraction_status": "stale",
            "candidates": stale_candidates,
            "warnings": warnings,
        }
    )


class InMemoryExtractionRunStore:
    """Temporary session-scoped store holding historical extraction runs per owner/project."""

    def __init__(self) -> None:
        self._runs: dict[tuple[str, str], list[ExtractionRunResult]] = {}
        self._in_flight: dict[tuple[str, str, str], asyncio.Future[ExtractionRunResult]] = {}

    async def save_run(self, owner_id: str, run: ExtractionRunResult) -> None:
        key = (owner_id, run.project_id)
        history = self._runs.setdefault(key, [])
        history.append(deepcopy(run))
        if len(history) > MAX_RUN_HISTORY_PER_PROJECT:
            del history[:-MAX_RUN_HISTORY_PER_PROJECT]

    async def get_latest_run(
        self, owner_id: str, project_id: str
    ) -> ExtractionRunResult | None:
        history = self._runs.get((owner_id, project_id))
        if not history:
            return None
        return deepcopy(history[-1])

    async def get_run_history(
        self, owner_id: str, project_id: str
    ) -> list[ExtractionRunResult]:
        history = self._runs.get((owner_id, project_id), [])
        return [deepcopy(item) for item in history]

    def get_in_flight(
        self, owner_id: str, project_id: str, source_fingerprint: str
    ) -> asyncio.Future[ExtractionRunResult] | None:
        fut = self._in_flight.get((owner_id, project_id, source_fingerprint))
        if fut is not None and fut.done():
            self._in_flight.pop((owner_id, project_id, source_fingerprint), None)
            return None
        return fut

    def register_in_flight(
        self, owner_id: str, project_id: str, source_fingerprint: str
    ) -> asyncio.Future[ExtractionRunResult]:
        fut: asyncio.Future[ExtractionRunResult] = asyncio.get_running_loop().create_future()
        fut.add_done_callback(_consume_unobserved_exception)
        self._in_flight[(owner_id, project_id, source_fingerprint)] = fut
        return fut

    def clear_in_flight(
        self, owner_id: str, project_id: str, source_fingerprint: str
    ) -> None:
        self._in_flight.pop((owner_id, project_id, source_fingerprint), None)

    async def clear(self) -> None:
        self._runs.clear()
        self._in_flight.clear()


ExtractionRunStore = InMemoryExtractionRunStore | SupabaseExtractionRunStore


@lru_cache
def get_in_memory_extraction_run_store() -> InMemoryExtractionRunStore:
    """Return shared in-memory extraction run store."""
    return InMemoryExtractionRunStore()


def get_extraction_run_store(
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    repository: Annotated[ProjectRepository, Depends(get_project_repository)],
) -> ExtractionRunStore:
    """Return memory or RLS-enforced Supabase extraction run store."""
    if settings.storage_backend == "memory" or isinstance(
        repository, InMemoryProjectRepository
    ):
        return get_in_memory_extraction_run_store()

    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise RuntimeError("Supabase persistence configuration is incomplete.")

    return SupabaseExtractionRunStore(
        supabase_url=settings.supabase_url,
        publishable_key=settings.supabase_publishable_key,
        access_token=current_user.access_token,
        timeout_seconds=settings.supabase_timeout_seconds,
    )


class ExtractionService:
    """Authoritative backend service executing Engine 1 on authorized project sources."""

    def __init__(
        self,
        *,
        repository: ProjectRepository,
        provider_manager: AIProviderManager,
        run_store: ExtractionRunStore,
    ) -> None:
        self._repository = repository
        self._engine = RequirementExtractionEngine(provider_manager)
        self._run_store = run_store

    @staticmethod
    def _map_ai_error(exc: AIInfrastructureError) -> AppError:
        if isinstance(exc, RateLimitExceeded):
            return AppError(
                "Requirement extraction is temporarily rate-limited. "
                "Your project sources are preserved.",
                code=exc.code,
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        if isinstance(
            exc,
            ProviderUnavailable | ProviderTimeout | ProviderNotConfigured | AuthenticationFailure,
        ):
            return AppError(
                "Requirement extraction is temporarily unavailable. "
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
                "The AI provider returned malformed extraction output. "
                "Retry or check provider configuration.",
                code=exc.code,
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        if isinstance(exc, ContentBlocked):
            return AppError(
                "Extraction was blocked by the AI provider safety filter.",
                code=exc.code,
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        return AppError(
            "Unable to extract requirements right now. "
            "Your project information has been preserved.",
            code=exc.code,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    async def extract_for_project(
        self,
        project_id: str,
        *,
        owner_id: str,
    ) -> ExtractionRunResult:
        """Retrieve authorized sources, coalesce concurrent runs, detect mid-flight edits."""
        try:
            project = await self._repository.get_project(project_id, owner_id=owner_id)
        except RepositoryError as exc:
            raise AppError(
                "Unable to load project for extraction.",
                code="REPOSITORY_ERROR",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

        if project is None:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        initial_fingerprint = compute_source_fingerprint(project.sources)

        in_flight = self._run_store.get_in_flight(owner_id, project_id, initial_fingerprint)
        if in_flight is not None:
            shared_result = await asyncio.shield(in_flight)
            return shared_result.model_copy(update={"reused_in_flight": True})

        owner_future = self._run_store.register_in_flight(
            owner_id, project_id, initial_fingerprint
        )

        try:
            try:
                output = await self._engine.run(
                    ExtractionInput(
                        project_id=project.project_id,
                        project_category=project.category,
                        sources=project.sources,
                    )
                )
            except AIInfrastructureError as exc:
                mapped = self._map_ai_error(exc)
                if not owner_future.done():
                    owner_future.set_exception(mapped)
                raise mapped from exc

            run_result = output.to_run_result()

            try:
                post_project = await self._repository.get_project(project_id, owner_id=owner_id)
            except RepositoryError as exc:
                mapped_repo = AppError(
                    "Unable to verify project state after extraction.",
                    code="REPOSITORY_ERROR",
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )
                if not owner_future.done():
                    owner_future.set_exception(mapped_repo)
                raise mapped_repo from exc

            if post_project is None:
                missing_err = AppError(
                    f"Project '{project_id}' was deleted while extraction was running.",
                    code="PROJECT_NOT_FOUND",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
                if not owner_future.done():
                    owner_future.set_exception(missing_err)
                raise missing_err

            post_fingerprint = compute_source_fingerprint(post_project.sources)
            modified_mid_flight = (
                post_fingerprint != initial_fingerprint
                or post_project.revision != project.revision
            )
            if modified_mid_flight:
                run_result = _mark_run_stale(
                    run_result,
                    "Project sources were modified while extraction was running. "
                    "Re-run extraction to analyze the latest sources.",
                )
                await self._run_store.save_run(owner_id, run_result)
            else:
                await self._run_store.save_run(owner_id, run_result)
                if post_project.analysis_stale:
                    try:
                        await self._repository.update_project(
                            post_project.model_copy(update={"analysis_stale": False}),
                            owner_id=owner_id,
                        )
                    except RepositoryError:
                        pass

            if not owner_future.done():
                owner_future.set_result(run_result)
            return run_result
        except BaseException as exc:
            if not owner_future.done():
                if isinstance(exc, asyncio.CancelledError):
                    owner_future.cancel()
                else:
                    owner_future.set_exception(exc)
            raise
        finally:
            self._run_store.clear_in_flight(owner_id, project_id, initial_fingerprint)

    async def get_latest_extraction(
        self,
        project_id: str,
        *,
        owner_id: str,
    ) -> ExtractionRunResult:
        """Return latest extraction run and flag staleness if sources changed since run."""
        try:
            project = await self._repository.get_project(project_id, owner_id=owner_id)
        except RepositoryError as exc:
            raise AppError(
                "Unable to load project.",
                code="REPOSITORY_ERROR",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

        if project is None:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        run = await self._run_store.get_latest_run(owner_id, project_id)
        if run is None:
            raise AppError(
                f"No extraction run found for project '{project_id}'.",
                code="EXTRACTION_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        current_fp = compute_source_fingerprint(project.sources)
        if run.source_fingerprint != current_fp or project.analysis_stale:
            return _mark_run_stale(run)
        return run

    async def build_handoff_for_project(
        self,
        project_id: str,
        *,
        owner_id: str,
    ) -> Engine2HandoffPayload:
        """Build the validated Engine 2 handoff contract from the latest extraction run."""
        project = await self._repository.get_project(project_id, owner_id=owner_id)
        if project is None:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        latest_run = await self.get_latest_extraction(project_id, owner_id=owner_id)
        return build_engine2_handoff(latest_run, project.sources)
