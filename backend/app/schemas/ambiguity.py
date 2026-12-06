"""Engine 2 (Ambiguity Detection) structured AI, API, and Engine 3 handoff schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.providers.base import AIProviderKind
from app.schemas.enums import (
    ApprovalState,
    ClientConfirmationState,
    DecisionOwner,
    EvidenceOrigin,
    PriorityLevel,
    RequirementClassification,
    ReviewStatus,
    ScopeType,
)
from app.schemas.extraction import (
    ExtractionCategory,
    ExtractionEvidenceItem,
    StatedActor,
)

ConflictType = Literal[
    "numeric",
    "inclusion_exclusion",
    "timeline",
    "responsibility",
    "platform",
    "technical_constraint",
    "scope_revision",
    "semantic",
]

ConflictStatus = Literal["definite_contradiction", "potential_contradiction"]

MissingIssueType = Literal[
    "scope_decision",
    "implementation_choice",
    "client_responsibility",
    "technical_constraint",
    "timeline_clarification",
    "acceptance_criteria",
    "optional_preference",
]

ClarificationApproach = Literal[
    "client_must_choose",
    "developer_recommendation_possible",
    "defer_until_confirmed",
    "confirm_exclusion_or_revision",
]


class LLMAssessmentItem(BaseModel):
    """Strict structured LLM output classifying one extracted requirement candidate."""

    model_config = ConfigDict(extra="forbid")

    requirement_id: str = Field(..., min_length=1)
    classification: Literal["confirmed", "unclear"]
    reason: str = Field(..., min_length=1, max_length=600)
    ambiguity_notes: list[str]
    is_vague_language: bool
    vague_terms: list[str]
    needs_follow_up_details: bool


class LLMMissingDecisionItem(BaseModel):
    """Strict structured LLM output suggesting a relevant missing clarification decision."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=200)
    reason: str = Field(..., min_length=1, max_length=600)
    category_topic: str = Field(..., min_length=1, max_length=120)
    related_requirement_ids: list[str] = Field(..., min_length=1)
    priority: PriorityLevel
    suggested_decision_owner: DecisionOwner
    developer_can_recommend: bool


