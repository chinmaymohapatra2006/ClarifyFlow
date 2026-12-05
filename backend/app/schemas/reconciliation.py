"""Reconciliation, Answer Interpretation, and Working Draft Requirement Pydantic schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.providers.base import AIProviderKind
from app.schemas.enums import (
    ApprovalState,
    ClientConfirmationState,
    DecisionOwner,
    RequirementClassification,
    ReviewStatus,
    ScopeType,
)

AnswerCompleteness = Literal[
    "complete",
    "partial",
    "ambiguous",
    "conflicting",
    "deferred",
    "unrelated",
]

ProposalChangeType = Literal[
    "clarify_requirement",
    "update_description",
    "resolve_missing_decision",
    "narrow_ambiguity",
    "propose_scope_exclusion",
    "propose_scope_addition",
    "scope_revision",
    "preserve_deferred",
]

ProposalReviewAction = Literal["accept_for_draft", "reject", "defer_review"]

ProposalReviewState = Literal[
    "pending_review",
    "accepted_for_draft",
    "rejected",
    "deferred_review",
]


class InterpretedFact(BaseModel):
    """Structured fact extracted from a clarification response."""

    field: str = Field(..., min_length=1, max_length=80)
    value: str = Field(..., min_length=1, max_length=400)
    confidence_note: str = Field(default="Extracted from recorded response; unapproved draft.")


class CrossQuestionMatch(BaseModel):
    """Indicates part of a multi-topic answer also addresses another open question."""

    target_question_id: str = Field(..., min_length=1)
    related_requirement_ids: list[str] = Field(default_factory=list)
    summary: str = Field(..., min_length=1, max_length=400)
    completeness: AnswerCompleteness


class DetectedAnswerConflict(BaseModel):
    """Contradiction between a recorded clarification answer and existing source info."""

    related_requirement_id: str = Field(..., min_length=1)
    existing_statement: str = Field(..., min_length=1, max_length=500)
    response_statement: str = Field(..., min_length=1, max_length=500)
    conflict_description: str = Field(..., min_length=1, max_length=600)
    requires_human_review: bool = True


# ---- Strict Gemini & Groq compatible LLM schemas (NO Field defaults!) ----


class LLMInterpretedFact(BaseModel):
    """Strict structured LLM output for a single extracted response fact."""

    model_config = ConfigDict(extra="forbid")

    field: str = Field(..., min_length=1, max_length=80)
    value: str = Field(..., min_length=1, max_length=400)


class LLMCrossQuestionMatch(BaseModel):
    """Strict structured LLM output mapping part of a response to another open question."""

    model_config = ConfigDict(extra="forbid")

    target_question_id: str = Field(..., min_length=1)
    summary: str = Field(..., min_length=1, max_length=400)
    completeness: AnswerCompleteness


class LLMReconcileProposalItem(BaseModel):
    """Strict structured LLM output proposing one draft requirement update."""

    model_config = ConfigDict(extra="forbid")

    target_question_id: str = Field(..., min_length=1)
    related_requirement_ids: list[str] = Field(..., min_length=1)
    related_issue_ids: list[str]
    change_type: ProposalChangeType
    proposed_value: str = Field(..., min_length=1, max_length=600)
    reason: str = Field(..., min_length=1, max_length=600)


class LLMReconciliationResponse(BaseModel):
    """Top-level structured LLM output for Engine 3 answer reconciliation."""

    model_config = ConfigDict(extra="forbid")

    completeness: AnswerCompleteness
    addresses_question: bool
    interpreted_facts: list[LLMInterpretedFact]
    remaining_uncertainties: list[str]
    detected_conflicts: list[str]
    follow_up_questions: list[str]
    cross_question_matches: list[LLMCrossQuestionMatch]
    proposed_changes: list[LLMReconcileProposalItem]
    suggested_decision_owner: DecisionOwner
    warnings: list[str]


# ---- Authoritative Server Reconciliation Contracts ----


class ResponseInterpretation(BaseModel):
    """Validated interpretation of recorded answer(s) without altering approved scope."""

    interpretation_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    question_id: str = Field(..., min_length=1)
    response_id: str = Field(..., min_length=1)
    response_ids: list[str] = Field(..., min_length=1)
    analysis_run_id: str = Field(..., min_length=1)
    completeness: AnswerCompleteness
    addresses_question: bool
    interpreted_facts: list[InterpretedFact] = Field(default_factory=list)
    remaining_uncertainties: list[str] = Field(default_factory=list)
    detected_conflicts: list[DetectedAnswerConflict] = Field(default_factory=list)
    cross_question_matches: list[CrossQuestionMatch] = Field(default_factory=list)
    follow_up_questions: list[str] = Field(default_factory=list)
    decision_ownership_effect: DecisionOwner = Field(default=DecisionOwner.UNASSIGNED)
    requires_human_review: bool = True
    source_fingerprint: str = Field(..., min_length=1)
    created_at: datetime


class ReconciliationProposal(BaseModel):
    """Reviewable proposed update to working-draft requirements from a response."""

    proposal_id: str = Field(..., min_length=1)
    reconciliation_run_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    response_id: str = Field(..., min_length=1)
    question_id: str = Field(..., min_length=1)
    related_requirement_ids: list[str] = Field(..., min_length=1)
    related_issue_ids: list[str] = Field(default_factory=list)
    change_type: ProposalChangeType
    current_value: str = Field(..., min_length=1)
    proposed_value: str = Field(..., min_length=1)
    reason: str = Field(..., min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)
    source_fingerprint: str = Field(..., min_length=1)
    requirement_revision: int = Field(default=1, ge=1)
    revision: int = Field(default=1, ge=1)
    is_stale: bool = False
    review_status: ProposalReviewState = "pending_review"
    reviewed_by: str | None = None
    review_note: str | None = None
    reviewed_at: datetime | None = None
    applied_to_draft: bool = False
    applied_at: datetime | None = None
    approval_state: ApprovalState = Field(default=ApprovalState.NOT_APPROVED)
    client_confirmation: ClientConfirmationState = Field(
        default=ClientConfirmationState.UNVERIFIED
    )
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def forbid_auto_client_approval(self) -> ReconciliationProposal:
        """Draft reconciliation proposals can never directly mark scope client-approved."""
        if self.approval_state == ApprovalState.APPROVED:
            raise ValueError(
                "Reconciliation proposals cannot grant client approval ('approved')."
            )
        if self.client_confirmation == ClientConfirmationState.CLIENT_APPROVED:
            raise ValueError(
                "Reconciliation proposals cannot claim 'client_approved' confirmation."
            )
        return self


class WorkingDraftRequirement(BaseModel):
    """Working-draft requirement state separate from original sources and client approval."""

    requirement_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    original_description: str = Field(..., min_length=1)
    draft_description: str = Field(..., min_length=1)
    classification: RequirementClassification
    scope_type: ScopeType = Field(default=ScopeType.POSITIVE_REQUIREMENT)
    decision_owner: DecisionOwner = Field(default=DecisionOwner.UNASSIGNED)
    approval_state: ApprovalState = Field(default=ApprovalState.NOT_APPROVED)
    review_status: ReviewStatus = Field(default=ReviewStatus.PENDING_REVIEW)
    revision: int = Field(default=1, ge=1)
    evidence_ids: list[str] = Field(default_factory=list)
    applied_proposal_ids: list[str] = Field(default_factory=list)
    updated_at: datetime

    @model_validator(mode="after")
    def enforce_draft_approval_invariant(self) -> WorkingDraftRequirement:
        if self.approval_state == ApprovalState.APPROVED:
            raise ValueError(
                "Working draft updates cannot auto-approve requirements."
            )
        return self


class DraftRequirementRevision(BaseModel):
    """Lightweight audit record of one reviewed draft change application."""

    revision_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    requirement_id: str = Field(..., min_length=1)
    proposal_id: str = Field(..., min_length=1)
    response_id: str = Field(..., min_length=1)
    revision: int = Field(..., ge=1)
    previous_description: str = Field(..., min_length=1)
    updated_description: str = Field(..., min_length=1)
    previous_classification: RequirementClassification
    updated_classification: RequirementClassification
    previous_scope_type: ScopeType
    updated_scope_type: ScopeType
    approval_state: ApprovalState = Field(default=ApprovalState.NOT_APPROVED)
    applied_by: str = Field(..., min_length=1)
    applied_at: datetime


class ReconciliationRunResult(BaseModel):
    """Validated result returned by Engine 3 answer interpretation and reconciliation."""

    reconciliation_run_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    question_id: str = Field(..., min_length=1)
    response_ids: list[str] = Field(..., min_length=1)
    clarification_run_id: str = Field(..., min_length=1)
    analysis_run_id: str = Field(..., min_length=1)
    source_fingerprint: str = Field(..., min_length=1)
    is_stale: bool = False
    reused_in_flight: bool = False
    provider: AIProviderKind
    model: str
    prompt_version: str
    fallback_used: bool = False
    retry_count: int = Field(default=0, ge=0)
    interpretation: ResponseInterpretation
    proposals: list[ReconciliationProposal] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    rejected_proposals: list[str] = Field(default_factory=list)
    storage_mode: Literal["memory", "supabase"] = "memory"
    storage_notice: str = Field(
        default=(
            "Temporary session storage: reconciliation history is not persisted across "
            "backend restarts."
        )
    )
    created_at: datetime


class ReconcileQuestionRequest(BaseModel):
    """Optional configuration for triggering answer reconciliation on one question."""

    model_config = ConfigDict(extra="forbid")

    response_id: str | None = Field(default=None)
    force_reconcile: bool = Field(default=False)


class ProposalReviewRequest(BaseModel):
    """Authorized human review decision on one reconciliation proposal."""

    model_config = ConfigDict(extra="forbid")

    action: ProposalReviewAction
    expected_revision: int = Field(..., ge=1)
    review_note: str | None = Field(default=None, max_length=500)


class ReconciliationProposalsListResponse(BaseModel):
    """Project-wide view of reconciliation proposals, draft requirements, and revisions."""

    project_id: str = Field(..., min_length=1)
    is_stale: bool = False
    source_fingerprint: str
    proposals: list[ReconciliationProposal] = Field(default_factory=list)
    working_draft_requirements: list[WorkingDraftRequirement] = Field(default_factory=list)
    revision_history: list[DraftRequirementRevision] = Field(default_factory=list)
    interpretations: list[ResponseInterpretation] = Field(default_factory=list)
    storage_mode: Literal["memory", "supabase"] = "memory"
    storage_notice: str


class ProposalReviewResult(BaseModel):
    """Result returned after reviewing or applying a draft reconciliation proposal."""

    proposal: ReconciliationProposal
    updated_requirement: WorkingDraftRequirement | None = None
    revision_entry: DraftRequirementRevision | None = None
    message: str
