"""EvidenceRecord schema linking requirements to exact source quotations."""

from pydantic import BaseModel, Field, model_validator

from app.schemas.enums import EvidenceVerificationStatus


class EvidenceRecord(BaseModel):
    """Traceable quotation or document reference supporting a requirement.

    Exact-text verification checks provenance against the referenced source;
    it does not establish semantic correctness or client approval.
    """

    evidence_id: str = Field(..., min_length=1)
    requirement_id: str = Field(..., min_length=1)
    source_id: str = Field(..., min_length=1)
    quoted_text: str = Field(default="")
    start_offset: int | None = Field(default=None, ge=0)
    end_offset: int | None = Field(default=None, ge=0)
    page_number: int | None = Field(default=None, ge=1)
    section: str | None = Field(default=None)
    verification_status: EvidenceVerificationStatus = Field(
        default=EvidenceVerificationStatus.UNVERIFIED
    )

    @model_validator(mode="after")
    def validate_offset_pair(self) -> "EvidenceRecord":
        """Ensure start_offset and end_offset are consistent when provided."""
        if (self.start_offset is None) != (self.end_offset is None):
            raise ValueError("Both start_offset and end_offset must be provided together.")
        if (
            self.start_offset is not None
            and self.end_offset is not None
            and self.end_offset < self.start_offset
        ):
            raise ValueError("end_offset must be greater than or equal to start_offset.")
        return self
