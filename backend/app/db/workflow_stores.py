"""RLS-enforced Supabase PostgreSQL adapters for Engine 1, Engine 2, and workflow ledger."""

from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict
from copy import deepcopy
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any
from uuid import uuid4

import httpx
from fastapi import status

from app.core.exceptions import AppError
from app.core.http_clients import open_supabase_rest_client
from app.db.base import (
    RepositoryError,
    RepositoryUnavailableError,
    raise_for_postgrest_error,
)
from app.schemas.ambiguity import AmbiguityAnalysisResult
from app.schemas.extraction import ExtractionRunResult
from app.schemas.workflow import WorkflowRunRecord, WorkflowStageId

logger = logging.getLogger(__name__)

_SUPABASE_STORAGE_NOTICE = (
    "Persisted in Supabase PostgreSQL with project-owner Row Level Security."
)
_MAX_COORDINATOR_HISTORY = 5000


def _consume_future_exc(fut: asyncio.Future[Any]) -> None:
    if not fut.cancelled():
        fut.exception()


class _SharedFlightCoordinator:
    """Process-local single-flight future coordinator for in-flight AI deduplication."""

    def __init__(self) -> None:
        self._in_flight: dict[tuple[str, ...], asyncio.Future[Any]] = {}
        self._stage_in_flight: dict[
            tuple[str, str, str, str, int, bool, bool],
            asyncio.Future[tuple[str | None, object]],
        ] = {}
        self._active_lock = asyncio.Lock()
        self._active_ops: dict[tuple[str, str], tuple[WorkflowStageId, str, str, datetime]] = {}
        self._completed_ops: OrderedDict[str, None] = OrderedDict()
        self._started_at_cache: OrderedDict[str, datetime] = OrderedDict()

    def get_future(self, key: tuple[str, ...]) -> asyncio.Future[Any] | None:
        fut = self._in_flight.get(key)
        if fut is not None and fut.done():
            self._in_flight.pop(key, None)
            return None
        return fut

    def register_future(self, key: tuple[str, ...]) -> asyncio.Future[Any]:
        fut: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        fut.add_done_callback(_consume_future_exc)
        self._in_flight[key] = fut
        return fut

    def clear_future(self, key: tuple[str, ...]) -> None:
        self._in_flight.pop(key, None)

    def get_stage_future(
        self, key: tuple[str, str, str, str, int, bool, bool]
    ) -> asyncio.Future[tuple[str | None, object]] | None:
        fut = self._stage_in_flight.get(key)
        if fut is not None and fut.done():
            self._stage_in_flight.pop(key, None)
            return None
        return fut

    def register_stage_future(
        self, key: tuple[str, str, str, str, int, bool, bool]
    ) -> asyncio.Future[tuple[str | None, object]]:
        fut: asyncio.Future[tuple[str | None, object]] = (
            asyncio.get_running_loop().create_future()
        )
        fut.add_done_callback(_consume_future_exc)
        self._stage_in_flight[key] = fut
        return fut

    def clear_stage_future(
        self,
        key: tuple[str, str, str, str, int, bool, bool],
        expected: asyncio.Future[tuple[str | None, object]],
    ) -> None:
        if self._stage_in_flight.get(key) is expected:
            self._stage_in_flight.pop(key, None)

    def mark_completed_op(self, op_id: str) -> bool:
        """Record completed op_id in a bounded LRU set; return False if already recorded."""
        if op_id in self._completed_ops:
            self._completed_ops.move_to_end(op_id)
            return False
        self._completed_ops[op_id] = None
        while len(self._completed_ops) > _MAX_COORDINATOR_HISTORY:
            self._completed_ops.popitem(last=False)
        return True

    def is_op_completed(self, op_id: str) -> bool:
        return op_id in self._completed_ops

    def record_started_at(self, op_id: str, started_at: datetime) -> None:
        self._started_at_cache[op_id] = started_at
        self._started_at_cache.move_to_end(op_id)
        while len(self._started_at_cache) > _MAX_COORDINATOR_HISTORY:
            self._started_at_cache.popitem(last=False)

    def pop_started_at(self, op_id: str) -> datetime | None:
        return self._started_at_cache.pop(op_id, None)


