"""Requirement validation utilities enforcing classification and scope invariants."""

from collections.abc import Mapping

from pydantic import BaseModel, Field

from app.schemas.enums import (
    ApprovalState,
    EvidenceVerificationStatus,
    RequirementClassification,
    ScopeType,
)
from app.schemas.evidence import EvidenceRecord
from app.schemas.requirement import RequirementRecord


class RequirementValidationResult(BaseModel):
    """Outcome of validating a RequirementRecord against domain invariants."""

    requirement_id: str
    is_valid: bool
    requires_human_review: bool = False
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


def validate_requirement_record(
    requirement: RequirementRecord,
    evidence_by_id: Mapping[str, EvidenceRecord] | None = None,
) -> RequirementValidationResult:
    """Validate requirement classification, scope type, evidence support, and approval rules."""
    errors: list[str] = []
    warnings: list[str] = []
    requires_human_review = False

    if requirement.classification == RequirementClassification.MISSING:
        if requirement.evidence_ids:
            errors.append("Missing requirements must not reference fabricated evidence.")
        if requirement.approval_state == ApprovalState.APPROVED:
            errors.append("Missing requirements cannot be marked approved.")

    if (
        requirement.scope_type == ScopeType.DEVELOPER_PROPOSAL
        and requirement.approval_state == ApprovalState.APPROVED
    ):
        warnings.append(
            "Developer proposal is marked approved; verify explicit client approval exists."
        )
        requires_human_review = True

    if requirement.scope_type == ScopeType.EXPLICIT_EXCLUSION:
        warnings.append("Explicit exclusion must never be included in positive deliverables.")

    if requirement.has_conflict:
        warnings.append("Requirement has a flagged conflict requiring human review.")
        requires_human_review = True

    if (
        requirement.classification == RequirementClassification.CONFIRMED
        and requirement.scope_type == ScopeType.POSITIVE_REQUIREMENT
    ):
        if not requirement.evidence_ids:
            warnings.append("Confirmed requirement has no supporting evidence_ids.")
            requires_human_review = True
        elif evidence_by_id is not None:
            verified_count = sum(
                1
                for eid in requirement.evidence_ids
                if eid in evidence_by_id
                and evidence_by_id[eid].verification_status
                == EvidenceVerificationStatus.VERIFIED_EXACT_MATCH
            )
            if verified_count == 0:
                warnings.append(
                    "Confirmed requirement lacks verified evidence; flagged for human review."
                )
                requires_human_review = True

    return RequirementValidationResult(
        requirement_id=requirement.requirement_id,
        is_valid=len(errors) == 0,
        requires_human_review=requires_human_review,
        warnings=warnings,
        errors=errors,
    )
