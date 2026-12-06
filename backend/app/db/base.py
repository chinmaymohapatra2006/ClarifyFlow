"""Repository protocols isolating storage (in-memory or Supabase PostgreSQL) from services."""

import logging
from typing import Protocol, runtime_checkable

import httpx

from app.core.exceptions import (
    RepositoryConflictError,
    RepositoryError,
    RepositoryNotFoundError,
    RepositoryUnavailableError,
)
from app.schemas.api_projects import ProjectSummaryResponse
from app.schemas.contracts import ProjectBrief, SourceRecord
from app.schemas.project import Project

__all__ = [
    "ProjectRepository",
    "RepositoryConflictError",
    "RepositoryError",
    "RepositoryNotFoundError",
    "RepositoryUnavailableError",
    "raise_for_postgrest_error",
]

logger = logging.getLogger(__name__)


@runtime_checkable
class ProjectRepository(Protocol):
    """Replaceable persistence contract for projects, sources, and briefs."""

    async def create_project(self, project: Project) -> Project:
        """Persist a new project and its initial sources atomically."""
        ...

    async def get_project(
        self, project_id: str, *, owner_id: str | None = None
    ) -> Project | None:
        """Retrieve a project and its sources by ID, or None if not found."""
        ...

    async def list_projects(self, *, owner_id: str | None = None) -> list[Project]:
        """List projects ordered consistently for the active repository."""
        ...

    async def list_project_summaries(
        self, *, owner_id: str | None = None
    ) -> list[ProjectSummaryResponse]:
        """List lightweight project summaries without loading full source content."""
        ...

    async def update_project(
        self,
        project: Project,
        *,
        owner_id: str | None = None,
        expected_revision: int | None = None,
    ) -> Project:
        """Persist updated project metadata and status with optional concurrency check."""
        ...

    async def delete_project(self, project_id: str, *, owner_id: str | None = None) -> bool:
        """Delete a project and its associated sources; return False if missing."""
        ...

    async def create_source(
        self, project_id: str, source: SourceRecord, *, owner_id: str | None = None
    ) -> SourceRecord:
        """Attach a new source record to an existing project."""
        ...

    async def list_sources(
        self, project_id: str, *, owner_id: str | None = None
    ) -> list[SourceRecord] | None:
        """List sources for a project, or None if the project does not exist."""
        ...

    async def update_source(
        self,
        project_id: str,
        source: SourceRecord,
        *,
        owner_id: str | None = None,
        expected_revision: int | None = None,
    ) -> SourceRecord:
        """Update an existing source within a project."""
        ...

    async def delete_source(
        self, project_id: str, source_id: str, *, owner_id: str | None = None
    ) -> bool:
        """Delete a source from a project; return False if missing."""
        ...

    async def save_sources(self, project_id: str, sources: list[SourceRecord]) -> None:
        """Persist source records for a project."""
        ...

    async def get_brief(self, project_id: str) -> ProjectBrief | None:
        """Retrieve the latest project brief if one exists."""
        ...


def raise_for_postgrest_error(response: httpx.Response, *, resource: str = "resource") -> None:
    """Translate Supabase PostgREST / PostgreSQL RPC errors into domain repository errors."""
    if response.status_code < 400:
        return

    pg_code = ""
    try:
        payload = response.json() if response.content else {}
        if isinstance(payload, dict):
            pg_code = str(payload.get("code") or "")
    except ValueError:
        pg_code = ""

    if response.status_code == 409 or pg_code in {"40001", "23505"}:
        raise RepositoryConflictError(f"Conflicting database state for {resource}.")
    if response.status_code in {401, 403, 404} or pg_code == "P0002":
        raise RepositoryNotFoundError(f"{resource.capitalize()} does not exist or is inaccessible.")

    logger.warning(
        "PostgREST error resource=%s status=%s code=%s",
        resource,
        response.status_code,
        pg_code or "none",
    )
    raise RepositoryError(f"Database operation failed for {resource}.")
