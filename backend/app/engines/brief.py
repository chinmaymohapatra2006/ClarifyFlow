"""Engine 4 — Evidence-Linked Project Brief Generation module."""

from __future__ import annotations

from uuid import uuid4

from pydantic import BaseModel, Field

from app.engines.brief_document import BriefDocumentBuilder
from app.engines.brief_quality import build_traceability_report, evaluate_brief_quality
from app.engines.brief_rules import compose_deterministic_brief, normalize_brief_inputs
from app.engines.brief_wording import apply_optional_ai_wording
from app.prompts.base import PromptTemplate
from app.prompts.brief import BRIEF_WORDING_PROMPT_V1
from app.providers.base import AIProvider
from app.providers.manager import AIProviderManager
from app.schemas.ambiguity import AmbiguityAnalysisResult
from app.schemas.brief import BriefRevisionSummary, ProjectBrief
from app.schemas.clarification import ClarificationQuestion, ClarificationRunResult
from app.schemas.decision import DecisionRecord
from app.schemas.evidence import EvidenceRecord
from app.schemas.reconciliation import ReconciliationProposal, WorkingDraftRequirement
from app.schemas.requirement import RequirementRecord
from app.schemas.source import SourceRecord


class BriefGenerationInput(BaseModel):
    """Input payload for Engine 4 preserving Prompt 2 compatibility and full E1-E3 context."""

    project_id: str = Field(..., min_length=1)
    title: str = Field(default="Project Brief")
    project_category: str = Field(default="other")
    project_description: str = Field(default="")
    sources: list[SourceRecord] = Field(default_factory=list)
    requirements: list[RequirementRecord] = Field(default_factory=list)
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    decisions: list[DecisionRecord] = Field(default_factory=list)
    questions: list[ClarificationQuestion] = Field(default_factory=list)

    # Full Engine 1-3 & Reconciliation context
    analysis_result: AmbiguityAnalysisResult | None = None
    clarification_run: ClarificationRunResult | None = None
    working_draft_requirements: list[WorkingDraftRequirement] = Field(default_factory=list)
    reconciliation_proposals: list[ReconciliationProposal] = Field(default_factory=list)
    source_fingerprint: str = Field(default="unlinked")
    extraction_run_id: str | None = None
    analysis_run_id: str | None = None
    clarification_run_id: str | None = None

    # Versioning, manual edit retention, and optional wording toggle
    brief_id: str | None = None
    version: int = Field(default=1, ge=1)
    existing_section_notes: dict[str, str] = Field(default_factory=dict)
    previous_revisions: list[BriefRevisionSummary] = Field(default_factory=list)
    manual_edit_fields: list[str] = Field(default_factory=list)
    regeneration_notices: list[str] = Field(default_factory=list)
    parent_brief_id: str | None = None
    use_ai_wording: bool = False


class BriefGenerationOutput(BaseModel):
    """Output payload produced by Engine 4."""

    brief: ProjectBrief


class BriefGenerationEngine:
    """Isolated boundary for Engine 4 (Deterministic Project Brief + Optional Wording)."""

    name = "brief_generation"

    def __init__(
        self,
        provider: AIProviderManager | AIProvider | None = None,
        *,
        prompt_template: PromptTemplate | None = None,
    ) -> None:
        self._provider = provider
        self._prompt_template = prompt_template or BRIEF_WORDING_PROMPT_V1

    async def run(self, payload: BriefGenerationInput) -> BriefGenerationOutput:
        """Generate a validated draft ProjectBrief deterministically, with optional AI polish."""
        # Preserve Prompt 2 boundary test compatibility for bare non-manager stubs.
        if (
            self._provider is not None
            and not isinstance(self._provider, AIProviderManager)
            and not hasattr(self._provider, "execute_structured")
        ):
            raise NotImplementedError(
                "BriefGenerationEngine requires None (deterministic mode) or AIProviderManager."
            )

        aggregated = normalize_brief_inputs(
            project_id=payload.project_id,
            title=payload.title,
            project_category=payload.project_category,
            project_description=payload.project_description,
            sources=payload.sources,
            requirements=payload.requirements,
            evidence=payload.evidence,
            decisions=payload.decisions,
            questions=payload.questions,
            analysis_result=payload.analysis_result,
            clarification_run=payload.clarification_run,
            working_draft_requirements=payload.working_draft_requirements,
            reconciliation_proposals=payload.reconciliation_proposals,
            source_fingerprint=payload.source_fingerprint,
            extraction_run_id=payload.extraction_run_id,
            analysis_run_id=payload.analysis_run_id,
            clarification_run_id=payload.clarification_run_id,
            version=payload.version,
        )

        brief = compose_deterministic_brief(
            aggregated,
            existing_section_notes=payload.existing_section_notes,
            previous_revisions=payload.previous_revisions,
        )

        brief_id = f"brf_{uuid4().hex[:12]}"
        brief = brief.model_copy(
            update={
                "brief_id": brief_id,
                "parent_brief_id": payload.parent_brief_id,
                "manual_edit_fields": list(payload.manual_edit_fields),
                "regeneration_notices": list(payload.regeneration_notices),
            }
        )

        if payload.use_ai_wording and self._provider is not None:
            brief = await apply_optional_ai_wording(
                brief=brief,
                provider=self._provider,
                prompt_template=self._prompt_template,
            )

        sources_map = {s.source_id: s for s in payload.sources}
        evidence_map = aggregated.evidence_by_id
        doc = BriefDocumentBuilder.build(brief, sources_by_id=sources_map)
        quality = evaluate_brief_quality(
            brief,
            sources_by_id=sources_map,
            evidence_by_id=evidence_map,
            valid_requirement_ids={r.requirement_id for r in aggregated.requirements},
        )
        traceability = build_traceability_report(
            brief,
            sources_by_id=sources_map,
            stale_req_ids=aggregated.stale_req_ids,
        )

        # Record initial generation revision snapshot
        rev_entry = BriefRevisionSummary(
            version=brief.version,
            revision=brief.revision,
            event_type="regenerated" if payload.version > 1 else "generated",
            overview_snapshot=brief.overview,
            edited_by="engine4",
            note=(
                "AI wording applied cleanly."
                if brief.ai_wording_used
                else "Deterministic structured brief generated."
            ),
            created_at=brief.generated_at,
        )
        brief = brief.model_copy(
            update={
                "document": doc,
                "quality_report": quality,
                "traceability_report": traceability,
                "revision_history": [*brief.revision_history, rev_entry],
            }
        )
        return BriefGenerationOutput(brief=brief)