class LLMConflictItem(BaseModel):
    """Strict structured LLM output describing a potential contradiction across statements."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=200)
    conflict_type: ConflictType
    description: str = Field(..., min_length=1, max_length=600)
    related_requirement_ids: list[str] = Field(..., min_length=2)
    priority: PriorityLevel
    is_possible_revision: bool


class LLMAmbiguityAnalysisResponse(BaseModel):
    """Top-level structured JSON response expected from Engine 2 LLM calls."""

    model_config = ConfigDict(extra="forbid")

    assessments: list[LLMAssessmentItem]
    missing_decisions: list[LLMMissingDecisionItem]
    conflicts: list[LLMConflictItem]
    warnings: list[str]


class RequirementAssessment(BaseModel):
    """Server-validated classification of one Engine 1 extracted candidate."""

    requirement_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    extraction_category: ExtractionCategory
    scope_type: ScopeType
    stated_actor: StatedActor
    classification: RequirementClassification
    reason: str = Field(..., min_length=1)
    ambiguity_notes: list[str] = Field(default_factory=list)
    vague_terms: list[str] = Field(default_factory=list)
    priority: PriorityLevel = Field(default=PriorityLevel.IMPORTANT)
    priority_reason: str = Field(default="Prioritized based on scope and dependency impact.")
    review_required: bool = True
    review_status: ReviewStatus = Field(default=ReviewStatus.PENDING_REVIEW)
    approval_state: ApprovalState = Field(default=ApprovalState.NOT_APPROVED)
    decision_owner: DecisionOwner = Field(default=DecisionOwner.UNASSIGNED)
    is_tentative: bool = False
    is_explicit_exclusion: bool = False
    has_conflict: bool = False
    related_conflict_ids: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    evidence: list[ExtractionEvidenceItem] = Field(default_factory=list)
    has_valid_evidence: bool = True
    requires_human_review: bool = True

    @model_validator(mode="after")
    def enforce_non_approval_and_classification(self) -> RequirementAssessment:
        """Engine 2 assessments only classify candidates and must never auto-approve."""
        if self.approval_state == ApprovalState.APPROVED:
            raise ValueError("Engine 2 cannot mark requirement assessments as approved.")
        if self.classification == RequirementClassification.MISSING:
            raise ValueError(
                "Extracted candidate assessments must be 'confirmed' or 'unclear', not 'missing'."
            )
        return self


class MissingDecisionIssue(BaseModel):
    """Analysis-discovered decision gap linked to established scope without fake quotes."""

    issue_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    reason: str = Field(..., min_length=1)
    classification: Literal["missing"] = "missing"
    missing_issue_type: MissingIssueType = Field(default="implementation_choice")
    category_topic: str = Field(..., min_length=1)
    checklist_source: str = Field(default="hybrid")
    related_requirement_ids: list[str] = Field(..., min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)
    priority: PriorityLevel = Field(default=PriorityLevel.IMPORTANT)
    priority_reason: str = Field(..., min_length=1)
    is_conditional: bool = False
    workflow_status: Literal["pending_clarification"] = "pending_clarification"
    review_status: ReviewStatus = Field(default=ReviewStatus.PENDING_REVIEW)
    approval_state: ApprovalState = Field(default=ApprovalState.NOT_APPROVED)
    suggested_decision_owner: DecisionOwner = Field(default=DecisionOwner.UNASSIGNED)
    developer_can_recommend: bool = False
    recommended_clarification_approach: ClarificationApproach = Field(
        default="client_must_choose"
    )

    @model_validator(mode="after")
    def enforce_no_fabricated_evidence(self) -> MissingDecisionIssue:
        """Missing decisions are gaps not yet stated by the client and have no source quotes."""
        if self.evidence_ids:
            raise ValueError("Missing decision issues must not fabricate source evidence_ids.")
        if self.approval_state == ApprovalState.APPROVED:
            raise ValueError("Missing decision issues cannot be approved by Engine 2.")
        return self


class ConflictIssue(BaseModel):
    """Contradiction detected across extracted statements, preserving both sides."""

    conflict_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    conflict_type: ConflictType
    conflict_status: ConflictStatus = Field(default="potential_contradiction")
    conflicting_dimension: str = Field(default="scope")
    description: str = Field(..., min_length=1)
    related_requirement_ids: list[str] = Field(..., min_length=2)
    source_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    statements: list[str] = Field(default_factory=list)
    priority: PriorityLevel = Field(default=PriorityLevel.BLOCKING)
    priority_reason: str = Field(..., min_length=1)
    is_possible_revision: bool = False
    requires_human_review: bool = True
    review_status: ReviewStatus = Field(default=ReviewStatus.PENDING_REVIEW)


class AmbiguityAnalysisSummary(BaseModel):
    """Structured counts across classification and unresolved issue sets."""

    total_requirements: int = Field(default=0, ge=0)
    confirmed_count: int = Field(default=0, ge=0)
    unclear_count: int = Field(default=0, ge=0)
    missing_count: int = Field(default=0, ge=0)
    conflict_count: int = Field(default=0, ge=0)
    blocking_count: int = Field(default=0, ge=0)
    important_count: int = Field(default=0, ge=0)
    preference_count: int = Field(default=0, ge=0)


class AmbiguityAnalysisResult(BaseModel):
    """Authoritative Engine 2 ambiguity, missing-info, and contradiction analysis payload."""

    analysis_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    project_category: str = Field(default="general")
    extraction_run_id: str = Field(..., min_length=1)
    analysis_status: Literal["completed", "completed_with_warnings", "stale"]
    source_fingerprint: str = Field(..., min_length=1)
    source_revisions: dict[str, int] = Field(default_factory=dict)
    is_stale: bool = False
    reused_in_flight: bool = False
    provider: AIProviderKind
    model: str
    prompt_version: str
    fallback_used: bool = False
    retry_count: int = Field(default=0, ge=0)
    assessments: list[RequirementAssessment] = Field(default_factory=list)
    missing_decisions: list[MissingDecisionIssue] = Field(default_factory=list)
    conflicts: list[ConflictIssue] = Field(default_factory=list)
    summary: AmbiguityAnalysisSummary
    warnings: list[str] = Field(default_factory=list)
    rejected_issues: list[str] = Field(default_factory=list)
    storage_notice: str = Field(
        default=(
            "Temporary session storage: Engine 2 analysis runs are not persisted across "
            "backend restarts yet."
        )
    )
    created_at: datetime


class Engine3UnresolvedIssue(BaseModel):
    """Clean unresolved issue item prepared strictly for Engine 3 question generation."""

    issue_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    analysis_run_id: str = Field(..., min_length=1)
    issue_category: Literal[
        "unclear_requirement",
        "missing_decision",
        "contradiction",
        "tentative_scope",
        "unverified_meeting_note",
    ]
    classification_context: RequirementClassification
    title: str = Field(..., min_length=1)
    explanation: str = Field(..., min_length=1)
    priority: PriorityLevel
    priority_reason: str = Field(..., min_length=1)
    related_requirement_ids: list[str] = Field(..., min_length=1)
    source_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    scope_type: ScopeType | None = None
    existing_decision_owner: DecisionOwner = Field(default=DecisionOwner.UNASSIGNED)
    recommended_clarification_approach: ClarificationApproach = Field(
        default="client_must_choose"
    )
    can_defer: bool = True
    can_exclude: bool = False
    review_status: ReviewStatus = Field(default=ReviewStatus.PENDING_REVIEW)
    approval_state: ApprovalState = Field(default=ApprovalState.NOT_APPROVED)

    @model_validator(mode="after")
    def enforce_handoff_invariants(self) -> Engine3UnresolvedIssue:
        if self.approval_state == ApprovalState.APPROVED:
            raise ValueError("Engine 2 -> Engine 3 handoff cannot mark unresolved items approved.")
        if self.issue_category == "missing_decision" and self.evidence_ids:
            raise ValueError("Missing decision handoff issues must not carry fabricated evidence.")
        return self


class Engine3HandoffPayload(BaseModel):
    """Structured Engine 2 -> Engine 3 contract decoupled from raw AI responses."""

    handoff_version: str = Field(default="engine3-handoff-v1")
    project_id: str = Field(..., min_length=1)
    project_category: str = Field(..., min_length=1)
    analysis_id: str = Field(..., min_length=1)
    extraction_run_id: str = Field(..., min_length=1)
    source_fingerprint: str = Field(..., min_length=1)
    source_revisions: dict[str, int] = Field(default_factory=dict)
    is_stale: bool = False
    unresolved_issues: list[Engine3UnresolvedIssue] = Field(default_factory=list)
    confirmed_context: list[RequirementAssessment] = Field(default_factory=list)


def build_engine3_handoff(analysis: AmbiguityAnalysisResult) -> Engine3HandoffPayload:
    """Convert a validated Engine 2 AmbiguityAnalysisResult into Engine 3's input contract."""
    unresolved: list[Engine3UnresolvedIssue] = []
    confirmed_context: list[RequirementAssessment] = []
    req_by_id = {a.requirement_id: a for a in analysis.assessments}

    # 1. Conflicts first (highest clarification priority)
    for conf in analysis.conflicts:
        unresolved.append(
            Engine3UnresolvedIssue(
                issue_id=conf.conflict_id,
                project_id=analysis.project_id,
                analysis_run_id=analysis.analysis_id,
                issue_category="contradiction",
                classification_context=RequirementClassification.UNCLEAR,
                title=conf.title,
                explanation=conf.description,
                priority=conf.priority,
                priority_reason=conf.priority_reason,
                related_requirement_ids=list(conf.related_requirement_ids),
                source_ids=list(conf.source_ids),
                evidence_ids=list(conf.evidence_ids),
                scope_type=None,
                existing_decision_owner=DecisionOwner.CLIENT_DECIDES,
                recommended_clarification_approach="confirm_exclusion_or_revision",
                can_defer=False,
                can_exclude=True,
                review_status=conf.review_status,
                approval_state=ApprovalState.NOT_APPROVED,
            )
        )

    # 2. Missing decisions
    for miss in analysis.missing_decisions:
        related_sources = list(
            dict.fromkeys(
                sid
                for rid in miss.related_requirement_ids
                if rid in req_by_id
                for sid in req_by_id[rid].source_ids
            )
        )
        unresolved.append(
            Engine3UnresolvedIssue(
                issue_id=miss.issue_id,
                project_id=analysis.project_id,
                analysis_run_id=analysis.analysis_id,
                issue_category="missing_decision",
                classification_context=RequirementClassification.MISSING,
                title=miss.title,
                explanation=miss.reason,
                priority=miss.priority,
                priority_reason=miss.priority_reason,
                related_requirement_ids=list(miss.related_requirement_ids),
                source_ids=related_sources,
                evidence_ids=[],
                scope_type=None,
                existing_decision_owner=miss.suggested_decision_owner,
                recommended_clarification_approach=miss.recommended_clarification_approach,
                can_defer=True,
                can_exclude=miss.is_conditional or miss.priority == PriorityLevel.PREFERENCE,
                review_status=miss.review_status,
                approval_state=ApprovalState.NOT_APPROVED,
            )
        )

    # 3. Unclear / tentative / meeting-note-verification assessments
    for assess in analysis.assessments:
        ev_ids = [ev.evidence.evidence_id for ev in assess.evidence]
        if assess.classification == RequirementClassification.UNCLEAR:
            is_tent = assess.is_tentative
            approach: ClarificationApproach = (
                "defer_until_confirmed" if is_tent else "client_must_choose"
            )
            unresolved.append(
                Engine3UnresolvedIssue(
                    issue_id=f"UNC-{assess.requirement_id}",
                    project_id=analysis.project_id,
                    analysis_run_id=analysis.analysis_id,
                    issue_category="tentative_scope" if is_tent else "unclear_requirement",
                    classification_context=RequirementClassification.UNCLEAR,
                    title=assess.title,
                    explanation=assess.reason,
                    priority=assess.priority,
                    priority_reason=assess.priority_reason,
                    related_requirement_ids=[assess.requirement_id],
                    source_ids=list(assess.source_ids),
                    evidence_ids=ev_ids,
                    scope_type=assess.scope_type,
                    existing_decision_owner=assess.decision_owner,
                    recommended_clarification_approach=approach,
                    can_defer=True,
                    can_exclude=is_tent,
                    review_status=assess.review_status,
                    approval_state=ApprovalState.NOT_APPROVED,
                )
            )
        else:
            confirmed_context.append(assess)
            is_meeting_only_unverified = (
                not assess.is_explicit_exclusion
                and not assess.is_tentative
                and bool(assess.evidence)
                and all(
                    ev.evidence_origin == EvidenceOrigin.FREELANCER_MEETING_NOTES
                    and ev.client_confirmation == ClientConfirmationState.UNVERIFIED
                    for ev in assess.evidence
                )
            )
            if is_meeting_only_unverified:
                unresolved.append(
                    Engine3UnresolvedIssue(
                        issue_id=f"MTG-{assess.requirement_id}",
                        project_id=analysis.project_id,
                        analysis_run_id=analysis.analysis_id,
                        issue_category="unverified_meeting_note",
                        classification_context=RequirementClassification.CONFIRMED,
                        title=assess.title,
                        explanation=(
                            "Recorded only in freelancer meeting/call notes; confirm directly "
                            "with client before treating as verified client scope."
                        ),
                        priority=assess.priority,
                        priority_reason=(
                            "Meeting-note-only items require direct client confirmation."
                        ),
                        related_requirement_ids=[assess.requirement_id],
                        source_ids=list(assess.source_ids),
                        evidence_ids=ev_ids,
                        scope_type=assess.scope_type,
                        existing_decision_owner=assess.decision_owner,
                        recommended_clarification_approach="client_must_choose",
                        can_defer=True,
                        can_exclude=True,
                        review_status=assess.review_status,
                        approval_state=ApprovalState.NOT_APPROVED,
                    )
                )

    return Engine3HandoffPayload(
        project_id=analysis.project_id,
        project_category=analysis.project_category,
        analysis_id=analysis.analysis_id,
        extraction_run_id=analysis.extraction_run_id,
        source_fingerprint=analysis.source_fingerprint,
        source_revisions=dict(analysis.source_revisions),
        is_stale=analysis.is_stale,
        unresolved_issues=unresolved,
        confirmed_context=confirmed_context,
    )
