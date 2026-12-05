"""ClarificationQuestion and Engine 3 schemas for unresolved requirements and decisions."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.providers.base import AIProviderKind
from app.schemas.decision import ClarificationResponse, DecisionRecord
from app.schemas.enums import (
    AnswerType,
    ApprovalState,
    ClientConfirmationState,
    DecisionOwner,
    PriorityLevel,
    QuestionStatus,
    QuestionType,
    ReviewStatus,
    SourceType,
)

QuestionGroup = Literal[
    "project_scope",
    "design_preferences",
    "technical_decisions",
    "content_and_responsibilities",
    "timeline",
    "integrations",
    "conflicting_requirements",
    "other",
]

DecisionDispositionOption = Literal[
    "client_specifies",
    "developer_proposes",
    "decide_later",
    "not_required",
]


class ClarificationQuestion(BaseModel):
    """Prioritized, client-friendly question linked to real unresolved issues."""

    question_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    analysis_run_id: str = Field(default="amb_none")
    related_requirement_id: str = Field(..., min_length=1)
    related_requirement_ids: list[str] = Field(default_factory=list)
    related_issue_ids: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    question_text: str = Field(..., min_length=1)
    original_question_text: str | None = Field(default=None)
    reason: str = Field(default="")
    priority: PriorityLevel = Field(default=PriorityLevel.IMPORTANT)
    priority_reason: str = Field(default="")
    question_type: QuestionType = Field(default=QuestionType.AMBIGUITY_RESOLUTION)
    question_group: QuestionGroup = Field(default="other")
    answer_type: AnswerType = Field(default=AnswerType.FREE_TEXT)
    decision_ownership_options: list[str] = Field(default_factory=list)
    status: QuestionStatus = Field(default=QuestionStatus.PENDING)
    review_status: ReviewStatus = Field(default=ReviewStatus.PENDING_REVIEW)
    ready_to_share: bool = Field(default=False)
    selected_decision_option: AnswerType | None = Field(default=None)
    decision_owner: DecisionOwner = Field(default=DecisionOwner.UNASSIGNED)
    developer_can_recommend: bool = Field(default=False)
    proposal_text: str | None = Field(default=None)
    approval_state: ApprovalState = Field(default=ApprovalState.NOT_APPROVED)
    client_confirmation: ClientConfirmationState = Field(
        default=ClientConfirmationState.UNVERIFIED
    )
    latest_response_summary: str | None = Field(default=None)
    response_count: int = Field(default=0, ge=0)
    answer_completeness: (
        Literal["complete", "partial", "ambiguous", "conflicting", "deferred", "unrelated"] | None
    ) = Field(default=None)
    follow_up_suggestions: list[str] = Field(default_factory=list)
    linked_reconciliation_id: str | None = Field(default=None)
    created_at: datetime | None = Field(default=None)
    updated_at: datetime | None = Field(default=None)

    @model_validator(mode="after")
    def enforce_question_invariants(self) -> ClarificationQuestion:
        """Preserve linked requirement lists and block AI auto-approval."""
        if not self.related_requirement_ids and self.related_requirement_id:
            self.related_requirement_ids = [self.related_requirement_id]
        if self.original_question_text is None:
            self.original_question_text = self.question_text
        if self.approval_state == ApprovalState.APPROVED:
            raise ValueError(
                "ClarificationQuestion cannot be marked approved during Engine 3 workflow."
            )
        return self


class LLMClarificationQuestionItem(BaseModel):
    """Strict structured LLM output for a single proposed clarification question."""

    model_config = ConfigDict(extra="forbid")

    related_issue_ids: list[str] = Field(..., min_length=1)
    question_text: str = Field(..., min_length=5, max_length=500)
    reason: str = Field(..., min_length=3, max_length=500)
    question_type: QuestionType
    question_group: QuestionGroup
    priority: PriorityLevel
    developer_can_recommend: bool
    suggested_ownership_options: list[DecisionDispositionOption]


class LLMClarificationResponse(BaseModel):
    """Strict structured LLM output returned by Engine 3 AI prompt invocation."""

    model_config = ConfigDict(extra="forbid")

    questions: list[LLMClarificationQuestionItem]
    warnings: list[str]


class ClarificationRunResult(BaseModel):
    """Authoritative Engine 3 clarification run state for a project."""

    clarification_run_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    project_category: str = Field(default="general")
    analysis_run_id: str = Field(..., min_length=1)
    extraction_run_id: str = Field(..., min_length=1)
    generation_status: Literal["completed", "completed_with_warnings", "stale"]
    source_fingerprint: str = Field(..., min_length=1)
    source_revisions: dict[str, int] = Field(default_factory=dict)
    is_stale: bool = False
    reused_in_flight: bool = False
    provider: AIProviderKind
    model: str
    prompt_version: str
    fallback_used: bool = False
    retry_count: int = Field(default=0, ge=0)
    max_questions_limit: int = Field(default=10, ge=1, le=25)
    total_unresolved_issues: int = Field(default=0, ge=0)
    deferred_issue_ids: list[str] = Field(default_factory=list)
    remaining_unresolved_issue_ids: list[str] = Field(default_factory=list)
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    decisions: list[DecisionRecord] = Field(default_factory=list)
    responses: list[ClarificationResponse] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    rejected_questions: list[str] = Field(default_factory=list)
    storage_mode: Literal["memory", "supabase"] = "memory"
    storage_notice: str = Field(
        default=(
            "Temporary session storage: Engine 3 clarifications are not persisted across "
            "backend restarts."
        )
    )
    created_at: datetime
    updated_at: datetime


class ClarificationGenerateRequest(BaseModel):
    """Optional configuration when triggering Engine 3 question generation."""

    model_config = ConfigDict(extra="forbid")

    max_questions: int = Field(default=10, ge=1, le=25)
    force_regenerate: bool = Field(default=False)


class ClarificationQuestionUpdateRequest(BaseModel):
    """Permitted freelancer presentation/ownership updates (never permits approval)."""

    model_config = ConfigDict(extra="forbid")

    question_text: str | None = Field(default=None, min_length=5, max_length=500)
    ready_to_share: bool | None = Field(default=None)
    review_status: Literal["pending_review", "reviewed", "needs_correction"] | None = Field(
        default=None
    )
    status: Literal["pending", "deferred"] | None = Field(default=None)
    decision_option: DecisionDispositionOption | None = Field(default=None)
    proposal_text: str | None = Field(default=None, max_length=1000)


class ClarificationResponseCreateRequest(BaseModel):
    """Authenticated payload to record a clarification answer/disposition with provenance."""

    model_config = ConfigDict(extra="forbid")

    decision_option: DecisionDispositionOption | None = Field(default=None)
    response_text: str | None = Field(default=None, max_length=2000)
    explanatory_note: str | None = Field(default=None, max_length=1000)
    proposal_text: str | None = Field(default=None, max_length=1000)
    response_source_type: SourceType = Field(default=SourceType.WRITTEN_MESSAGE)
    provided_by_client_directly: bool = Field(default=False)


class ClarificationQuestionDetailResponse(BaseModel):
    """Single question inspection view with linked decision record and responses."""

    question: ClarificationQuestion
    decision: DecisionRecord | None = None
    responses: list[ClarificationResponse] = Field(default_factory=list)


class ClarificationResponseSubmitResult(BaseModel):
    """Response returned after saving a clarification answer or decision ownership update."""

    response: ClarificationResponse
    question: ClarificationQuestion
    decision: DecisionRecord
    message: str
