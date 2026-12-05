"""ProjectBrief and Engine 4 brief generation/editing schemas."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.providers.base import AIProviderKind
from app.schemas.clarification import ClarificationQuestion
from app.schemas.decision import DecisionRecord
from app.schemas.enums import (
    ApprovalState,
    ClientConfirmationState,
    DecisionOwner,
    EvidenceOrigin,
    EvidenceVerificationStatus,
    PriorityLevel,
    RequirementClassification,
    ReviewStatus,
    ScopeType,
    SourceType,
)
from app.schemas.requirement import RequirementRecord

BriefDraftStatus = Literal["draft_pending_review", "reviewed", "stale"]
QualitySeverity = Literal["blocking", "warning", "informational"]


class DeliverableItem(BaseModel):
    """A deliverable entry with explicit approval, evidence, and verification metadata."""

    requirement_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    description: str = Field(default="")
    provenance_note: str = Field(default="")
    requires_client_verification: bool = Field(default=False)
    evidence_ids: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    approval_state: ApprovalState = Field(default=ApprovalState.NOT_APPROVED)
    review_status: ReviewStatus = Field(default=ReviewStatus.PENDING_REVIEW)
    client_confirmation: ClientConfirmationState = Field(
        default=ClientConfirmationState.UNVERIFIED
    )
    requirement_revision: int = Field(default=1, ge=1)
    eligibility_reason: str = Field(default="")


class BriefScopeItem(BaseModel):
    """Normalized scope statement inside functional, non-functional, or pending sections."""

    requirement_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    category: str = Field(default="functional")
    classification: RequirementClassification
    scope_type: ScopeType
    approval_state: ApprovalState = Field(default=ApprovalState.NOT_APPROVED)
    review_status: ReviewStatus = Field(default=ReviewStatus.PENDING_REVIEW)
    client_confirmation: ClientConfirmationState = Field(
        default=ClientConfirmationState.UNVERIFIED
    )
    decision_owner: DecisionOwner = Field(default=DecisionOwner.UNASSIGNED)
    priority: PriorityLevel = Field(default=PriorityLevel.IMPORTANT)
    evidence_ids: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    response_ids: list[str] = Field(default_factory=list)
    revision: int = Field(default=1, ge=1)
    provenance_note: str = Field(default="")
    has_conflict: bool = Field(default=False)
    requires_human_review: bool = Field(default=True)


class BriefExclusionItem(BaseModel):
    """Explicitly excluded functionality that must never enter positive deliverables."""

    requirement_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    provenance_note: str = Field(default="")
    has_conflict: bool = Field(default=False)


class BriefTentativeItem(BaseModel):
    """Tentative or optional future-scope idea retained outside committed scope."""

    requirement_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    decision_status: str = Field(default="tentative_not_approved")
    provenance_note: str = Field(default="")


class BriefResponsibilityItem(BaseModel):
    """Separated obligation clearly indicating client, developer, or unassigned owner."""

    item_id: str = Field(..., min_length=1)
    owner: Literal["client", "developer", "unassigned"]
    statement: str = Field(..., min_length=1)
    related_requirement_id: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    provenance_note: str = Field(default="")
    requires_confirmation: bool = Field(default=True)


class BriefPendingDecisionItem(BaseModel):
    """Open decision item shown clearly in Pending Decisions until confirmed."""

    issue_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    reason: str = Field(..., min_length=1)
    priority: PriorityLevel = Field(default=PriorityLevel.IMPORTANT)
    decision_status: str = Field(default="To be confirmed")
    decision_owner: DecisionOwner = Field(default=DecisionOwner.UNASSIGNED)
    related_requirement_ids: list[str] = Field(default_factory=list)
    related_question_id: str | None = None
    question_text: str | None = None
    proposed_solution: str | None = None
    approval_state: ApprovalState = Field(default=ApprovalState.NOT_APPROVED)


class BriefConflictItem(BaseModel):
    """Unresolved contradiction preserved rather than auto-resolved."""

    conflict_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    conflict_type: str = Field(default="semantic")
    description: str = Field(..., min_length=1)
    statements: list[str] = Field(default_factory=list)
    related_requirement_ids: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    priority: PriorityLevel = Field(default=PriorityLevel.BLOCKING)
    review_status: ReviewStatus = Field(default=ReviewStatus.PENDING_REVIEW)


class BriefAssumptionProposalItem(BaseModel):
    """Developer proposal or unapproved assumption isolated from confirmed client commitments."""

    proposal_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    proposed_value: str = Field(..., min_length=1)
    reason: str = Field(default="")
    related_requirement_ids: list[str] = Field(default_factory=list)
    question_id: str | None = None
    decision_owner: DecisionOwner = Field(default=DecisionOwner.DEVELOPER_PROPOSES)
    review_status: str = Field(default="pending_review")
    approval_state: ApprovalState = Field(default=ApprovalState.NOT_APPROVED)
    proposed_by: str = Field(default="developer")


class BriefConstraintItem(BaseModel):
    """Supported technical, budget, platform, or timeline constraint without invented numbers."""

    constraint_id: str = Field(..., min_length=1)
    constraint_type: Literal["technical", "budget", "timeline", "non_functional", "platform"]
    statement: str = Field(..., min_length=1)
    related_requirement_id: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    is_approximate: bool = Field(default=False)
    requires_confirmation: bool = Field(default=True)


class BriefEvidenceLink(BaseModel):
    """Traceability record mapping brief evidence IDs back to verified source excerpts."""

    evidence_id: str = Field(..., min_length=1)
    source_id: str = Field(..., min_length=1)
    source_title: str = Field(default="")
    source_type: SourceType = Field(default=SourceType.WRITTEN_MESSAGE)
    evidence_origin: EvidenceOrigin = Field(default=EvidenceOrigin.CLIENT_DIRECT)
    client_confirmation: ClientConfirmationState = Field(
        default=ClientConfirmationState.UNVERIFIED
    )
    requirement_id: str = Field(..., min_length=1)
    quoted_text: str = Field(default="")
    verification_status: EvidenceVerificationStatus = Field(
        default=EvidenceVerificationStatus.UNVERIFIED
    )


class BriefSectionBlock(BaseModel):
    """Template-driven section descriptor preserving category emphasis without inventing data."""

    section_key: str = Field(..., min_length=1)
    section_number: int = Field(..., ge=1)
    title: str = Field(..., min_length=1)
    summary_note: str = Field(default="")
    section_kind: Literal["narrative", "structured"] = Field(default="structured")
    editable: bool = Field(default=False)
    visible: bool = Field(default=True)


class BriefRevisionSummary(BaseModel):
    """Lightweight version/revision trail preserving prior narrative when edits or regen run."""

    version: int = Field(..., ge=1)
    revision: int = Field(..., ge=1)
    event_type: Literal["generated", "edited", "regenerated", "marked_stale"]
    overview_snapshot: str = Field(default="")
    edited_by: str = Field(default="system")
    note: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class BriefQualityIssue(BaseModel):
    """Diagnosed integrity, completeness, or presentation finding without hiding valid drafts."""

    code: str = Field(..., min_length=1)
    severity: QualitySeverity
    message: str = Field(..., min_length=1)
    section_key: str | None = None
    related_record_ids: list[str] = Field(default_factory=list)
    action_target: (
        Literal["clarifications", "sources", "deliverables", "regenerate", "editor"] | None
    ) = None
    action_label: str | None = None
    related_question_id: str | None = None


class BriefQualitySummary(BaseModel):
    """Real computed counts across supported scope, open decisions, and validation issues."""

    supported_requirements_count: int = Field(default=0, ge=0)
    approved_deliverables_count: int = Field(default=0, ge=0)
    preliminary_deliverables_count: int = Field(default=0, ge=0)
    pending_decisions_count: int = Field(default=0, ge=0)
    conflicts_count: int = Field(default=0, ge=0)
    exclusions_count: int = Field(default=0, ge=0)
    blocking_count: int = Field(default=0, ge=0)
    warning_count: int = Field(default=0, ge=0)
    info_count: int = Field(default=0, ge=0)


class BriefQualityReport(BaseModel):
    """Server-computed quality audit keeping draft validity distinct from client approval."""

    brief_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    version: int = Field(default=1, ge=1)
    revision: int = Field(default=1, ge=1)
    is_structurally_valid: bool = True
    is_stale: bool = False
    approval_state: ApprovalState = Field(default=ApprovalState.NOT_APPROVED)
    review_status: ReviewStatus = Field(default=ReviewStatus.PENDING_REVIEW)
    summary: BriefQualitySummary = Field(default_factory=BriefQualitySummary)
    issues: list[BriefQualityIssue] = Field(default_factory=list)
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class BriefTraceabilityEntry(BaseModel):
    """Traceability record linking one brief claim back to requirements, evidence, and sources."""

    statement_id: str = Field(..., min_length=1)
    section_key: str = Field(..., min_length=1)
    statement_summary: str = Field(..., min_length=1)
    requirement_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    source_revisions: dict[str, int] = Field(default_factory=dict)
    evidence_verification_status: EvidenceVerificationStatus = Field(
        default=EvidenceVerificationStatus.UNVERIFIED
    )
    client_confirmation: ClientConfirmationState = Field(
        default=ClientConfirmationState.UNVERIFIED
    )
    approval_state: ApprovalState = Field(default=ApprovalState.NOT_APPROVED)
    is_stale: bool = False
    warnings: list[str] = Field(default_factory=list)


class BriefTraceabilityReport(BaseModel):
    """Complete statement-level provenance map for a ProjectBrief version."""

    brief_id: str = Field(..., min_length=1)
    version: int = Field(default=1, ge=1)
    total_claims: int = Field(default=0, ge=0)
    supported_claims: int = Field(default=0, ge=0)
    pending_review_claims: int = Field(default=0, ge=0)
    stale_claims: int = Field(default=0, ge=0)
    entries: list[BriefTraceabilityEntry] = Field(default_factory=list)


class BriefDocumentItem(BaseModel):
    """Format-independent structured item within an export-ready document block."""

    title: str = Field(..., min_length=1)
    body: str = Field(default="")
    status_label: str = Field(default="")
    owner_label: str = Field(default="")
    priority: str | None = None
    evidence_count: int = Field(default=0, ge=0)
    source_titles: list[str] = Field(default_factory=list)


class BriefDocumentBlock(BaseModel):
    """Format-independent paragraph or structured list block for multi-target renderers."""

    block_id: str = Field(..., min_length=1)
    block_type: Literal[
        "paragraph",
        "bullet_list",
        "deliverable_checklist",
        "decision_list",
        "responsibility_list",
        "conflict_list",
        "metadata_list",
    ]
    text: str | None = None
    items: list[BriefDocumentItem] = Field(default_factory=list)
    status_label: str | None = None


class BriefDocumentSection(BaseModel):
    """Ordered document section used consistently by Web, Markdown, Plain-Text, & future export."""

    section_id: str = Field(..., min_length=1)
    section_number: int = Field(..., ge=1)
    heading: str = Field(..., min_length=1)
    editable: bool = False
    blocks: list[BriefDocumentBlock] = Field(default_factory=list)


class ExportReadyBriefDocument(BaseModel):
    """Authoritative format-independent document AST ready for Web/Markdown/Text/PDF/DOCX."""

    document_version: str = Field(default="brief-doc-v1")
    brief_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    version: int = Field(default=1, ge=1)
    revision: int = Field(default=1, ge=1)
    title: str = Field(..., min_length=1)
    status_label: str = Field(default="Draft — Pending Review")
    approval_state: ApprovalState = Field(default=ApprovalState.NOT_APPROVED)
    is_stale: bool = False
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    sections: list[BriefDocumentSection] = Field(default_factory=list)
    markdown_preview: str = Field(default="")
    plain_text_preview: str = Field(default="")


class BriefSectionDiff(BaseModel):
    """Section-level comparison entry between two saved brief versions."""

    section_key: str = Field(..., min_length=1)
    section_title: str = Field(..., min_length=1)
    previous_text: str = Field(default="")
    updated_text: str = Field(default="")
    changed: bool = True
    manual_edit_affected: bool = False


class BriefVersionComparison(BaseModel):
    """Structured comparison between a baseline brief version and a newer regenerated draft."""

    project_id: str = Field(..., min_length=1)
    old_brief_id: str = Field(..., min_length=1)
    old_version: int = Field(..., ge=1)
    new_brief_id: str = Field(..., min_length=1)
    new_version: int = Field(..., ge=1)
    changed_sections: list[str] = Field(default_factory=list)
    section_diffs: list[BriefSectionDiff] = Field(default_factory=list)
    added_pending_decisions: list[str] = Field(default_factory=list)
    removed_pending_decisions: list[str] = Field(default_factory=list)
    changed_requirement_ids: list[str] = Field(default_factory=list)
    changed_approved_deliverable_ids: list[str] = Field(default_factory=list)
    affected_manual_edits: list[str] = Field(default_factory=list)
    summary_note: str = Field(default="")


# ---- Strict Gemini & Groq compatible optional wording schema (NO Field defaults!) ----


class LLMBriefWordingResponse(BaseModel):
    """Strict structured response for optional Engine 4 narrative wording polish."""

    model_config = ConfigDict(extra="forbid")

    improved_overview: str = Field(..., min_length=1, max_length=1600)
    improved_objectives: list[str]
    improved_timeline_summary: str = Field(..., min_length=1, max_length=500)
    notes: list[str]


class ProjectBrief(BaseModel):
    """Structured, editable project brief built from validated Engine 1-3 domain records.

    Draft brief generation is permitted while unresolved decisions remain, and
    never implies client approval of the brief or unapproved requirements.
    """

    brief_id: str = Field(default="brf_draft", min_length=1)
    project_id: str = Field(..., min_length=1)
    project_category: str = Field(default="general")
    version: int = Field(default=1, ge=1)
    revision: int = Field(default=1, ge=1)
    title: str = Field(..., min_length=1)
    overview: str = Field(default="")
    project_objectives: list[str] = Field(default_factory=list)
    target_users: str = Field(default="To be confirmed.")

    # Legacy + Prompt 14 compatible scope & deliverable collections
    confirmed_requirements: list[RequirementRecord] = Field(default_factory=list)
    confirmed_deliverables: list[DeliverableItem] = Field(default_factory=list)
    preliminary_deliverables: list[DeliverableItem] = Field(default_factory=list)
    functional_requirements: list[BriefScopeItem] = Field(default_factory=list)
    non_functional_requirements: list[BriefScopeItem] = Field(default_factory=list)
    pending_scope: list[BriefScopeItem] = Field(default_factory=list)

    # Responsibilities & constraints
    constraints: list[str] = Field(default_factory=list)
    technical_constraints: list[BriefConstraintItem] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    client_responsibilities: list[BriefResponsibilityItem] = Field(default_factory=list)
    developer_responsibilities: list[BriefResponsibilityItem] = Field(default_factory=list)
    unassigned_responsibilities: list[BriefResponsibilityItem] = Field(default_factory=list)
    timeline: str = Field(default="To be confirmed.")

    # Exclusions, tentative items, unresolved gaps, conflicts, proposals
    explicit_exclusions: list[BriefExclusionItem] = Field(default_factory=list)
    tentative_future_scope: list[BriefTentativeItem] = Field(default_factory=list)
    pending_decisions: list[DecisionRecord] = Field(default_factory=list)
    unresolved_decisions: list[BriefPendingDecisionItem] = Field(default_factory=list)
    clarification_questions: list[ClarificationQuestion] = Field(default_factory=list)
    conflicts: list[BriefConflictItem] = Field(default_factory=list)
    assumptions_and_proposals: list[BriefAssumptionProposalItem] = Field(default_factory=list)

    # Evidence, template presentation & user-editable section notes
    source_references: list[str] = Field(default_factory=list)
    evidence_links: list[BriefEvidenceLink] = Field(default_factory=list)
    section_blocks: list[BriefSectionBlock] = Field(default_factory=list)
    section_notes: dict[str, str] = Field(default_factory=dict)

    # Upstream revision snapshots, staleness, wording metadata, and non-approval states
    template_id: str = Field(default="standard")
    template_version: str = Field(default="brief-template-v1")
    source_fingerprint: str = Field(default="unlinked")
    extraction_run_id: str | None = None
    analysis_run_id: str | None = None
    clarification_run_id: str | None = None
    is_stale: bool = False
    stale_reason: str | None = None
    reused_in_flight: bool = False
    status: BriefDraftStatus = "draft_pending_review"
    review_status: ReviewStatus = Field(default=ReviewStatus.PENDING_REVIEW)
    approval_state: ApprovalState = Field(default=ApprovalState.NOT_APPROVED)

    ai_wording_used: bool = False
    wording_provider: AIProviderKind | None = None
    wording_model: str | None = None
    wording_prompt_version: str | None = None
    warnings: list[str] = Field(default_factory=list)
    rejected_wording_attempts: list[str] = Field(default_factory=list)
    revision_history: list[BriefRevisionSummary] = Field(default_factory=list)
    manual_edit_fields: list[str] = Field(default_factory=list)
    regeneration_notices: list[str] = Field(default_factory=list)
    parent_brief_id: str | None = None
    quality_report: BriefQualityReport | None = None
    traceability_report: BriefTraceabilityReport | None = None
    document: ExportReadyBriefDocument | None = None
    storage_mode: Literal["memory", "supabase"] = "memory"
    storage_notice: str = Field(
        default=(
            "Temporary session storage: project briefs are not persisted across backend restarts."
        )
    )
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def enforce_draft_non_auto_approval(self) -> ProjectBrief:
        """Draft generation & brief editing cannot fabricate client brief approval."""
        if self.approval_state == ApprovalState.APPROVED:
            raise ValueError(
                "Engine 4 draft briefs cannot grant client approval ('approved')."
            )
        return self


class BriefGenerateRequest(BaseModel):
    """Typed request payload to generate or regenerate a draft ProjectBrief."""

    model_config = ConfigDict(extra="forbid")

    use_ai_wording: bool = False
    force_regenerate: bool = False


class BriefUpdateRequest(BaseModel):
    """Strict allow-listed editable fields for PATCH /briefs/{brief_id}.

    Protected scope, approval, evidence link, exclusion, and deliverable checklists
    cannot be edited via arbitrary JSON patching.
    """

    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(..., ge=1)
    overview: str | None = Field(default=None, max_length=2500)
    project_objectives: list[str] | None = Field(default=None, max_length=20)
    target_users: str | None = Field(default=None, max_length=600)
    timeline: str | None = Field(default=None, max_length=500)
    section_notes: dict[str, str] | None = None
    review_status: ReviewStatus | None = None

    @model_validator(mode="after")
    def validate_non_empty_strings(self) -> BriefUpdateRequest:
        if self.overview is not None and not self.overview.strip():
            raise ValueError("Project overview cannot be blank when provided.")
        if self.target_users is not None and not self.target_users.strip():
            raise ValueError("Target users field cannot be blank; use 'To be confirmed.'")
        if self.timeline is not None and not self.timeline.strip():
            raise ValueError("Timeline field cannot be blank; use 'To be confirmed.'")
        if self.project_objectives is not None:
            cleaned = [obj.strip() for obj in self.project_objectives if obj.strip()]
            self.project_objectives = cleaned
        if self.section_notes is not None:
            if len(self.section_notes) > 20:
                raise ValueError("At most 20 section notes may be submitted in a single update.")
            for key, note in self.section_notes.items():
                if not isinstance(key, str) or not key.strip() or len(key.strip()) > 64:
                    raise ValueError("Section note keys must be non-empty strings up to 64 chars.")
                if len(note) > 2000:
                    raise ValueError("Each section note must be 2000 characters or fewer.")
        return self


class BriefListResponse(BaseModel):
    """Authoritative list of saved project brief versions for a project."""

    project_id: str
    is_stale: bool = False
    stale_reason: str | None = None
    latest_brief: ProjectBrief | None = None
    items: list[ProjectBrief] = Field(default_factory=list)
    storage_mode: Literal["memory", "supabase"] = "memory"
    storage_notice: str = Field(
        default=(
            "Temporary session storage: project briefs are not persisted across backend restarts."
        )
    )
