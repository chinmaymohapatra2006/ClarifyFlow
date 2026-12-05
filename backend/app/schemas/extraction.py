"""Engine 1 (Requirement Extraction) intermediate, API, and Engine 2 handoff schemas."""

from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.providers.base import AIProviderKind
from app.schemas.enums import (
    ApprovalState,
    ClientConfirmationState,
    EvidenceOrigin,
    ReviewStatus,
    ScopeType,
    SourceType,
)
from app.schemas.evidence import EvidenceRecord
from app.schemas.source import SourceRecord

AnchorConfidence = Literal["exact_unique", "ambiguous_repeated", "unresolved"]
ValidationOutcome = Literal["valid", "needs_review", "rejected_invalid_evidence", "stale"]


class ExtractionCategory(StrEnum):
    """Configurable Engine 1 taxonomy describing what kind of statement was extracted."""

    PROJECT_OBJECTIVE = "project_objective"
    FUNCTIONAL = "functional"
    NON_FUNCTIONAL = "non_functional"
    DELIVERABLE = "deliverable"
    PLATFORM = "platform"
    TECHNICAL_CONSTRAINT = "technical_constraint"
    INTEGRATION = "integration"
    TIMELINE = "timeline"
    RESPONSIBILITY = "responsibility"
    BUDGET = "budget"
    EXCLUSION = "exclusion"
    TENTATIVE = "tentative"


class StatedActor(StrEnum):
    """Actor referenced in an extracted requirement or responsibility."""

    CLIENT = "client"
    DEVELOPER = "developer"
    SHARED = "shared"
    UNSPECIFIED = "unspecified"


class LLMExtractionEvidenceItem(BaseModel):
    """Strict structured-output schema for a single source quote returned by an LLM."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(..., min_length=1)
    quoted_text: str = Field(..., min_length=1)


class LLMExtractionCandidateItem(BaseModel):
    """Strict structured-output schema for one candidate returned by an LLM.

    All properties are explicitly required and extra fields are forbidden so the
    schema works identically on Gemini responseSchema and Groq strict json_schema.
    """

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=200)
    description: str = Field(..., min_length=1, max_length=1000)
    extraction_category: ExtractionCategory
    scope_type: ScopeType
    stated_actor: StatedActor
    evidence: list[LLMExtractionEvidenceItem] = Field(..., min_length=1)
    is_potential_conflict: bool
    conflict_note: str | None


class LLMExtractionResponse(BaseModel):
    """Top-level structured-output contract expected from Engine 1 LLM calls."""

    model_config = ConfigDict(extra="forbid")

    candidates: list[LLMExtractionCandidateItem]
    warnings: list[str]


class ExtractionEvidenceItem(BaseModel):
    """Verified evidence record enriched with source provenance for safe review."""

    evidence: EvidenceRecord
    source_type: SourceType
    evidence_origin: EvidenceOrigin
    client_confirmation: ClientConfirmationState
    source_revision: int = Field(default=1, ge=1)
    requires_human_review: bool = False
    verification_reasons: list[str] = Field(default_factory=list)
    occurrence_count: int = Field(default=1, ge=1)
    is_ambiguous_occurrence: bool = False
    anchor_confidence: AnchorConfidence = Field(default="exact_unique")


class ExtractionCandidate(BaseModel):
    """Server-validated candidate requirement awaiting Engine 2 analysis and human review."""

    candidate_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    extraction_category: ExtractionCategory
    scope_type: ScopeType
    stated_actor: StatedActor = Field(default=StatedActor.UNSPECIFIED)
    review_status: ReviewStatus = Field(default=ReviewStatus.PENDING_REVIEW)
    approval_state: ApprovalState = Field(default=ApprovalState.NOT_APPROVED)
    validation_outcome: ValidationOutcome = Field(default="valid")
    needs_human_review: bool = Field(default=False)
    evidence: list[ExtractionEvidenceItem] = Field(default_factory=list)
    has_valid_evidence: bool = Field(default=False)
    is_potential_conflict: bool = Field(default=False)
    conflict_note: str | None = Field(default=None)
    is_possible_duplicate: bool = Field(default=False)
    duplicate_note: str | None = Field(default=None)
    related_candidate_ids: list[str] = Field(default_factory=list)
    validation_warnings: list[str] = Field(default_factory=list)


class ExtractionRunResult(BaseModel):
    """Validated result of one Engine 1 execution on a project's sources."""

    run_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    extraction_status: Literal["completed", "completed_with_warnings", "stale"]
    source_fingerprint: str = Field(..., min_length=1)
    source_revisions: dict[str, int] = Field(default_factory=dict)
    analyzed_source_count: int = Field(default=0, ge=0)
    is_stale: bool = Field(default=False)
    reused_in_flight: bool = Field(default=False)
    provider: AIProviderKind
    model: str
    prompt_version: str
    fallback_used: bool = False
    retry_count: int = Field(default=0, ge=0)
    candidates: list[ExtractionCandidate] = Field(default_factory=list)
    rejected_candidates: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    storage_notice: str = Field(
        default=(
            "Temporary session storage: extraction runs are not persisted across "
            "backend restarts yet."
        )
    )
    created_at: datetime


