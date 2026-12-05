"""RequirementRecord schema separating classification, scope, and approval."""

from pydantic import BaseModel, Field

from app.schemas.enums import (
    ApprovalState,
    DecisionOwner,
    PriorityLevel,
    RequirementClassification,
    ReviewStatus,
    ScopeType,
)


class RequirementRecord(BaseModel):
    """Structured requirement with explicit classification, scope, and review state.

    Classification (confirmed/unclear/missing) is independent of approval_state
    and review_status: a confirmed requirement is not automatically approved.
    """

    requirement_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    category: str = Field(..., min_length=1)
    classification: RequirementClassification
    scope_type: ScopeType = Field(default=ScopeType.POSITIVE_REQUIREMENT)
    decision_owner: DecisionOwner = Field(default=DecisionOwner.UNASSIGNED)
    approval_state: ApprovalState = Field(default=ApprovalState.AWAITING_APPROVAL)
    review_status: ReviewStatus = Field(default=ReviewStatus.PENDING_REVIEW)
    priority: PriorityLevel = Field(default=PriorityLevel.IMPORTANT)
    evidence_ids: list[str] = Field(default_factory=list)
    reason: str = Field(default="")
    has_conflict: bool = Field(default=False)
    conflict_note: str | None = Field(default=None)
