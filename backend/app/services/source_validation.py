"""Source record validation utilities."""

from pydantic import BaseModel, Field

from app.schemas.enums import ClientConfirmationState, EvidenceOrigin
from app.schemas.source import MEETING_NOTE_SOURCE_TYPES, SourceRecord


class SourceValidationResult(BaseModel):
    """Outcome of validating a SourceRecord."""

    is_valid: bool
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    is_client_verified: bool = False


def validate_source_record(source: SourceRecord) -> SourceValidationResult:
    """Validate source metadata, content, and client-verification provenance."""
    errors: list[str] = []
    warnings: list[str] = []

    if not source.content.strip():
        errors.append("Source content must not be blank.")

    if source.source_type in MEETING_NOTE_SOURCE_TYPES:
        if source.evidence_origin == EvidenceOrigin.CLIENT_DIRECT:
            errors.append(
                "Meeting or call notes cannot be classified as direct client communication."
            )
        if source.client_confirmation == ClientConfirmationState.UNVERIFIED:
            warnings.append(
                "Freelancer-entered meeting notes are unverified until confirmed by the client."
            )

    is_client_verified = (
        source.client_confirmation == ClientConfirmationState.CLIENT_APPROVED
        and source.source_type not in MEETING_NOTE_SOURCE_TYPES
    )

    return SourceValidationResult(
        is_valid=len(errors) == 0,
        warnings=warnings,
        errors=errors,
        is_client_verified=is_client_verified,
    )
