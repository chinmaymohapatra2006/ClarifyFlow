"""Storage abstractions (in-memory & Supabase PostgreSQL) for Engine 4 ProjectBriefs."""

from __future__ import annotations

import asyncio
import logging
from copy import deepcopy
from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated, Any, Protocol, runtime_checkable
from uuid import uuid4

import httpx
from fastapi import Depends

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.http_clients import open_supabase_rest_client
from app.db.base import (
    RepositoryConflictError,
    RepositoryNotFoundError,
    RepositoryUnavailableError,
    raise_for_postgrest_error,
)
from app.schemas.brief import BriefRevisionSummary, ProjectBrief

logger = logging.getLogger(__name__)


@runtime_checkable
class BriefStore(Protocol):
    """Persistence boundary for versioned project briefs and revision trails."""

    async def save_brief(self, owner_id: str, brief: ProjectBrief) -> ProjectBrief: ...

    async def list_briefs(self, owner_id: str, project_id: str) -> list[ProjectBrief]: ...

    async def get_brief(
        self, owner_id: str, project_id: str, brief_id: str
    ) -> ProjectBrief | None: ...

    async def update_brief(
        self,
        *,
        owner_id: str,
        project_id: str,
        brief: ProjectBrief,
        expected_revision: int,
        revision_entry: BriefRevisionSummary | None = None,
    ) -> ProjectBrief: ...


def _consume_unobserved_exception(fut: asyncio.Future[ProjectBrief]) -> None:
    if not fut.cancelled():
        fut.exception()


class BriefFlightCoordinator:
    """Process-local single-flight coordinator preventing duplicate concurrent generation."""

    def __init__(self) -> None:
        self._in_flight: dict[tuple[str, str, str, bool], asyncio.Future[ProjectBrief]] = {}

    def get_in_flight(
        self, owner_id: str, project_id: str, source_fingerprint: str, use_ai_wording: bool
    ) -> asyncio.Future[ProjectBrief] | None:
        key = (owner_id, project_id, source_fingerprint, use_ai_wording)
        fut = self._in_flight.get(key)
        if fut is not None and fut.done():
            self._in_flight.pop(key, None)
            return None
        return fut

    def register_in_flight(
        self, owner_id: str, project_id: str, source_fingerprint: str, use_ai_wording: bool
    ) -> asyncio.Future[ProjectBrief]:
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[ProjectBrief] = loop.create_future()
        fut.add_done_callback(_consume_unobserved_exception)
        self._in_flight[(owner_id, project_id, source_fingerprint, use_ai_wording)] = fut
        return fut

    def clear_in_flight(
        self,
        owner_id: str,
        project_id: str,
        source_fingerprint: str,
        use_ai_wording: bool,
        expected_future: asyncio.Future[ProjectBrief],
    ) -> None:
        key = (owner_id, project_id, source_fingerprint, use_ai_wording)
        if self._in_flight.get(key) is expected_future:
            self._in_flight.pop(key, None)