class Engine1SourceSnapshot(BaseModel):
    """Clean provenance snapshot of an analyzed source for Engine 2 consumption."""

    source_id: str = Field(..., min_length=1)
    source_type: SourceType
    evidence_origin: EvidenceOrigin
    client_confirmation: ClientConfirmationState
    entered_by: str = Field(..., min_length=1)
    revision: int = Field(..., ge=1)
    source_date: datetime | None = Field(default=None)
    created_at: datetime


class Engine1SnapshotMetadata(BaseModel):
    """Execution and revision snapshot passed from Engine 1 into Engine 2."""

    run_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    source_fingerprint: str = Field(..., min_length=1)
    source_revisions: dict[str, int] = Field(default_factory=dict)
    is_stale: bool = False
    provider: AIProviderKind
    model: str
    prompt_version: str
    fallback_used: bool = False
    created_at: datetime


class Engine2HandoffCandidate(BaseModel):
    """Validated, provider-independent candidate record ready for Engine 2 classification."""

    candidate_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    extraction_category: ExtractionCategory
    scope_type: ScopeType
    stated_actor: StatedActor
    review_status: ReviewStatus
    approval_state: ApprovalState
    validation_outcome: ValidationOutcome
    needs_human_review: bool
    has_valid_evidence: bool
    is_tentative: bool
    is_explicit_exclusion: bool
    is_potential_conflict: bool
    conflict_note: str | None = None
    is_possible_duplicate: bool
    duplicate_note: str | None = None
    related_candidate_ids: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    evidence: list[ExtractionEvidenceItem] = Field(default_factory=list)
    source_origins: list[EvidenceOrigin] = Field(default_factory=list)
    validation_warnings: list[str] = Field(default_factory=list)


class Engine2HandoffPayload(BaseModel):
    """Structured Engine 1 -> Engine 2 handoff contract decoupled from AI provider formats."""

    project_id: str = Field(..., min_length=1)
    handoff_version: str = Field(default="engine2-handoff-v1")
    snapshot: Engine1SnapshotMetadata
    sources: list[Engine1SourceSnapshot] = Field(default_factory=list)
    candidates: list[Engine2HandoffCandidate] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    rejected_candidates: list[str] = Field(default_factory=list)


def build_engine2_handoff(
    run_result: ExtractionRunResult,
    sources: Sequence[SourceRecord],
) -> Engine2HandoffPayload:
    """Convert an authoritative ExtractionRunResult into a validated Engine 2 handoff payload."""
    source_snapshots = [
        Engine1SourceSnapshot(
            source_id=src.source_id,
            source_type=src.source_type,
            evidence_origin=src.evidence_origin,
            client_confirmation=src.client_confirmation,
            entered_by=src.entered_by,
            revision=src.revision,
            source_date=src.source_date,
            created_at=src.created_at,
        )
        for src in sources
    ]
    handoff_candidates = [
        Engine2HandoffCandidate(
            candidate_id=cand.candidate_id,
            project_id=cand.project_id,
            title=cand.title,
            description=cand.description,
            extraction_category=cand.extraction_category,
            scope_type=cand.scope_type,
            stated_actor=cand.stated_actor,
            review_status=cand.review_status,
            approval_state=cand.approval_state,
            validation_outcome=cand.validation_outcome,
            needs_human_review=cand.needs_human_review,
            has_valid_evidence=cand.has_valid_evidence,
            is_tentative=cand.scope_type == ScopeType.TENTATIVE_IDEA,
            is_explicit_exclusion=cand.scope_type == ScopeType.EXPLICIT_EXCLUSION,
            is_potential_conflict=cand.is_potential_conflict,
            conflict_note=cand.conflict_note,
            is_possible_duplicate=cand.is_possible_duplicate,
            duplicate_note=cand.duplicate_note,
            related_candidate_ids=list(cand.related_candidate_ids),
            source_ids=list(dict.fromkeys(ev.evidence.source_id for ev in cand.evidence)),
            evidence=list(cand.evidence),
            source_origins=list(dict.fromkeys(ev.evidence_origin for ev in cand.evidence)),
            validation_warnings=list(cand.validation_warnings),
        )
        for cand in run_result.candidates
    ]
    snapshot = Engine1SnapshotMetadata(
        run_id=run_result.run_id,
        project_id=run_result.project_id,
        source_fingerprint=run_result.source_fingerprint,
        source_revisions=dict(run_result.source_revisions),
        is_stale=run_result.is_stale,
        provider=run_result.provider,
        model=run_result.model,
        prompt_version=run_result.prompt_version,
        fallback_used=run_result.fallback_used,
        created_at=run_result.created_at,
    )
    return Engine2HandoffPayload(
        project_id=run_result.project_id,
        snapshot=snapshot,
        sources=source_snapshots,
        candidates=handoff_candidates,
        warnings=list(run_result.warnings),
        rejected_candidates=list(run_result.rejected_candidates),
    )
