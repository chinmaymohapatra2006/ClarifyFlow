"""SourceRecord schema representing raw client inputs and meeting notes."""

from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.schemas.enums import ClientConfirmationState, EvidenceOrigin, SourceType

MEETING_NOTE_SOURCE_TYPES = frozenset(
    {
        SourceType.PHONE_CALL_NOTES,
        SourceType.VIRTUAL_MEETING_NOTES,
        SourceType.IN_PERSON_MEETING_NOTES,
    }
)


class SourceRecord(BaseModel):
    """Immutable record of an original client message, email, note, or document.

    Freelancer-entered meeting notes remain distinct from direct written client
    communications and default to unverified until independently confirmed.
    """

    source_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    source_type: SourceType
    title: str | None = Field(default=None)
    content: str = Field(..., min_length=1)
    entered_by: str = Field(..., min_length=1)
    client_confirmation: ClientConfirmationState = Field(
        default=ClientConfirmationState.UNVERIFIED
    )
    evidence_origin: EvidenceOrigin = Field(default=EvidenceOrigin.CLIENT_DIRECT)
    source_date: datetime | None = Field(default=None)
    created_at: datetime
    updated_at: datetime | None = Field(default=None)
    revision: int = Field(default=1, ge=1)

    # Future document evidence metadata
    filename: str | None = Field(default=None)
    page_number: int | None = Field(default=None, ge=1)
    section: str | None = Field(default=None)

    @field_validator("content")
    @classmethod
    def content_must_not_be_blank(cls, value: str) -> str:
        """Reject whitespace-only source content."""
        if not value.strip():
            raise ValueError("Source content cannot be blank or whitespace only.")
        return value