class InMemoryBriefStore:
    """User- and project-isolated in-memory store for development & unit testing."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._briefs: dict[tuple[str, str], list[ProjectBrief]] = {}

    async def save_brief(self, owner_id: str, brief: ProjectBrief) -> ProjectBrief:
        async with self._lock:
            key = (owner_id, brief.project_id)
            bucket = self._briefs.setdefault(key, [])
            stored = deepcopy(brief)
            bucket.append(stored)
            return deepcopy(stored)

    async def list_briefs(self, owner_id: str, project_id: str) -> list[ProjectBrief]:
        async with self._lock:
            bucket = self._briefs.get((owner_id, project_id), [])
            return [deepcopy(b) for b in reversed(bucket)]

    async def get_brief(
        self, owner_id: str, project_id: str, brief_id: str
    ) -> ProjectBrief | None:
        async with self._lock:
            for item in self._briefs.get((owner_id, project_id), []):
                if item.brief_id == brief_id:
                    return deepcopy(item)
            return None

    async def update_brief(
        self,
        *,
        owner_id: str,
        project_id: str,
        brief: ProjectBrief,
        expected_revision: int,
        revision_entry: BriefRevisionSummary | None = None,
    ) -> ProjectBrief:
        async with self._lock:
            key = (owner_id, project_id)
            bucket = self._briefs.get(key, [])
            idx = next(
                (i for i, item in enumerate(bucket) if item.brief_id == brief.brief_id),
                None,
            )
            if idx is None:
                raise RepositoryNotFoundError(
                    f"Project brief '{brief.brief_id}' was not found."
                )

            existing = bucket[idx]
            if existing.revision != expected_revision:
                raise RepositoryConflictError(
                    f"Brief '{brief.brief_id}' revision mismatch: "
                    f"expected {expected_revision}, actual {existing.revision}."
                )

            updated = deepcopy(brief)
            if revision_entry is not None:
                updated = updated.model_copy(
                    update={"revision_history": [*updated.revision_history, revision_entry]}
                )
            bucket[idx] = updated
            return deepcopy(updated)

    async def clear(self) -> None:
        async with self._lock:
            self._briefs.clear()


class SupabaseBriefStore:
    """User-scoped Supabase PostgREST brief store enforcing RLS via caller JWT."""

    def __init__(
        self,
        *,
        supabase_url: str,
        publishable_key: str,
        access_token: str,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._rest_url = f"{supabase_url.rstrip('/')}/rest/v1"
        self._headers = {
            "apikey": publishable_key,
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }
        self._timeout = timeout_seconds
        self._transport = transport

    def _client(self):  # type: ignore[no-untyped-def]
        return open_supabase_rest_client(
            rest_url=self._rest_url,
            headers=self._headers,
            timeout_seconds=self._timeout,
            transport=self._transport,
        )

    @staticmethod
    def _raise_for_postgrest_error(response: httpx.Response) -> None:
        raise_for_postgrest_error(response, resource="project brief")

    @staticmethod
    def _row_to_brief(row: dict[str, Any]) -> ProjectBrief:
        payload = dict(row.get("brief_payload") or {})
        payload["brief_id"] = row["id"]
        payload["project_id"] = row["project_id"]
        payload["version"] = int(row.get("version", payload.get("version", 1)))
        payload["revision"] = int(row.get("revision", payload.get("revision", 1)))
        payload["source_fingerprint"] = row.get(
            "source_fingerprint", payload.get("source_fingerprint", "unlinked")
        )
        payload["is_stale"] = bool(row.get("is_stale", payload.get("is_stale", False)))
        payload["stale_reason"] = row.get("stale_reason", payload.get("stale_reason"))
        payload["status"] = row.get("status", payload.get("status", "draft_pending_review"))
        payload["review_status"] = row.get(
            "review_status", payload.get("review_status", "pending_review")
        )
        payload["approval_state"] = row.get(
            "approval_state", payload.get("approval_state", "not_approved")
        )
        payload["storage_mode"] = "supabase"
        payload["storage_notice"] = (
            "Persisted in Supabase PostgreSQL with project-owner Row Level Security."
        )
        return ProjectBrief.model_validate(payload)

    async def save_brief(self, owner_id: str, brief: ProjectBrief) -> ProjectBrief:
        payload = brief.model_dump(mode="json")
        row_body = {
            "id": brief.brief_id,
            "project_id": brief.project_id,
            "version": brief.version,
            "revision": brief.revision,
            "title": brief.title,
            "source_fingerprint": brief.source_fingerprint,
            "extraction_run_id": brief.extraction_run_id,
            "analysis_run_id": brief.analysis_run_id,
            "clarification_run_id": brief.clarification_run_id,
            "is_stale": brief.is_stale,
            "stale_reason": brief.stale_reason,
            "status": brief.status,
            "review_status": str(brief.review_status),
            "approval_state": str(brief.approval_state),
            "brief_payload": payload,
            "created_by": owner_id,
            "generated_at": brief.generated_at.isoformat(),
            "updated_at": brief.updated_at.isoformat(),
        }
        try:
            async with self._client() as client:
                res = await client.post(
                    "/project_briefs",
                    headers={"Prefer": "return=representation"},
                    json=row_body,
                )
                self._raise_for_postgrest_error(res)
                rows = res.json() if res.content else []

                if brief.revision_history:
                    latest_rev = brief.revision_history[-1]
                    try:
                        rev_res = await client.post(
                            "/project_brief_revisions",
                            headers={"Prefer": "return=minimal"},
                            json={
                                "id": f"brev_{uuid4().hex[:12]}",
                                "brief_id": brief.brief_id,
                                "project_id": brief.project_id,
                                "version": latest_rev.version,
                                "revision": latest_rev.revision,
                                "event_type": latest_rev.event_type,
                                "overview_snapshot": latest_rev.overview_snapshot,
                                "edited_by": owner_id,
                                "note": latest_rev.note,
                                "created_at": latest_rev.created_at.isoformat(),
                            },
                        )
                        self._raise_for_postgrest_error(rev_res)
                    except Exception:
                        try:
                            await client.delete(
                                "/project_briefs",
                                params={
                                    "id": f"eq.{brief.brief_id}",
                                    "project_id": f"eq.{brief.project_id}",
                                },
                            )
                        except Exception:
                            pass
                        raise

                return self._row_to_brief(rows[0]) if rows else brief
        except httpx.HTTPError as exc:
            logger.warning("Supabase save brief error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def list_briefs(self, owner_id: str, project_id: str) -> list[ProjectBrief]:
        try:
            async with self._client() as client:
                res = await client.get(
                    "/project_briefs",
                    params={
                        "project_id": f"eq.{project_id}",
                        "order": "version.desc,updated_at.desc",
                    },
                )
                self._raise_for_postgrest_error(res)
                return [self._row_to_brief(row) for row in res.json()]
        except httpx.HTTPError as exc:
            logger.warning("Supabase list briefs error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def get_brief(
        self, owner_id: str, project_id: str, brief_id: str
    ) -> ProjectBrief | None:
        try:
            async with self._client() as client:
                res = await client.get(
                    "/project_briefs",
                    params={"project_id": f"eq.{project_id}", "id": f"eq.{brief_id}"},
                )
                self._raise_for_postgrest_error(res)
                rows = res.json()
                return self._row_to_brief(rows[0]) if rows else None
        except httpx.HTTPError as exc:
            logger.warning("Supabase get brief error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def update_brief(
        self,
        *,
        owner_id: str,
        project_id: str,
        brief: ProjectBrief,
        expected_revision: int,
        revision_entry: BriefRevisionSummary | None = None,
    ) -> ProjectBrief:
        next_brief = brief
        if revision_entry is not None:
            next_brief = brief.model_copy(
                update={"revision_history": [*brief.revision_history, revision_entry]}
            )
        now_iso = datetime.now(UTC).isoformat()
        payload = next_brief.model_dump(mode="json")

        try:
            async with self._client() as client:
                if revision_entry is not None:
                    rpc_res = await client.post(
                        "/rpc/update_brief_with_revision",
                        json={
                            "p_project_id": project_id,
                            "p_brief_id": next_brief.brief_id,
                            "p_expected_revision": expected_revision,
                            "p_next_revision": next_brief.revision,
                            "p_status": next_brief.status,
                            "p_review_status": str(next_brief.review_status),
                            "p_brief_payload": payload,
                            "p_revision_id": f"brev_{uuid4().hex[:12]}",
                            "p_revision_version": revision_entry.version,
                            "p_event_type": revision_entry.event_type,
                            "p_overview_snapshot": revision_entry.overview_snapshot,
                            "p_edited_by": owner_id,
                            "p_note": revision_entry.note,
                            "p_now": revision_entry.created_at.isoformat(),
                        },
                    )
                    self._raise_for_postgrest_error(rpc_res)
                    return self._row_to_brief(rpc_res.json())

                res = await client.patch(
                    "/project_briefs",
                    params={
                        "project_id": f"eq.{project_id}",
                        "id": f"eq.{next_brief.brief_id}",
                        "revision": f"eq.{expected_revision}",
                    },
                    headers={"Prefer": "return=representation"},
                    json={
                        "revision": next_brief.revision,
                        "status": next_brief.status,
                        "review_status": str(next_brief.review_status),
                        "brief_payload": payload,
                        "updated_at": now_iso,
                    },
                )
                self._raise_for_postgrest_error(res)
                rows = res.json()
                if not rows:
                    existing = await client.get(
                        "/project_briefs",
                        params={
                            "project_id": f"eq.{project_id}",
                            "id": f"eq.{next_brief.brief_id}",
                            "select": "id",
                        },
                    )
                    self._raise_for_postgrest_error(existing)
                    if not existing.json():
                        raise RepositoryNotFoundError(
                            f"Project brief '{next_brief.brief_id}' was not found."
                        )
                    raise RepositoryConflictError(
                        "Brief changed concurrently. Refresh and retry."
                    )

                return self._row_to_brief(rows[0])
        except httpx.HTTPError as exc:
            logger.warning("Supabase update brief error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc


@lru_cache
def get_in_memory_brief_store() -> InMemoryBriefStore:
    return InMemoryBriefStore()


@lru_cache
def get_brief_flight_coordinator() -> BriefFlightCoordinator:
    return BriefFlightCoordinator()


def get_brief_store(
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> BriefStore:
    """Return configured memory or RLS-enforced Supabase brief store."""
    if settings.storage_backend == "memory":
        return get_in_memory_brief_store()

    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise RuntimeError("Supabase persistence configuration is incomplete.")

    return SupabaseBriefStore(
        supabase_url=settings.supabase_url,
        publishable_key=settings.supabase_publishable_key,
        access_token=current_user.access_token,
        timeout_seconds=settings.supabase_timeout_seconds,
    )
