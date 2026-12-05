"""Client response, developer proposal, and decision ownership schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.enums import (
    AnswerType,
    ApprovalState,
    ClientConfirmationState,
    DecisionOwner,
    EvidenceOrigin,
    ReviewStatus,
    SourceType,
)

DecisionStatus = Literal[
    "unresolved",
    "awaiting_client_input",
    "awaiting_proposal",
    "awaiting_approval",
    "deferred",
    "exclusion_proposed",
]


class ClarificationResponse(BaseModel):
    """Client or freelancer-recorded answer to a ClarificationQuestion.

    A response records new input without silently overwriting prior evidence
    and never grants implicit client approval.
    """

    response_id: str = Field(..., min_length=1)
    question_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    related_requirement_id: str = Field(..., min_length=1)
    answer_type: AnswerType
    decision_option: AnswerType | None = Field(default=None)
    decision_owner: DecisionOwner = Field(default=DecisionOwner.UNASSIGNED)
    response_text: str | None = Field(default=None)
    explanatory_note: str | None = Field(default=None)
    proposal_text: str | None = Field(default=None)
    selected_option: str | None = Field(default=None)
    responded_by: str = Field(..., min_length=1)
    response_source_type: SourceType = Field(default=SourceType.WRITTEN_MESSAGE)
    provided_by_client_directly: bool = Field(default=False)
    client_confirmation: ClientConfirmationState = Field(
        default=ClientConfirmationState.UNVERIFIED
    )
    approval_state: ApprovalState = Field(default=ApprovalState.NOT_APPROVED)
    responded_at: datetime
    creates_conflict: bool = Field(default=False)
    conflict_summary: str | None = Field(default=None)

    @model_validator(mode="after")
    def enforce_response_provenance_invariants(self) -> ClarificationResponse:
        """Prevent freelancer-entered answers from claiming verified client approval."""
        if self.approval_state == ApprovalState.APPROVED:
            raise ValueError(
                "Clarification response capture cannot mark a requirement approved."
            )
        if (
            not self.provided_by_client_directly
            and self.client_confirmation == ClientConfirmationState.CLIENT_APPROVED
        ):
            raise ValueError(
                "Freelancer-entered notes cannot claim 'client_approved' confirmation."
            )
        return self


class DeveloperProposal(BaseModel):
    """Technical or product recommendation awaiting explicit client approval."""

    proposal_id: str = Field(..., min_length=1)
    requirement_id: str = Field(..., min_length=1)
    proposed_solution: str = Field(..., min_length=1)
    rationale: str = Field(default="")
    proposed_by: str = Field(..., min_length=1)
    approval_state: ApprovalState = Field(default=ApprovalState.AWAITING_APPROVAL)


class DecisionRecord(BaseModel):
    """Tracks decision ownership and approval without conflating proposals with approval."""

    decision_id: str = Field(..., min_length=1)
    project_id: str | None = Field(default=None)
    related_question_id: str | None = Field(default=None)
    requirement_id: str = Field(..., min_length=1)
    decision_owner: DecisionOwner
    decision_status: DecisionStatus = Field(default="unresolved")
    selected_option: AnswerType | None = Field(default=None)
    proposed_solution: str | None = Field(default=None)
    recorded_response: str | None = Field(default=None)
    recorded_by: str | None = Field(default=None)
    response_source_type: SourceType | None = Field(default=None)
    client_confirmation: ClientConfirmationState = Field(
        default=ClientConfirmationState.UNVERIFIED
    )
    approval_state: ApprovalState = Field(default=ApprovalState.AWAITING_APPROVAL)
    origin_of_decision: EvidenceOrigin = Field(default=EvidenceOrigin.AI_PROPOSED)
    review_status: ReviewStatus = Field(default=ReviewStatus.PENDING_REVIEW)
    created_at: datetime | None = Field(default=None)
    updated_at: datetime | None = Field(default=None)

    @model_validator(mode="after")
    def enforce_deferred_decision_invariant(self) -> DecisionRecord:
        """Enforce deferred, proposal, and unverified-exclusion approval guards."""
        if (
            self.decision_owner == DecisionOwner.DECISION_DEFERRED
            and self.approval_state == ApprovalState.APPROVED
        ):
            raise ValueError(
                "A deferred decision ('decision_deferred') cannot have approval_state 'approved'."
            )
        if (
            self.related_question_id is not None
            and self.decision_owner == DecisionOwner.DEVELOPER_PROPOSES
            and self.client_confirmation != ClientConfirmationState.CLIENT_APPROVED
            and self.approval_state == ApprovalState.APPROVED
        ):
            raise ValueError(
                "Developer recommendations cannot be marked approved without client confirmation."
            )
        if (
            self.related_question_id is not None
            and self.selected_option == AnswerType.NOT_REQUIRED
            and self.client_confirmation != ClientConfirmationState.CLIENT_APPROVED
            and self.approval_state == ApprovalState.APPROVED
        ):
            raise ValueError(
                "Unverified 'not_required' choices cannot mark scope exclusions approved."
            )
        return self
