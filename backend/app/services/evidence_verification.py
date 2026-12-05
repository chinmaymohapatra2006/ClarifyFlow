"""Deterministic, Unicode-safe evidence verification utility."""

from collections.abc import Mapping

from pydantic import BaseModel, Field

from app.schemas.enums import EvidenceVerificationStatus, RequirementClassification, SourceType
from app.schemas.evidence import EvidenceRecord
from app.schemas.requirement import RequirementRecord
from app.schemas.source import MEETING_NOTE_SOURCE_TYPES, SourceRecord

SEMANTIC_CAVEAT = (
    "Exact-text match confirms the quote appears in the source, not semantic correctness."
)


class EvidenceVerificationResult(BaseModel):
    """Result of deterministic evidence verification against its referenced SourceRecord."""

    evidence_id: str
    is_valid: bool
    status: EvidenceVerificationStatus
    source_type: SourceType | None = None
    requires_human_review: bool = False
    reasons: list[str] = Field(default_factory=list)
    semantic_caveat: str = Field(default=SEMANTIC_CAVEAT)
    verified_record: EvidenceRecord | None = None


def verify_evidence_record(
    evidence: EvidenceRecord,
    sources_by_id: Mapping[str, SourceRecord],
    requirements_by_id: Mapping[str, RequirementRecord] | None = None,
) -> EvidenceVerificationResult:
    """Verify an EvidenceRecord against its referenced source and requirement.

    Checks source existence, non-empty quote, exact Unicode substring matching,
    optional character offsets, and missing-requirement fabrication rules.
    """
    if requirements_by_id and evidence.requirement_id in requirements_by_id:
        req = requirements_by_id[evidence.requirement_id]
        if req.classification == RequirementClassification.MISSING:
            updated = evidence.model_copy(
                update={
                    "verification_status": (
                        EvidenceVerificationStatus.NOT_APPLICABLE_MISSING_REQUIREMENT
                    )
                }
            )
            return EvidenceVerificationResult(
                evidence_id=evidence.evidence_id,
                is_valid=False,
                status=EvidenceVerificationStatus.NOT_APPLICABLE_MISSING_REQUIREMENT,
                requires_human_review=True,
                reasons=["Missing requirements must not have fabricated evidence quotes."],
                verified_record=updated,
            )

    source = sources_by_id.get(evidence.source_id)
    if source is None:
        updated = evidence.model_copy(
            update={"verification_status": EvidenceVerificationStatus.MISSING_SOURCE}
        )
        return EvidenceVerificationResult(
            evidence_id=evidence.evidence_id,
            is_valid=False,
            status=EvidenceVerificationStatus.MISSING_SOURCE,
            requires_human_review=True,
            reasons=[f"Referenced source '{evidence.source_id}' does not exist."],
            verified_record=updated,
        )

    if not evidence.quoted_text.strip():
        updated = evidence.model_copy(
            update={"verification_status": EvidenceVerificationStatus.UNVERIFIED}
        )
        return EvidenceVerificationResult(
            evidence_id=evidence.evidence_id,
            is_valid=False,
            status=EvidenceVerificationStatus.UNVERIFIED,
            source_type=source.source_type,
            requires_human_review=True,
            reasons=["Evidence quoted_text must not be empty."],
            verified_record=updated,
        )

    if evidence.start_offset is not None and evidence.end_offset is not None:
        sliced = source.content[evidence.start_offset : evidence.end_offset]
        if sliced != evidence.quoted_text:
            updated = evidence.model_copy(
                update={"verification_status": EvidenceVerificationStatus.OFFSET_MISMATCH}
            )
            return EvidenceVerificationResult(
                evidence_id=evidence.evidence_id,
                is_valid=False,
                status=EvidenceVerificationStatus.OFFSET_MISMATCH,
                source_type=source.source_type,
                requires_human_review=True,
                reasons=["Provided character offsets do not match the quoted text."],
                verified_record=updated,
            )
    elif evidence.quoted_text not in source.content:
        updated = evidence.model_copy(
            update={"verification_status": EvidenceVerificationStatus.QUOTE_NOT_FOUND}
        )
        return EvidenceVerificationResult(
            evidence_id=evidence.evidence_id,
            is_valid=False,
            status=EvidenceVerificationStatus.QUOTE_NOT_FOUND,
            source_type=source.source_type,
            requires_human_review=True,
            reasons=["Quoted text does not appear verbatim in the referenced source."],
            verified_record=updated,
        )

    is_meeting_note = source.source_type in MEETING_NOTE_SOURCE_TYPES
    updated = evidence.model_copy(
        update={"verification_status": EvidenceVerificationStatus.VERIFIED_EXACT_MATCH}
    )
    return EvidenceVerificationResult(
        evidence_id=evidence.evidence_id,
        is_valid=True,
        status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
        source_type=source.source_type,
        requires_human_review=is_meeting_note,
        reasons=[],
        verified_record=updated,
    )
