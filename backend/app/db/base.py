"""Repository protocols isolating storage (in-memory or Supabase PostgreSQL) from services."""

from typing import Protocol, runtime_checkable

from app.schemas.api_projects import ProjectSummaryResponse
from app.schemas.contracts import ProjectBrief, SourceRecord
from app.schemas.project import Project


class RepositoryError(Exception):
    """Base storage error insulated from backend-specific driver exceptions."""


class RepositoryNotFoundError(RepositoryError):
    """Raised when a requested project or source does not exist or is inaccessible."""


class RepositoryConflictError(RepositoryError):
    """Raised on conflicting state or optimistic concurrency revision mismatch."""


class RepositoryUnavailableError(RepositoryError):
    """Raised when the backing database service cannot be reached or times out."""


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
