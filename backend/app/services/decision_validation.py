"""Decision ownership and developer proposal validation utilities."""

from pydantic import BaseModel, Field

from app.schemas.decision import DecisionRecord, DeveloperProposal
from app.schemas.enums import ApprovalState, DecisionOwner, EvidenceOrigin


class DecisionValidationResult(BaseModel):
    """Outcome of validating a DecisionRecord or DeveloperProposal."""

    is_valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def validate_developer_proposal(
    proposal: DeveloperProposal,
    *,
    has_explicit_client_approval: bool = False,
) -> DecisionValidationResult:
    """Ensure developer proposals cannot become approved without client confirmation."""
    errors: list[str] = []
    if proposal.approval_state == ApprovalState.APPROVED and not has_explicit_client_approval:
        errors.append(
            "Developer recommendation cannot be marked approved without explicit client approval."
        )
    return DecisionValidationResult(is_valid=len(errors) == 0, errors=errors)


def validate_decision_record(
    decision: DecisionRecord,
    *,
    has_explicit_client_approval: bool = False,
) -> DecisionValidationResult:
    """Enforce decision ownership and approval separation invariants."""
    errors: list[str] = []
    warnings: list[str] = []

    if (
        decision.decision_owner == DecisionOwner.DECISION_DEFERRED
        and decision.approval_state == ApprovalState.APPROVED
    ):
        errors.append("Deferred decision cannot be marked approved.")

    if (
        decision.decision_owner == DecisionOwner.DEVELOPER_PROPOSES
        and decision.approval_state == ApprovalState.APPROVED
        and not has_explicit_client_approval
    ):
        errors.append(
            "Developer-proposed decision cannot be approved without explicit client confirmation."
        )

    if (
        decision.origin_of_decision in {EvidenceOrigin.AI_PROPOSED, EvidenceOrigin.AI_INFERRED}
        and decision.approval_state == ApprovalState.APPROVED
        and not has_explicit_client_approval
    ):
        errors.append("AI-proposed decision cannot be treated as client-approved.")

    if decision.decision_owner == DecisionOwner.UNASSIGNED:
        warnings.append("Decision owner is unassigned and requires clarification.")

    return DecisionValidationResult(
        is_valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
    )