@lru_cache
def get_shared_workflow_coordinator() -> _SharedFlightCoordinator:
    """Return shared process-level flight & short active-operation coordinator."""
    return _SharedFlightCoordinator()


class _BaseSupabasePostgrestAdapter:
    """Shared caller-JWT PostgREST client & error mapping (never uses service-role key)."""

    def __init__(
        self,
        *,
        supabase_url: str,
        publishable_key: str,
        access_token: str,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._rest_base = f"{supabase_url.rstrip('/')}/rest/v1"
        self._headers = {
            "apikey": publishable_key,
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    def _client(self):  # type: ignore[no-untyped-def]
        return open_supabase_rest_client(
            rest_url=self._rest_base,
            headers=self._headers,
            timeout_seconds=self._timeout_seconds,
            transport=self._transport,
        )

    @staticmethod
    def _raise_for_postgrest_error(response: httpx.Response, label: str) -> None:
        raise_for_postgrest_error(response, resource=label)


class SupabaseExtractionRunStore(_BaseSupabasePostgrestAdapter):
    """RLS-enforced PostgreSQL persistence store for Engine 1 extraction runs."""

    def __init__(
        self,
        *,
        supabase_url: str,
        publishable_key: str,
        access_token: str,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
        coordinator: _SharedFlightCoordinator | None = None,
    ) -> None:
        super().__init__(
            supabase_url=supabase_url,
            publishable_key=publishable_key,
            access_token=access_token,
            timeout_seconds=timeout_seconds,
            transport=transport,
        )
        self._coordinator = coordinator or get_shared_workflow_coordinator()

    @staticmethod
    def _row_to_run(row: dict[str, Any]) -> ExtractionRunResult:
        run = ExtractionRunResult.model_validate(row["run_payload"])
        is_stale = bool(row.get("is_stale", run.is_stale))
        ext_status = "stale" if is_stale else run.extraction_status
        candidates = (
            [
                c.model_copy(update={"validation_outcome": "stale", "needs_human_review": True})
                for c in run.candidates
            ]
            if is_stale and not run.is_stale
            else run.candidates
        )
        return run.model_copy(
            update={
                "is_stale": is_stale,
                "extraction_status": ext_status,
                "candidates": candidates,
                "storage_notice": _SUPABASE_STORAGE_NOTICE,
            }
        )

    async def save_run(self, owner_id: str, run: ExtractionRunResult) -> None:
        stored_run = run.model_copy(update={"storage_notice": _SUPABASE_STORAGE_NOTICE})
        row = {
            "id": stored_run.run_id,
            "project_id": stored_run.project_id,
            "extraction_status": stored_run.extraction_status,
            "source_fingerprint": stored_run.source_fingerprint,
            "is_stale": stored_run.is_stale,
            "provider": str(stored_run.provider),
            "model": stored_run.model,
            "prompt_version": stored_run.prompt_version,
            "run_payload": stored_run.model_dump(mode="json"),
            "created_by": owner_id if len(owner_id) == 36 and "-" in owner_id else None,
            "created_at": stored_run.created_at.isoformat(),
        }
        try:
            async with self._client() as client:
                res = await client.post(
                    "/extraction_runs",
                    headers={"Prefer": "return=minimal"},
                    json=row,
                )
                self._raise_for_postgrest_error(res, "extraction run")
        except httpx.HTTPError as exc:
            logger.warning("Supabase save extraction run network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def get_latest_run(
        self, owner_id: str, project_id: str
    ) -> ExtractionRunResult | None:
        try:
            async with self._client() as client:
                res = await client.get(
                    "/extraction_runs",
                    params={
                        "project_id": f"eq.{project_id}",
                        "order": "created_at.desc",
                        "limit": "1",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(res, "extraction run")
                rows = res.json()
                return self._row_to_run(rows[0]) if rows else None
        except httpx.HTTPError as exc:
            logger.warning("Supabase get extraction run network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def get_run_history(
        self, owner_id: str, project_id: str
    ) -> list[ExtractionRunResult]:
        try:
            async with self._client() as client:
                res = await client.get(
                    "/extraction_runs",
                    params={
                        "project_id": f"eq.{project_id}",
                        "order": "created_at.asc",
                        "limit": "10",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(res, "extraction run history")
                return [self._row_to_run(r) for r in res.json()]
        except httpx.HTTPError as exc:
            logger.warning("Supabase extraction history network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    def get_in_flight(
        self, owner_id: str, project_id: str, source_fingerprint: str
    ) -> asyncio.Future[ExtractionRunResult] | None:
        return self._coordinator.get_future(("e1", owner_id, project_id, source_fingerprint))

    def register_in_flight(
        self, owner_id: str, project_id: str, source_fingerprint: str
    ) -> asyncio.Future[ExtractionRunResult]:
        return self._coordinator.register_future(("e1", owner_id, project_id, source_fingerprint))

    def clear_in_flight(
        self, owner_id: str, project_id: str, source_fingerprint: str
    ) -> None:
        self._coordinator.clear_future(("e1", owner_id, project_id, source_fingerprint))


class SupabaseAmbiguityRunStore(_BaseSupabasePostgrestAdapter):
    """RLS-enforced PostgreSQL persistence store for Engine 2 ambiguity runs."""

    def __init__(
        self,
        *,
        supabase_url: str,
        publishable_key: str,
        access_token: str,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
        coordinator: _SharedFlightCoordinator | None = None,
    ) -> None:
        super().__init__(
            supabase_url=supabase_url,
            publishable_key=publishable_key,
            access_token=access_token,
            timeout_seconds=timeout_seconds,
            transport=transport,
        )
        self._coordinator = coordinator or get_shared_workflow_coordinator()

    @staticmethod
    def _row_to_run(row: dict[str, Any]) -> AmbiguityAnalysisResult:
        run = AmbiguityAnalysisResult.model_validate(row["run_payload"])
        is_stale = bool(row.get("is_stale", run.is_stale))
        return run.model_copy(
            update={
                "is_stale": is_stale,
                "analysis_status": "stale" if is_stale else run.analysis_status,
                "storage_notice": _SUPABASE_STORAGE_NOTICE,
            }
        )

    async def save_run(self, owner_id: str, run: AmbiguityAnalysisResult) -> None:
        stored_run = run.model_copy(update={"storage_notice": _SUPABASE_STORAGE_NOTICE})
        row = {
            "id": stored_run.analysis_id,
            "project_id": stored_run.project_id,
            "extraction_run_id": stored_run.extraction_run_id,
            "analysis_status": stored_run.analysis_status,
            "source_fingerprint": stored_run.source_fingerprint,
            "is_stale": stored_run.is_stale,
            "provider": str(stored_run.provider),
            "model": stored_run.model,
            "prompt_version": stored_run.prompt_version,
            "run_payload": stored_run.model_dump(mode="json"),
            "created_by": owner_id if len(owner_id) == 36 and "-" in owner_id else None,
            "created_at": stored_run.created_at.isoformat(),
        }
        try:
            async with self._client() as client:
                res = await client.post(
                    "/ambiguity_runs",
                    headers={"Prefer": "return=minimal"},
                    json=row,
                )
                self._raise_for_postgrest_error(res, "ambiguity run")
        except httpx.HTTPError as exc:
            logger.warning("Supabase save ambiguity run network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def get_latest_run(
        self, owner_id: str, project_id: str
    ) -> AmbiguityAnalysisResult | None:
        try:
            async with self._client() as client:
                res = await client.get(
                    "/ambiguity_runs",
                    params={
                        "project_id": f"eq.{project_id}",
                        "order": "created_at.desc",
                        "limit": "1",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(res, "ambiguity run")
                rows = res.json()
                return self._row_to_run(rows[0]) if rows else None
        except httpx.HTTPError as exc:
            logger.warning("Supabase get ambiguity run network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def get_run_history(
        self, owner_id: str, project_id: str
    ) -> list[AmbiguityAnalysisResult]:
        try:
            async with self._client() as client:
                res = await client.get(
                    "/ambiguity_runs",
                    params={
                        "project_id": f"eq.{project_id}",
                        "order": "created_at.asc",
                        "limit": "10",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(res, "ambiguity run history")
                return [self._row_to_run(r) for r in res.json()]
        except httpx.HTTPError as exc:
            logger.warning("Supabase ambiguity history network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    def get_in_flight(
        self,
        owner_id: str,
        project_id: str,
        extraction_run_id: str,
        source_fingerprint: str,
    ) -> asyncio.Future[AmbiguityAnalysisResult] | None:
        return self._coordinator.get_future(
            ("e2", owner_id, project_id, extraction_run_id, source_fingerprint)
        )

    def register_in_flight(
        self,
        owner_id: str,
        project_id: str,
        extraction_run_id: str,
        source_fingerprint: str,
    ) -> asyncio.Future[AmbiguityAnalysisResult]:
        return self._coordinator.register_future(
            ("e2", owner_id, project_id, extraction_run_id, source_fingerprint)
        )

    def clear_in_flight(
        self,
        owner_id: str,
        project_id: str,
        extraction_run_id: str,
        source_fingerprint: str,
    ) -> None:
        self._coordinator.clear_future(
            ("e2", owner_id, project_id, extraction_run_id, source_fingerprint)
        )


class SupabaseWorkflowLedger(_BaseSupabasePostgrestAdapter):
    """RLS-enforced persistent workflow execution ledger backed by PostgreSQL."""

    def __init__(
        self,
        *,
        supabase_url: str,
        publishable_key: str,
        access_token: str,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
        coordinator: _SharedFlightCoordinator | None = None,
    ) -> None:
        super().__init__(
            supabase_url=supabase_url,
            publishable_key=publishable_key,
            access_token=access_token,
            timeout_seconds=timeout_seconds,
            transport=transport,
        )
        self._coordinator = coordinator or get_shared_workflow_coordinator()

    @staticmethod
    def _row_to_record(row: dict[str, Any]) -> WorkflowRunRecord:
        return WorkflowRunRecord(
            run_id=row.get("artifact_run_id") or row["run_id"],
            project_id=row["project_id"],
            stage=row["stage"],
            status=row["status"],
            source_fingerprint=row["source_fingerprint"],
            upstream_run_id=row.get("upstream_run_id"),
            provider=row.get("provider"),
            model=row.get("model"),
            prompt_version=row.get("prompt_version"),
            started_at=row["started_at"],
            completed_at=row.get("completed_at"),
            duration_ms=row.get("duration_ms"),
            error_code=row.get("error_code"),
            error_message=row.get("error_message"),
            is_current=bool(row.get("is_current", False)),
        )

    async def try_start_operation(
        self,
        *,
        owner_id: str,
        project_id: str,
        stage: WorkflowStageId,
        source_fingerprint: str,
        upstream_run_id: str | None = None,
        allow_same_stage_coalesce: bool = True,
    ) -> str:
        async with self._coordinator._active_lock:
            key = (owner_id, project_id)
            active = self._coordinator._active_ops.get(key)
            now = datetime.now(UTC)
            if active is not None:
                active_stage, active_fp, active_run_id, _started = active
                if (
                    allow_same_stage_coalesce
                    and active_stage == stage
                    and active_fp == source_fingerprint
                ):
                    return active_run_id
                raise AppError(
                    f"Another workflow operation ('{active_stage}') is currently running for "
                    "this project. Wait for it to finish before starting a different stage.",
                    code="CONCURRENT_WORKFLOW_OPERATION",
                    status_code=status.HTTP_409_CONFLICT,
                    details={"active_stage": active_stage, "requested_stage": stage},
                )

            run_id = f"wf_{uuid4().hex[:10]}"
            self._coordinator._active_ops[key] = (stage, source_fingerprint, run_id, now)
            self._coordinator.record_started_at(run_id, now)

        row = {
            "op_id": run_id,
            "run_id": run_id,
            "artifact_run_id": None,
            "project_id": project_id,
            "stage": stage,
            "status": "running",
            "source_fingerprint": source_fingerprint,
            "upstream_run_id": upstream_run_id,
            "started_at": now.isoformat(),
            "is_current": False,
        }
        try:
            async with self._client() as client:
                res = await client.post(
                    "/workflow_run_ledger",
                    headers={"Prefer": "return=minimal"},
                    json=row,
                )
                self._raise_for_postgrest_error(res, "workflow ledger")
        except httpx.HTTPError as exc:
            async with self._coordinator._active_lock:
                active_now = self._coordinator._active_ops.get((owner_id, project_id))
                if active_now is not None and active_now[2] == run_id:
                    self._coordinator._active_ops.pop((owner_id, project_id), None)
            self._coordinator.pop_started_at(run_id)
            logger.warning(
                "Supabase try_start workflow ledger network error: %s",
                type(exc).__name__,
            )
            raise RepositoryUnavailableError("Database service is unavailable.") from exc
        except Exception:
            async with self._coordinator._active_lock:
                active_now = self._coordinator._active_ops.get((owner_id, project_id))
                if active_now is not None and active_now[2] == run_id:
                    self._coordinator._active_ops.pop((owner_id, project_id), None)
            self._coordinator.pop_started_at(run_id)
            raise
        return run_id

    async def complete_operation(
        self,
        *,
        owner_id: str,
        project_id: str,
        op_id: str,
        stage: WorkflowStageId,
        actual_run_id: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        prompt_version: str | None = None,
        is_stale: bool = False,
    ) -> None:
        async with self._coordinator._active_lock:
            key = (owner_id, project_id)
            active = self._coordinator._active_ops.get(key)
            if active is not None and active[2] == op_id:
                self._coordinator._active_ops.pop(key, None)
            if not self._coordinator.mark_completed_op(op_id):
                return

        started_at = self._coordinator.pop_started_at(op_id) or datetime.now(UTC)
        now = datetime.now(UTC)
        duration_ms = max(0, int((now - started_at).total_seconds() * 1000))

        try:
            async with self._client() as client:
                if not is_stale:
                    clear_res = await client.patch(
                        "/workflow_run_ledger",
                        params={
                            "project_id": f"eq.{project_id}",
                            "stage": f"eq.{stage}",
                            "is_current": "eq.true",
                        },
                        headers={"Prefer": "return=minimal"},
                        json={"is_current": False},
                    )
                    self._raise_for_postgrest_error(clear_res, "workflow ledger current clear")

                upd_res = await client.patch(
                    "/workflow_run_ledger",
                    params={"project_id": f"eq.{project_id}", "op_id": f"eq.{op_id}"},
                    headers={"Prefer": "return=minimal"},
                    json={
                        "run_id": actual_run_id or op_id,
                        "artifact_run_id": actual_run_id or op_id,
                        "status": "stale" if is_stale else "completed",
                        "provider": provider,
                        "model": model,
                        "prompt_version": prompt_version,
                        "completed_at": now.isoformat(),
                        "duration_ms": duration_ms,
                        "is_current": not is_stale,
                        "error_code": None,
                        "error_message": None,
                    },
                )
                self._raise_for_postgrest_error(upd_res, "workflow ledger update")
        except httpx.HTTPError as exc:
            logger.warning("Supabase complete workflow ledger error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def fail_operation(
        self,
        *,
        owner_id: str,
        project_id: str,
        op_id: str,
        error_code: str,
        error_message: str,
    ) -> None:
        async with self._coordinator._active_lock:
            key = (owner_id, project_id)
            active = self._coordinator._active_ops.get(key)
            if active is not None and active[2] == op_id:
                self._coordinator._active_ops.pop(key, None)
            if self._coordinator.is_op_completed(op_id):
                return

        started_at = self._coordinator.pop_started_at(op_id) or datetime.now(UTC)
        now = datetime.now(UTC)
        duration_ms = max(0, int((now - started_at).total_seconds() * 1000))
        try:
            async with self._client() as client:
                res = await client.patch(
                    "/workflow_run_ledger",
                    params={"project_id": f"eq.{project_id}", "op_id": f"eq.{op_id}"},
                    headers={"Prefer": "return=minimal"},
                    json={
                        "status": "failed",
                        "completed_at": now.isoformat(),
                        "duration_ms": duration_ms,
                        "error_code": error_code,
                        "error_message": error_message,
                        "is_current": False,
                    },
                )
                self._raise_for_postgrest_error(res, "workflow ledger failure update")
        except (httpx.HTTPError, RepositoryError) as exc:
            logger.warning("Supabase fail workflow ledger error: %s", type(exc).__name__)

    def release_aborted_operation_sync(
        self,
        *,
        owner_id: str,
        project_id: str,
        op_id: str,
        error_code: str = "REQUEST_CANCELLED",
        error_message: str = "Workflow operation was interrupted or cancelled before completion.",
    ) -> None:
        key = (owner_id, project_id)
        active = self._coordinator._active_ops.get(key)
        if active is not None and active[2] == op_id:
            self._coordinator._active_ops.pop(key, None)
        if self._coordinator.is_op_completed(op_id):
            return
        self._coordinator.pop_started_at(op_id)

    async def record_direct_failure(
        self,
        *,
        owner_id: str,
        project_id: str,
        stage: WorkflowStageId,
        source_fingerprint: str,
        error_code: str,
        error_message: str,
        upstream_run_id: str | None = None,
    ) -> None:
        now = datetime.now(UTC)
        err_id = f"wferr_{uuid4().hex[:8]}"
        row = {
            "op_id": err_id,
            "run_id": err_id,
            "artifact_run_id": None,
            "project_id": project_id,
            "stage": stage,
            "status": "failed",
            "source_fingerprint": source_fingerprint,
            "upstream_run_id": upstream_run_id,
            "started_at": now.isoformat(),
            "completed_at": now.isoformat(),
            "duration_ms": 0,
            "error_code": error_code,
            "error_message": error_message,
            "is_current": False,
        }
        try:
            async with self._client() as client:
                res = await client.post(
                    "/workflow_run_ledger",
                    headers={"Prefer": "return=minimal"},
                    json=row,
                )
                self._raise_for_postgrest_error(res, "workflow failure ledger")
        except (httpx.HTTPError, RepositoryError) as exc:
            logger.warning("Supabase record workflow failure error: %s", type(exc).__name__)

    async def get_active_operation(
        self, *, owner_id: str, project_id: str
    ) -> tuple[WorkflowStageId, str, str, datetime] | None:
        async with self._coordinator._active_lock:
            return deepcopy(self._coordinator._active_ops.get((owner_id, project_id)))

    async def get_recent_runs(
        self, *, owner_id: str, project_id: str
    ) -> list[WorkflowRunRecord]:
        try:
            async with self._client() as client:
                res = await client.get(
                    "/workflow_run_ledger",
                    params={
                        "project_id": f"eq.{project_id}",
                        "order": "started_at.desc",
                        "limit": "30",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(res, "workflow ledger")
                return [self._row_to_record(r) for r in res.json()]
        except httpx.HTTPError as exc:
            logger.warning("Supabase get workflow runs error: %s", type(exc).__name__)
            return []

    async def get_latest_stage_attempt(
        self, *, owner_id: str, project_id: str, stage: WorkflowStageId
    ) -> WorkflowRunRecord | None:
        try:
            async with self._client() as client:
                res = await client.get(
                    "/workflow_run_ledger",
                    params={
                        "project_id": f"eq.{project_id}",
                        "stage": f"eq.{stage}",
                        "order": "started_at.desc",
                        "limit": "1",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(res, "workflow stage attempt")
                rows = res.json()
                return self._row_to_record(rows[0]) if rows else None
        except httpx.HTTPError as exc:
            logger.warning("Supabase latest stage attempt error: %s", type(exc).__name__)
            return None
