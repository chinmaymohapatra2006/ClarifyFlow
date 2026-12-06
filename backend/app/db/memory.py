"""Thread/async-safe in-memory development repository.

This implementation is intentionally temporary for local development and isolated
tests before Supabase PostgreSQL persistence is enabled. Records are lost on restart.
"""

import asyncio
from copy import deepcopy
from datetime import UTC, datetime

from app.db.base import RepositoryConflictError, RepositoryNotFoundError
from app.schemas.api_projects import ProjectSummaryResponse
from app.schemas.contracts import ProjectBrief, SourceRecord
from app.schemas.enums import WorkflowStatus
from app.schemas.project import Project

_POST_ANALYSIS_STATUSES = frozenset(
    {
        WorkflowStatus.ANALYSIS_PENDING,
        WorkflowStatus.ANALYSIS_COMPLETED,
        WorkflowStatus.HUMAN_REVIEW_PENDING,
        WorkflowStatus.CLARIFICATION_PENDING,
        WorkflowStatus.DRAFT_BRIEF_AVAILABLE,
        WorkflowStatus.BRIEF_REVIEWED,
    }
)


class InMemoryProjectRepository:
    """In-memory implementation of ProjectRepository with ownership and revision checks."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._projects: dict[str, Project] = {}

    @staticmethod
    def _is_owned_by(project: Project, owner_id: str | None) -> bool:
        if owner_id is None:
            return True
        return project.owner_id == owner_id

    async def create_project(self, project: Project) -> Project:
        async with self._lock:
            if project.project_id in self._projects:
                raise RepositoryConflictError(
                    f"Project '{project.project_id}' already exists."
                )
            source_ids = [src.source_id for src in project.sources]
            if len(source_ids) != len(set(source_ids)):
                raise RepositoryConflictError("Duplicate source IDs within project creation batch.")
            stored = deepcopy(project)
            self._projects[stored.project_id] = stored
            return deepcopy(stored)

    async def get_project(
        self, project_id: str, *, owner_id: str | None = None
    ) -> Project | None:
        async with self._lock:
            project = self._projects.get(project_id)
            if project is None or not self._is_owned_by(project, owner_id):
                return None
            return deepcopy(project)

    async def list_projects(self, *, owner_id: str | None = None) -> list[Project]:
        async with self._lock:
            projects = sorted(
                (p for p in self._projects.values() if self._is_owned_by(p, owner_id)),
                key=lambda item: (item.updated_at, item.project_id),
                reverse=True,
            )
            return [deepcopy(item) for item in projects]

    async def list_project_summaries(
        self, *, owner_id: str | None = None
    ) -> list[ProjectSummaryResponse]:
        async with self._lock:
            projects = sorted(
                (p for p in self._projects.values() if self._is_owned_by(p, owner_id)),
                key=lambda item: (item.updated_at, item.project_id),
                reverse=True,
            )
            return [
                ProjectSummaryResponse(
                    project_id=proj.project_id,
                    owner_id=proj.owner_id,
                    title=proj.title,
                    description=proj.description,
                    category=proj.category,
                    workflow_status=proj.workflow_status,
                    revision=proj.revision,
                    analysis_stale=proj.analysis_stale,
                    source_count=len(proj.sources),
                    created_at=proj.created_at,
                    updated_at=proj.updated_at,
                )
                for proj in projects
            ]

    async def update_project(
        self,
        project: Project,
        *,
        owner_id: str | None = None,
        expected_revision: int | None = None,
    ) -> Project:
        async with self._lock:
            existing = self._projects.get(project.project_id)
            if existing is None or not self._is_owned_by(existing, owner_id):
                raise RepositoryNotFoundError(f"Project '{project.project_id}' not found.")
            if expected_revision is not None and existing.revision != expected_revision:
                raise RepositoryConflictError(
                    f"Project '{project.project_id}' revision mismatch: "
                    f"expected {expected_revision}, actual {existing.revision}."
                )
            stored = deepcopy(project)
            self._projects[stored.project_id] = stored
            return deepcopy(stored)

    async def delete_project(self, project_id: str, *, owner_id: str | None = None) -> bool:
        async with self._lock:
            existing = self._projects.get(project_id)
            if existing is None or not self._is_owned_by(existing, owner_id):
                return False
            self._projects.pop(project_id, None)
            return True

    async def create_source(
        self, project_id: str, source: SourceRecord, *, owner_id: str | None = None
    ) -> SourceRecord:
        async with self._lock:
            project = self._projects.get(project_id)
            if project is None or not self._is_owned_by(project, owner_id):
                raise RepositoryNotFoundError(f"Project '{project_id}' not found.")
            if any(existing.source_id == source.source_id for existing in project.sources):
                raise RepositoryConflictError(
                    f"Source '{source.source_id}' already exists in project '{project_id}'."
                )
            stored_source = deepcopy(source)
            should_mark_stale = project.analysis_stale or (
                project.workflow_status in _POST_ANALYSIS_STATUSES
            )
            updated_project = project.model_copy(
                update={
                    "sources": [*project.sources, stored_source],
                    "analysis_stale": should_mark_stale,
                    "updated_at": stored_source.created_at,
                }
            )
            self._projects[project_id] = updated_project
            return deepcopy(stored_source)

    async def list_sources(
        self, project_id: str, *, owner_id: str | None = None
    ) -> list[SourceRecord] | None:
        async with self._lock:
            project = self._projects.get(project_id)
            if project is None or not self._is_owned_by(project, owner_id):
                return None
            return deepcopy(project.sources)

    async def update_source(
        self,
        project_id: str,
        source: SourceRecord,
        *,
        owner_id: str | None = None,
        expected_revision: int | None = None,
    ) -> SourceRecord:
        async with self._lock:
            project = self._projects.get(project_id)
            if project is None or not self._is_owned_by(project, owner_id):
                raise RepositoryNotFoundError(f"Project '{project_id}' not found.")

            idx = next(
                (i for i, item in enumerate(project.sources) if item.source_id == source.source_id),
                None,
            )
            if idx is None:
                raise RepositoryNotFoundError(
                    f"Source '{source.source_id}' not found in project '{project_id}'."
                )

            existing = project.sources[idx]
            if expected_revision is not None and existing.revision != expected_revision:
                raise RepositoryConflictError(
                    f"Source '{source.source_id}' revision mismatch: "
                    f"expected {expected_revision}, actual {existing.revision}."
                )

            stored_source = deepcopy(source)
            new_sources = list(project.sources)
            new_sources[idx] = stored_source
            should_mark_stale = project.analysis_stale or (
                project.workflow_status in _POST_ANALYSIS_STATUSES
            )
            self._projects[project_id] = project.model_copy(
                update={
                    "sources": new_sources,
                    "analysis_stale": should_mark_stale,
                    "updated_at": stored_source.updated_at or datetime.now(UTC),
                }
            )
            return deepcopy(stored_source)

    async def delete_source(
        self, project_id: str, source_id: str, *, owner_id: str | None = None
    ) -> bool:
        async with self._lock:
            project = self._projects.get(project_id)
            if project is None or not self._is_owned_by(project, owner_id):
                raise RepositoryNotFoundError(f"Project '{project_id}' not found.")

            remaining = [item for item in project.sources if item.source_id != source_id]
            if len(remaining) == len(project.sources):
                return False

            should_mark_stale = project.analysis_stale or (
                project.workflow_status in _POST_ANALYSIS_STATUSES
            )
            self._projects[project_id] = project.model_copy(
                update={
                    "sources": remaining,
                    "analysis_stale": should_mark_stale,
                    "updated_at": datetime.now(UTC),
                }
            )
            return True

    async def save_sources(self, project_id: str, sources: list[SourceRecord]) -> None:
        async with self._lock:
            project = self._projects.get(project_id)
            if project is None:
                raise RepositoryNotFoundError(f"Project '{project_id}' not found.")
            self._projects[project_id] = project.model_copy(update={"sources": deepcopy(sources)})

    async def get_brief(self, project_id: str) -> ProjectBrief | None:
        async with self._lock:
            project = self._projects.get(project_id)
            if project is None:
                return None
            return deepcopy(project.brief)

    async def clear(self) -> None:
        """Reset all in-memory records (used in isolated tests)."""
        async with self._lock:
            self._projects.clear()
