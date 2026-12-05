"""Request-scoped Supabase PostgREST repository enforcing RLS with user JWTs."""

import logging
from typing import Any

import httpx

from app.db.base import (
    RepositoryConflictError,
    RepositoryError,
    RepositoryNotFoundError,
    RepositoryUnavailableError,
)
from app.schemas.api_projects import ProjectSummaryResponse
from app.schemas.contracts import ProjectBrief, SourceRecord
from app.schemas.project import Project

logger = logging.getLogger(__name__)


class SupabaseProjectRepository:
    """User-scoped Supabase PostgreSQL adapter using PostgREST + caller's JWT.

    Never uses elevated service-role credentials; PostgreSQL Row Level Security
    enforces row ownership via `auth.uid()` on every query and RPC call.
    """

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

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._rest_url,
            headers=self._headers,
            timeout=self._timeout,
            transport=self._transport,
        )

    @staticmethod
    def _row_to_source(row: dict[str, Any]) -> SourceRecord:
        return SourceRecord(
            source_id=row["id"],
            project_id=row["project_id"],
            source_type=row["source_type"],
            title=row.get("source_title"),
            content=row["content"],
            entered_by=row["entered_by"],
            client_confirmation=row["client_confirmation"],
            evidence_origin=row["evidence_origin"],
            source_date=row.get("source_date"),
            filename=row.get("filename"),
            page_number=row.get("page_number"),
            section=row.get("section"),
            revision=row.get("revision", 1),
            created_at=row["created_at"],
            updated_at=row.get("updated_at"),
        )

    @classmethod
    def _row_to_project(
        cls, row: dict[str, Any], sources: list[SourceRecord] | None = None
    ) -> Project:
        return Project(
            project_id=row["id"],
            owner_id=str(row["owner_id"]) if row.get("owner_id") else None,
            title=row["title"],
            description=row.get("description", ""),
            category=row["category"],
            workflow_status=row["workflow_status"],
            revision=row.get("revision", 1),
            analysis_stale=row.get("analysis_stale", False),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            sources=sources or [],
        )

    @staticmethod
    def _raise_for_postgrest_error(response: httpx.Response) -> None:
        if response.status_code < 400:
            return
        if response.status_code == 409:
            raise RepositoryConflictError("Conflicting database state or duplicate identifier.")
        if response.status_code in {401, 403}:
            raise RepositoryNotFoundError("Resource does not exist or is not accessible.")
        logger.warning("PostgREST error status=%s", response.status_code)
        raise RepositoryError("Database operation failed.")

    async def create_project(self, project: Project) -> Project:
        rpc_sources = [
            {
                "id": src.source_id,
                "source_type": str(src.source_type),
                "source_title": src.title,
                "content": src.content,
                "entered_by": src.entered_by,
                "client_confirmation": str(src.client_confirmation),
                "evidence_origin": str(src.evidence_origin),
                "source_date": src.source_date.isoformat() if src.source_date else None,
                "filename": src.filename,
                "page_number": src.page_number,
                "section": src.section,
            }
            for src in project.sources
        ]
        rpc_payload = {
            "p_project_id": project.project_id,
            "p_title": project.title,
            "p_description": project.description,
            "p_category": project.category,
            "p_workflow_status": str(project.workflow_status),
            "p_sources": rpc_sources,
        }

        try:
            async with self._client() as client:
                response = await client.post("/rpc/create_project_with_sources", json=rpc_payload)
        except httpx.HTTPError as exc:
            logger.warning("Supabase create_project network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

        self._raise_for_postgrest_error(response)
        return Project.model_validate(response.json())

    async def get_project(
        self, project_id: str, *, owner_id: str | None = None
    ) -> Project | None:
        try:
            async with self._client() as client:
                proj_res = await client.get(
                    "/projects",
                    params={"id": f"eq.{project_id}", "select": "*"},
                )
                self._raise_for_postgrest_error(proj_res)
                rows = proj_res.json()
                if not rows:
                    return None

                src_res = await client.get(
                    "/project_sources",
                    params={
                        "project_id": f"eq.{project_id}",
                        "order": "created_at.asc",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(src_res)
                sources = [self._row_to_source(row) for row in src_res.json()]
                return self._row_to_project(rows[0], sources=sources)
        except httpx.HTTPError as exc:
            logger.warning("Supabase get_project network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def list_projects(self, *, owner_id: str | None = None) -> list[Project]:
        try:
            async with self._client() as client:
                res = await client.get(
                    "/projects",
                    params={"order": "updated_at.desc", "limit": "100", "select": "*"},
                )
                self._raise_for_postgrest_error(res)
                return [self._row_to_project(row) for row in res.json()]
        except httpx.HTTPError as exc:
            logger.warning("Supabase list_projects network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def list_project_summaries(
        self, *, owner_id: str | None = None
    ) -> list[ProjectSummaryResponse]:
        try:
            async with self._client() as client:
                res = await client.get(
                    "/projects",
                    params={
                        "order": "updated_at.desc",
                        "limit": "100",
                        "select": (
                            "id,owner_id,title,description,category,workflow_status,"
                            "revision,analysis_stale,created_at,updated_at,"
                            "project_sources(count)"
                        ),
                    },
                )
                self._raise_for_postgrest_error(res)
                summaries: list[ProjectSummaryResponse] = []
                for row in res.json():
                    count_entries = row.get("project_sources") or []
                    source_count = (
                        int(count_entries[0].get("count", 0))
                        if count_entries and isinstance(count_entries[0], dict)
                        else 0
                    )
                    summaries.append(
                        ProjectSummaryResponse(
                            project_id=row["id"],
                            owner_id=str(row["owner_id"]) if row.get("owner_id") else None,
                            title=row["title"],
                            description=row.get("description", ""),
                            category=row["category"],
                            workflow_status=row["workflow_status"],
                            revision=row.get("revision", 1),
                            analysis_stale=row.get("analysis_stale", False),
                            source_count=source_count,
                            created_at=row["created_at"],
                            updated_at=row["updated_at"],
                        )
                    )
                return summaries
        except httpx.HTTPError as exc:
            logger.warning("Supabase list_project_summaries error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def update_project(
        self,
        project: Project,
        *,
        owner_id: str | None = None,
        expected_revision: int | None = None,
    ) -> Project:
        params: dict[str, str] = {"id": f"eq.{project.project_id}", "select": "*"}
        if expected_revision is not None:
            params["revision"] = f"eq.{expected_revision}"

        patch_body = {
            "title": project.title,
            "description": project.description,
            "category": project.category,
            "workflow_status": str(project.workflow_status),
            "revision": project.revision,
            "analysis_stale": project.analysis_stale,
            "updated_at": project.updated_at.isoformat(),
        }

        try:
            async with self._client() as client:
                res = await client.patch(
                    "/projects",
                    params=params,
                    headers={"Prefer": "return=representation"},
                    json=patch_body,
                )
                self._raise_for_postgrest_error(res)
                rows = res.json()
                if not rows:
                    if expected_revision is not None:
                        existing = await client.get(
                            "/projects",
                            params={"id": f"eq.{project.project_id}", "select": "id"},
                        )
                        if existing.status_code == 200 and existing.json():
                            raise RepositoryConflictError(
                                "Project was modified concurrently. Refresh and retry."
                            )
                    raise RepositoryNotFoundError(f"Project '{project.project_id}' not found.")

                src_res = await client.get(
                    "/project_sources",
                    params={
                        "project_id": f"eq.{project.project_id}",
                        "order": "created_at.asc",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(src_res)
                sources = [self._row_to_source(row) for row in src_res.json()]
                return self._row_to_project(rows[0], sources=sources)
        except httpx.HTTPError as exc:
            logger.warning("Supabase update_project network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def delete_project(self, project_id: str, *, owner_id: str | None = None) -> bool:
        try:
            async with self._client() as client:
                res = await client.delete(
                    "/projects",
                    params={"id": f"eq.{project_id}"},
                    headers={"Prefer": "return=representation"},
                )
                self._raise_for_postgrest_error(res)
                return len(res.json()) > 0
        except httpx.HTTPError as exc:
            logger.warning("Supabase delete_project network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def create_source(
        self, project_id: str, source: SourceRecord, *, owner_id: str | None = None
    ) -> SourceRecord:
        row_payload = {
            "id": source.source_id,
            "project_id": project_id,
            "source_type": str(source.source_type),
            "source_title": source.title,
            "content": source.content,
            "entered_by": source.entered_by,
            "client_confirmation": str(source.client_confirmation),
            "evidence_origin": str(source.evidence_origin),
            "source_date": source.source_date.isoformat() if source.source_date else None,
            "filename": source.filename,
            "page_number": source.page_number,
            "section": source.section,
            "revision": source.revision,
            "created_at": source.created_at.isoformat(),
            "updated_at": (source.updated_at or source.created_at).isoformat(),
        }
        try:
            async with self._client() as client:
                res = await client.post(
                    "/project_sources",
                    headers={"Prefer": "return=representation"},
                    json=row_payload,
                )
                self._raise_for_postgrest_error(res)
                return self._row_to_source(res.json()[0])
        except httpx.HTTPError as exc:
            logger.warning("Supabase create_source network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def list_sources(
        self, project_id: str, *, owner_id: str | None = None
    ) -> list[SourceRecord] | None:
        try:
            async with self._client() as client:
                proj_res = await client.get(
                    "/projects",
                    params={"id": f"eq.{project_id}", "select": "id"},
                )
                self._raise_for_postgrest_error(proj_res)
                if not proj_res.json():
                    return None

                res = await client.get(
                    "/project_sources",
                    params={
                        "project_id": f"eq.{project_id}",
                        "order": "created_at.asc",
                        "select": "*",
                    },
                )
                self._raise_for_postgrest_error(res)
                return [self._row_to_source(row) for row in res.json()]
        except httpx.HTTPError as exc:
            logger.warning("Supabase list_sources network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def update_source(
        self,
        project_id: str,
        source: SourceRecord,
        *,
        owner_id: str | None = None,
        expected_revision: int | None = None,
    ) -> SourceRecord:
        params: dict[str, str] = {
            "id": f"eq.{source.source_id}",
            "project_id": f"eq.{project_id}",
            "select": "*",
        }
        if expected_revision is not None:
            params["revision"] = f"eq.{expected_revision}"

        patch_body = {
            "source_type": str(source.source_type),
            "source_title": source.title,
            "content": source.content,
            "source_date": source.source_date.isoformat() if source.source_date else None,
            "revision": source.revision,
            "updated_at": (source.updated_at or source.created_at).isoformat(),
        }

        try:
            async with self._client() as client:
                res = await client.patch(
                    "/project_sources",
                    params=params,
                    headers={"Prefer": "return=representation"},
                    json=patch_body,
                )
                self._raise_for_postgrest_error(res)
                rows = res.json()
                if not rows:
                    if expected_revision is not None:
                        existing = await client.get(
                            "/project_sources",
                            params={
                                "id": f"eq.{source.source_id}",
                                "project_id": f"eq.{project_id}",
                                "select": "id",
                            },
                        )
                        if existing.status_code == 200 and existing.json():
                            raise RepositoryConflictError(
                                "Source revision mismatch. Refresh and retry."
                            )
                    raise RepositoryNotFoundError(
                        f"Source '{source.source_id}' not found in project '{project_id}'."
                    )
                return self._row_to_source(rows[0])
        except httpx.HTTPError as exc:
            logger.warning("Supabase update_source network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def delete_source(
        self, project_id: str, source_id: str, *, owner_id: str | None = None
    ) -> bool:
        try:
            async with self._client() as client:
                res = await client.delete(
                    "/project_sources",
                    params={"id": f"eq.{source_id}", "project_id": f"eq.{project_id}"},
                    headers={"Prefer": "return=representation"},
                )
                self._raise_for_postgrest_error(res)
                return len(res.json()) > 0
        except httpx.HTTPError as exc:
            logger.warning("Supabase delete_source network error: %s", type(exc).__name__)
            raise RepositoryUnavailableError("Database service is unavailable.") from exc

    async def save_sources(self, project_id: str, sources: list[SourceRecord]) -> None:
        raise NotImplementedError("Use create_source/update_source in Supabase mode.")

    async def get_brief(self, project_id: str) -> ProjectBrief | None:
        return None
