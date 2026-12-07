"""Project and source management service layer enforcing domain invariants and ownership."""

from datetime import UTC, datetime
from uuid import uuid4

from fastapi import status

from app.core.categories import DEFAULT_CATEGORIES
from app.core.exceptions import AppError
from app.db.base import (
    ProjectRepository,
    RepositoryConflictError,
    RepositoryError,
    RepositoryNotFoundError,
    RepositoryUnavailableError,
)
from app.schemas.api_projects import (
    MAX_SOURCES_PER_PROJECT,
    IntakeValidationResponse,
    ProjectCreateRequest,
    ProjectListResponse,
    ProjectUpdateRequest,
    SourceCreateRequest,
    SourceUpdateRequest,
)
from app.schemas.enums import (
    ClientConfirmationState,
    EvidenceOrigin,
    WorkflowStatus,
)
from app.schemas.project import Project
from app.schemas.source import MEETING_NOTE_SOURCE_TYPES, SourceRecord
from app.services.source_validation import validate_source_record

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


class ProjectService:
    """Authoritative backend business logic for projects, sources, and intake validation."""

    def __init__(self, repository: ProjectRepository) -> None:
        self._repository = repository

    @staticmethod
    def _validate_category(category: str) -> str:
        if category not in DEFAULT_CATEGORIES:
            raise AppError(
                f"Unsupported project category '{category}'.",
                code="INVALID_CATEGORY",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                details={"allowed_categories": sorted(DEFAULT_CATEGORIES.keys())},
            )
        return category

    @staticmethod
    def _map_repository_error(exc: RepositoryError, fallback_message: str) -> AppError:
        if isinstance(exc, RepositoryUnavailableError):
            return AppError(
                "Database service is temporarily unavailable.",
                code="DATABASE_UNAVAILABLE",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if isinstance(exc, RepositoryNotFoundError):
            return AppError(
                "The requested resource was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if isinstance(exc, RepositoryConflictError):
            return AppError(
                "Conflicting update detected. Refresh and retry.",
                code="CONFLICT",
                status_code=status.HTTP_409_CONFLICT,
            )
        return AppError(
            fallback_message,
            code="REPOSITORY_ERROR",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    @staticmethod
    def _build_source_record(
        project_id: str,
        payload: SourceCreateRequest,
        now: datetime,
    ) -> SourceRecord:
        is_meeting_note = payload.source_type in MEETING_NOTE_SOURCE_TYPES

        if is_meeting_note:
            if payload.evidence_origin == EvidenceOrigin.CLIENT_DIRECT:
                raise AppError(
                    "Meeting or call notes cannot be marked as direct client communication.",
                    code="INVALID_SOURCE_PROVENANCE",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            if payload.client_confirmation == ClientConfirmationState.CLIENT_APPROVED:
                raise AppError(
                    "Meeting or call notes cannot be created as client-approved.",
                    code="INVALID_CONFIRMATION_STATE",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            resolved_origin = payload.evidence_origin or EvidenceOrigin.FREELANCER_MEETING_NOTES
            resolved_confirmation = ClientConfirmationState.UNVERIFIED
        else:
            resolved_origin = payload.evidence_origin or EvidenceOrigin.CLIENT_DIRECT
            resolved_confirmation = payload.client_confirmation

        source = SourceRecord(
            source_id=f"src_{uuid4().hex[:12]}",
            project_id=project_id,
            source_type=payload.source_type,
            title=payload.title,
            content=payload.content,
            entered_by=payload.entered_by,
            client_confirmation=resolved_confirmation,
            evidence_origin=resolved_origin,
            source_date=payload.source_date,
            created_at=now,
            updated_at=now,
            revision=1,
            filename=payload.filename,
            page_number=payload.page_number,
            section=payload.section,
        )

        validation = validate_source_record(source)
        if not validation.is_valid:
            raise AppError(
                "; ".join(validation.errors),
                code="SOURCE_VALIDATION_FAILED",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        return source

    async def create_project(
        self, payload: ProjectCreateRequest, *, owner_id: str = "dev-local-user"
    ) -> Project:
        """Validate metadata and optional initial sources, then persist atomically."""
        self._validate_category(payload.category)
        now = datetime.now(UTC)
        project_id = f"proj_{uuid4().hex[:12]}"

        sources = [
            self._build_source_record(project_id, src_req, now) for src_req in payload.sources
        ]

        project = Project(
            project_id=project_id,
            owner_id=owner_id,
            title=payload.title,
            description=payload.description.strip(),
            category=payload.category,
            created_at=now,
            updated_at=now,
            workflow_status=(
                WorkflowStatus.INPUT_ADDED if sources else WorkflowStatus.NEW_PROJECT
            ),
            revision=1,
            analysis_stale=False,
            sources=sources,
        )

        try:
            return await self._repository.create_project(project)
        except RepositoryConflictError as exc:
            raise AppError(
                "Unable to create project due to an identifier conflict.",
                code="PROJECT_CONFLICT",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc
        except RepositoryError as exc:
            raise self._map_repository_error(exc, "Unable to store project.") from exc

    async def get_project(
        self, project_id: str, *, owner_id: str | None = None
    ) -> Project:
        """Retrieve an owned project and its sources or raise 404."""
        try:
            project = await self._repository.get_project(project_id, owner_id=owner_id)
        except RepositoryError as exc:
            raise self._map_repository_error(exc, "Unable to retrieve project.") from exc

        if project is None:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return project

    async def list_projects(
        self,
        *,
        owner_id: str | None = None,
        storage_mode: str = "in_memory_development",
        limit: int = 100,
        offset: int = 0,
    ) -> ProjectListResponse:
        """Return lightweight summaries for projects owned by the caller."""
        try:
            summaries = await self._repository.list_project_summaries(
                owner_id=owner_id,
                limit=limit,
                offset=offset,
            )
        except RepositoryError as exc:
            raise self._map_repository_error(exc, "Unable to list projects.") from exc

        return ProjectListResponse(
            items=summaries,
            total=len(summaries),
            storage_mode=storage_mode,
        )

    async def update_project(
        self,
        project_id: str,
        payload: ProjectUpdateRequest,
        *,
        owner_id: str | None = None,
    ) -> Project:
        """Update permitted project metadata while preserving ID, owner, and sources."""
        existing = await self.get_project(project_id, owner_id=owner_id)

        updates: dict[str, object] = {
            "updated_at": datetime.now(UTC),
            "revision": existing.revision + 1,
        }
        if payload.title is not None:
            updates["title"] = payload.title
        if payload.description is not None:
            updates["description"] = payload.description.strip()
        if payload.category is not None:
            updates["category"] = self._validate_category(payload.category)

        updated = existing.model_copy(update=updates)
        try:
            return await self._repository.update_project(
                updated,
                owner_id=owner_id,
                expected_revision=payload.expected_revision,
            )
        except RepositoryConflictError as exc:
            raise AppError(
                "Project was modified concurrently. Refresh and retry your edit.",
                code="PROJECT_REVISION_CONFLICT",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc
        except RepositoryNotFoundError as exc:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            ) from exc
        except RepositoryError as exc:
            raise self._map_repository_error(exc, "Unable to update project.") from exc

    async def delete_project(
        self, project_id: str, *, owner_id: str | None = None
    ) -> None:
        """Delete an owned project and its draft sources or raise 404."""
        try:
            deleted = await self._repository.delete_project(project_id, owner_id=owner_id)
        except RepositoryError as exc:
            raise self._map_repository_error(exc, "Unable to delete project.") from exc

        if not deleted:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

    async def add_source(
        self,
        project_id: str,
        payload: SourceCreateRequest,
        *,
        owner_id: str | None = None,
    ) -> SourceRecord:
        """Validate and attach a new source to an owned project."""
        project = await self.get_project(project_id, owner_id=owner_id)
        if len(project.sources) >= MAX_SOURCES_PER_PROJECT:
            raise AppError(
                f"Maximum source limit ({MAX_SOURCES_PER_PROJECT}) reached for this project.",
                code="SOURCE_LIMIT_EXCEEDED",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                details={"max_sources": MAX_SOURCES_PER_PROJECT},
            )
        now = datetime.now(UTC)
        source = self._build_source_record(project_id, payload, now)

        created: SourceRecord | None = None
        try:
            created = await self._repository.create_source(
                project_id, source, owner_id=owner_id
            )
            next_status = (
                WorkflowStatus.INPUT_ADDED
                if project.workflow_status == WorkflowStatus.NEW_PROJECT
                else project.workflow_status
            )
            should_mark_stale = project.analysis_stale or (
                project.workflow_status in _POST_ANALYSIS_STATUSES
            )
            await self._repository.update_project(
                project.model_copy(
                    update={
                        "sources": [*project.sources, created],
                        "workflow_status": next_status,
                        "analysis_stale": should_mark_stale,
                        "updated_at": now,
                    }
                ),
                owner_id=owner_id,
                include_sources=False,
            )
            return created
        except RepositoryNotFoundError as exc:
            if created is not None:
                try:
                    await self._repository.delete_source(
                        project_id, created.source_id, owner_id=owner_id
                    )
                except RepositoryError:
                    pass
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            ) from exc
        except RepositoryError as exc:
            if created is not None:
                try:
                    await self._repository.delete_source(
                        project_id, created.source_id, owner_id=owner_id
                    )
                except RepositoryError:
                    pass
            raise self._map_repository_error(exc, "Unable to save source.") from exc

    async def list_sources(
        self, project_id: str, *, owner_id: str | None = None
    ) -> list[SourceRecord]:
        """Retrieve all sources belonging to an owned project."""
        try:
            sources = await self._repository.list_sources(project_id, owner_id=owner_id)
        except RepositoryError as exc:
            raise self._map_repository_error(exc, "Unable to list sources.") from exc

        if sources is None:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return sources

    async def update_source(
        self,
        project_id: str,
        source_id: str,
        payload: SourceUpdateRequest,
        *,
        owner_id: str | None = None,
    ) -> SourceRecord:
        """Update an existing source within an owned project while preserving ID and provenance."""
        project = await self.get_project(project_id, owner_id=owner_id)
        existing = next(
            (src for src in project.sources if src.source_id == source_id),
            None,
        )
        if existing is None:
            raise AppError(
                f"Source '{source_id}' was not found in project '{project_id}'.",
                code="SOURCE_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        now = datetime.now(UTC)
        next_source_type = payload.source_type or existing.source_type
        next_evidence_origin = existing.evidence_origin

        if (
            next_source_type in MEETING_NOTE_SOURCE_TYPES
            and next_evidence_origin == EvidenceOrigin.CLIENT_DIRECT
        ):
            raise AppError(
                "Cannot change a direct client written source into meeting notes "
                "without preserving provenance.",
                code="INVALID_SOURCE_PROVENANCE",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        if (
            next_source_type not in MEETING_NOTE_SOURCE_TYPES
            and existing.source_type in MEETING_NOTE_SOURCE_TYPES
        ):
            raise AppError(
                "Cannot convert freelancer meeting notes into a direct written client source.",
                code="INVALID_SOURCE_PROVENANCE",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        next_title = existing.title if payload.title is None else payload.title
        next_content = existing.content if payload.content is None else payload.content
        if payload.clear_source_date:
            next_date = None
        elif payload.source_date is not None:
            next_date = payload.source_date
        else:
            next_date = existing.source_date

        updated_source = existing.model_copy(
            update={
                "source_type": next_source_type,
                "title": next_title,
                "content": next_content,
                "source_date": next_date,
                "updated_at": now,
                "revision": existing.revision + 1,
            }
        )

        validation = validate_source_record(updated_source)
        if not validation.is_valid:
            raise AppError(
                "; ".join(validation.errors),
                code="SOURCE_VALIDATION_FAILED",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        try:
            saved_source = await self._repository.update_source(
                project_id,
                updated_source,
                owner_id=owner_id,
                expected_revision=payload.expected_revision,
            )
            fresh_project = await self._repository.get_project(project_id, owner_id=owner_id)
            if (
                fresh_project is not None
                and not fresh_project.analysis_stale
                and fresh_project.workflow_status in _POST_ANALYSIS_STATUSES
            ):
                await self._repository.update_project(
                    fresh_project.model_copy(
                        update={
                            "analysis_stale": True,
                            "updated_at": now,
                        }
                    ),
                    owner_id=owner_id,
                    include_sources=False,
                )
            return saved_source
        except RepositoryConflictError as exc:
            raise AppError(
                "Source was modified concurrently. Refresh and retry your edit.",
                code="SOURCE_REVISION_CONFLICT",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc
        except RepositoryNotFoundError as exc:
            raise AppError(
                f"Source '{source_id}' was not found.",
                code="SOURCE_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            ) from exc
        except RepositoryError as exc:
            raise self._map_repository_error(exc, "Unable to update source.") from exc

    async def delete_source(
        self,
        project_id: str,
        source_id: str,
        *,
        owner_id: str | None = None,
    ) -> None:
        """Delete one source and re-evaluate parent project workflow status."""
        project = await self.get_project(project_id, owner_id=owner_id)
        try:
            deleted = await self._repository.delete_source(
                project_id, source_id, owner_id=owner_id
            )
        except RepositoryNotFoundError as exc:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            ) from exc
        except RepositoryError as exc:
            raise self._map_repository_error(exc, "Unable to delete source.") from exc

        if not deleted:
            raise AppError(
                f"Source '{source_id}' was not found in project '{project_id}'.",
                code="SOURCE_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        remaining_sources = [src for src in project.sources if src.source_id != source_id]
        next_status = project.workflow_status
        if len(remaining_sources) == 0:
            next_status = WorkflowStatus.NEW_PROJECT
        elif project.workflow_status == WorkflowStatus.READY_FOR_ANALYSIS:
            next_status = WorkflowStatus.INPUT_ADDED

        should_mark_stale = project.analysis_stale or (
            project.workflow_status in _POST_ANALYSIS_STATUSES
        )
        try:
            await self._repository.update_project(
                project.model_copy(
                    update={
                        "sources": remaining_sources,
                        "workflow_status": next_status,
                        "analysis_stale": should_mark_stale,
                        "updated_at": datetime.now(UTC),
                    }
                ),
                owner_id=owner_id,
                include_sources=False,
            )
        except RepositoryError as exc:
            raise self._map_repository_error(
                exc, "Unable to update project metadata after source deletion."
            ) from exc

    async def complete_intake(
        self, project_id: str, *, owner_id: str | None = None
    ) -> IntakeValidationResponse:
        """Validate project metadata and sources to mark intake ready for future analysis."""
        project = await self.get_project(project_id, owner_id=owner_id)
        errors: list[str] = []

        if not project.title.strip():
            errors.append("Project title is required.")
        if project.category not in DEFAULT_CATEGORIES:
            errors.append(f"Project category '{project.category}' is invalid.")
        if len(project.sources) == 0:
            errors.append("At least one valid source is required to complete intake.")

        seen_ids: set[str] = set()
        for src in project.sources:
            if src.source_id in seen_ids:
                errors.append(f"Duplicate source ID '{src.source_id}'.")
            seen_ids.add(src.source_id)
            if src.project_id != project.project_id:
                errors.append(f"Source '{src.source_id}' has mismatched project_id.")
            src_check = validate_source_record(src)
            if not src_check.is_valid:
                errors.extend(src_check.errors)

        if errors:
            raise AppError(
                "Project intake validation failed.",
                code="INTAKE_INCOMPLETE",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                details={"errors": errors},
            )

        now = datetime.now(UTC)
        next_status = (
            WorkflowStatus.READY_FOR_ANALYSIS
            if project.workflow_status
            in {
                WorkflowStatus.NEW_PROJECT,
                WorkflowStatus.INPUT_ADDED,
                WorkflowStatus.READY_FOR_ANALYSIS,
            }
            else project.workflow_status
        )
        updated_project = project.model_copy(
            update={
                "workflow_status": next_status,
                "analysis_stale": project.analysis_stale,
                "updated_at": now,
            }
        )
        try:
            saved = await self._repository.update_project(
                updated_project, owner_id=owner_id
            )
        except RepositoryError as exc:
            raise self._map_repository_error(exc, "Unable to update intake status.") from exc

        return IntakeValidationResponse(
            project_id=saved.project_id,
            is_valid=True,
            workflow_status=saved.workflow_status,
            source_count=len(saved.sources),
            errors=[],
            message=(
                "Project intake validated and ready for future AI analysis. "
                "No AI extraction or client approval has been performed."
            ),
            project=saved,
        )
