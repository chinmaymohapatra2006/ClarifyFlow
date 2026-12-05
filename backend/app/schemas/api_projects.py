"""API request and response schemas for Project and Source management endpoints."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.schemas.enums import (
    ClientConfirmationState,
    EvidenceOrigin,
    SourceType,
    WorkflowStatus,
)
from app.schemas.project import Project
from app.schemas.source import SourceRecord

MAX_PROJECT_TITLE_LENGTH = 120
MAX_PROJECT_DESCRIPTION_LENGTH = 1000
MAX_SOURCE_TITLE_LENGTH = 120
MAX_SOURCE_CONTENT_LENGTH = 15000
MAX_SOURCES_PER_PROJECT = 25


class SourceCreateRequest(BaseModel):
    """Validated payload for creating a client message or manual meeting note source."""

    source_type: SourceType
    title: str | None = Field(default=None, max_length=MAX_SOURCE_TITLE_LENGTH)
    content: str = Field(..., min_length=1, max_length=MAX_SOURCE_CONTENT_LENGTH)
    entered_by: str = Field(default="freelancer", min_length=1, max_length=120)
    client_confirmation: ClientConfirmationState = Field(
        default=ClientConfirmationState.UNVERIFIED
    )
    evidence_origin: EvidenceOrigin | None = Field(default=None)
    source_date: datetime | None = Field(default=None)
    filename: str | None = Field(default=None, max_length=255)
    page_number: int | None = Field(default=None, ge=1)
    section: str | None = Field(default=None, max_length=255)

    @field_validator("content")
    @classmethod
    def reject_blank_content(cls, value: str) -> str:
        """Preserve exact wording while rejecting blank/whitespace-only content."""
        if not value.strip():
            raise ValueError("Source content cannot be empty or whitespace only.")
        return value

    @field_validator("title")
    @classmethod
    def normalize_optional_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None


class SourceUpdateRequest(BaseModel):
    """Validated partial update payload for an existing SourceRecord."""

    source_type: SourceType | None = Field(default=None)
    title: str | None = Field(default=None, max_length=MAX_SOURCE_TITLE_LENGTH)
    content: str | None = Field(default=None, min_length=1, max_length=MAX_SOURCE_CONTENT_LENGTH)
    source_date: datetime | None = Field(default=None)
    clear_source_date: bool = Field(default=False)
    expected_revision: int | None = Field(default=None, ge=1)

    @field_validator("content")
    @classmethod
    def reject_blank_content_if_provided(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Source content cannot be empty or whitespace only.")
        return value

    @field_validator("title")
    @classmethod
    def normalize_optional_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None


class ProjectCreateRequest(BaseModel):
    """Validated payload for creating a new Project with optional initial sources."""

    title: str = Field(..., min_length=1, max_length=MAX_PROJECT_TITLE_LENGTH)
    description: str = Field(default="", max_length=MAX_PROJECT_DESCRIPTION_LENGTH)
    category: str = Field(..., min_length=1, max_length=64)
    sources: list[SourceCreateRequest] = Field(
        default_factory=list, max_length=MAX_SOURCES_PER_PROJECT
    )

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Project title cannot be empty.")
        return trimmed


class ProjectUpdateRequest(BaseModel):
    """Validated partial update payload for project metadata."""

    title: str | None = Field(default=None, min_length=1, max_length=MAX_PROJECT_TITLE_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_PROJECT_DESCRIPTION_LENGTH)
    category: str | None = Field(default=None, min_length=1, max_length=64)
    expected_revision: int | None = Field(default=None, ge=1)

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank_if_provided(cls, value: str | None) -> str | None:
        if value is not None:
            trimmed = value.strip()
            if not trimmed:
                raise ValueError("Project title cannot be empty.")
            return trimmed
        return value


class ProjectSummaryResponse(BaseModel):
    """Lightweight project summary returned by list endpoints without full source bodies."""

    project_id: str
    owner_id: str | None = None
    title: str
    description: str
    category: str
    workflow_status: WorkflowStatus
    revision: int = 1
    analysis_stale: bool = False
    source_count: int
    created_at: datetime
    updated_at: datetime


class ProjectListResponse(BaseModel):
    """Paginatable list envelope for development-session projects."""

    items: list[ProjectSummaryResponse] = Field(default_factory=list)
    total: int
    storage_mode: str = Field(default="in_memory_development")


class IntakeValidationResponse(BaseModel):
    """Response returned when validating and completing project intake."""

    project_id: str
    is_valid: bool
    workflow_status: WorkflowStatus
    source_count: int
    errors: list[str] = Field(default_factory=list)
    message: str
    project: Project


class APIErrorDetail(BaseModel):
    """Machine-readable error payload."""

    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class APIErrorResponse(BaseModel):
    """Consistent error envelope returned across all ClarifyFlow API routes."""

    error: APIErrorDetail


ProjectResponse = Project
SourceResponse = SourceRecord
