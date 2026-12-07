"""Centralized execution ledger, transition guard, and active-operation coordinator."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from copy import deepcopy
from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, status

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.db.base import ProjectRepository
from app.db.dependencies import get_project_repository
from app.db.memory import InMemoryProjectRepository
from app.db.workflow_stores import SupabaseWorkflowLedger
from app.schemas.workflow import (
    VALID_STAGE_TRANSITIONS,
    WorkflowRunRecord,
    WorkflowStageId,
    WorkflowStageStatus,
)

MAX_LEDGER_RECORDS_PER_PROJECT = 30
_MAX_COMPLETED_OPS = 5000


def validate_stage_transition(
    current_status: WorkflowStageStatus,
    next_status: WorkflowStageStatus,
) -> None:
    """Reject illegal workflow stage state transitions cleanly."""
    allowed = VALID_STAGE_TRANSITIONS.get(current_status, frozenset())
    if next_status not in allowed:
        raise AppError(
            f"Invalid workflow transition from '{current_status}' to '{next_status}'.",
            code="INVALID_STAGE_TRANSITION",
            status_code=status.HTTP_409_CONFLICT,
            details={"from": current_status, "to": next_status},
        )


class InMemoryWorkflowLedger:
    """Thread/async-safe ledger tracking stage runs, active locks, and recent errors."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._runs: dict[tuple[str, str], list[WorkflowRunRecord]] = {}
        self._active: dict[tuple[str, str], tuple[WorkflowStageId, str, str, datetime]] = {}
        self._completed_ops: OrderedDict[str, None] = OrderedDict()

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
        """Register active operation or reject incompatible concurrent stage execution."""
        async with self._lock:
            key = (owner_id, project_id)
            active = self._active.get(key)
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
            self._active[key] = (stage, source_fingerprint, run_id, now)
            record = WorkflowRunRecord(
                run_id=run_id,
                project_id=project_id,
                stage=stage,
                status="running",
                source_fingerprint=source_fingerprint,
                upstream_run_id=upstream_run_id,
                started_at=now,
                is_current=False,
            )
            bucket = self._runs.setdefault(key, [])
            bucket.append(record)
            if len(bucket) > MAX_LEDGER_RECORDS_PER_PROJECT:
                del bucket[:-MAX_LEDGER_RECORDS_PER_PROJECT]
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
        async with self._lock:
            key = (owner_id, project_id)
            active = self._active.get(key)
            if active is not None and active[2] == op_id:
                self._active.pop(key, None)
            if op_id in self._completed_ops:
                self._completed_ops.move_to_end(op_id)
                return
            self._completed_ops[op_id] = None
            while len(self._completed_ops) > _MAX_COMPLETED_OPS:
                self._completed_ops.popitem(last=False)

            bucket = self._runs.get(key, [])
            now = datetime.now(UTC)
            for idx, item in enumerate(bucket):
                if item.stage == stage and not is_stale:
                    bucket[idx] = item.model_copy(update={"is_current": False})
                if item.run_id == op_id:
                    duration_ms = max(
                        0, int((now - item.started_at).total_seconds() * 1000)
                    )
                    bucket[idx] = item.model_copy(
                        update={
                            "run_id": actual_run_id or op_id,
                            "status": "stale" if is_stale else "completed",
                            "provider": provider,
                            "model": model,
                            "prompt_version": prompt_version,
                            "completed_at": now,
                            "duration_ms": duration_ms,
                            "is_current": not is_stale,
                            "error_code": None,
                            "error_message": None,
                        }
                    )

    async def fail_operation(
        self,
        *,
        owner_id: str,
        project_id: str,
        op_id: str,
        error_code: str,
        error_message: str,
    ) -> None:
        async with self._lock:
            key = (owner_id, project_id)
            active = self._active.get(key)
            if active is not None and active[2] == op_id:
                self._active.pop(key, None)
            if op_id in self._completed_ops:
                return

            bucket = self._runs.get(key, [])
            now = datetime.now(UTC)
            for idx, item in enumerate(bucket):
                if item.run_id == op_id:
                    duration_ms = max(
                        0, int((now - item.started_at).total_seconds() * 1000)
                    )
                    bucket[idx] = item.model_copy(
                        update={
                            "status": "failed",
                            "completed_at": now,
                            "duration_ms": duration_ms,
                            "error_code": error_code,
                            "error_message": error_message,
                            "is_current": False,
                        }
                    )

    def release_aborted_operation_sync(
        self,
        *,
        owner_id: str,
        project_id: str,
        op_id: str,
        error_code: str = "REQUEST_CANCELLED",
        error_message: str = "Workflow operation was interrupted or cancelled before completion.",
    ) -> None:
        """Non-yielding cleanup executed on asyncio.CancelledError to prevent deadlocked locks."""
        key = (owner_id, project_id)
        active = self._active.get(key)
        if active is not None and active[2] == op_id:
            self._active.pop(key, None)
        if op_id in self._completed_ops:
            return

        bucket = self._runs.get(key, [])
        now = datetime.now(UTC)
        for idx, item in enumerate(bucket):
            if item.run_id == op_id and item.status == "running":
                duration_ms = max(0, int((now - item.started_at).total_seconds() * 1000))
                bucket[idx] = item.model_copy(
                    update={
                        "status": "failed",
                        "completed_at": now,
                        "duration_ms": duration_ms,
                        "error_code": error_code,
                        "error_message": error_message,
                        "is_current": False,
                    }
                )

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
        """Record a direct endpoint failure cleanly without disturbing valid prior runs."""
        async with self._lock:
            key = (owner_id, project_id)
            now = datetime.now(UTC)
            bucket = self._runs.setdefault(key, [])
            bucket.append(
                WorkflowRunRecord(
                    run_id=f"wferr_{uuid4().hex[:8]}",
                    project_id=project_id,
                    stage=stage,
                    status="failed",
                    source_fingerprint=source_fingerprint,
                    upstream_run_id=upstream_run_id,
                    started_at=now,
                    completed_at=now,
                    duration_ms=0,
                    error_code=error_code,
                    error_message=error_message,
                    is_current=False,
                )
            )
            if len(bucket) > MAX_LEDGER_RECORDS_PER_PROJECT:
                del bucket[:-MAX_LEDGER_RECORDS_PER_PROJECT]

    async def get_active_operation(
        self, *, owner_id: str, project_id: str
    ) -> tuple[WorkflowStageId, str, str, datetime] | None:
        async with self._lock:
            return self._active.get((owner_id, project_id))

    async def get_recent_runs(
        self, *, owner_id: str, project_id: str
    ) -> list[WorkflowRunRecord]:
        async with self._lock:
            bucket = self._runs.get((owner_id, project_id), [])
            return [deepcopy(item) for item in reversed(bucket)]

    async def get_latest_stage_attempt(
        self, *, owner_id: str, project_id: str, stage: WorkflowStageId
    ) -> WorkflowRunRecord | None:
        async with self._lock:
            bucket = self._runs.get((owner_id, project_id), [])
            for item in reversed(bucket):
                if item.stage == stage:
                    return deepcopy(item)
            return None


WorkflowLedger = InMemoryWorkflowLedger | SupabaseWorkflowLedger


@lru_cache
def get_in_memory_workflow_ledger() -> InMemoryWorkflowLedger:
    """Return shared in-memory workflow execution ledger."""
    return InMemoryWorkflowLedger()


def get_workflow_ledger(
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    repository: Annotated[ProjectRepository, Depends(get_project_repository)],
) -> WorkflowLedger:
    """Return memory or RLS-enforced Supabase workflow execution ledger."""
    if settings.storage_backend == "memory" or isinstance(
        repository, InMemoryProjectRepository
    ):
        return get_in_memory_workflow_ledger()

    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise RuntimeError("Supabase persistence configuration is incomplete.")

    return SupabaseWorkflowLedger(
        supabase_url=settings.supabase_url,
        publishable_key=settings.supabase_publishable_key,
        access_token=current_user.access_token,
        timeout_seconds=settings.supabase_timeout_seconds,
    )
