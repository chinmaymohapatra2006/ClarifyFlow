"""Engine 2 — Intelligent Ambiguity Detection, Classification, and Missing-Info Analysis."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from app.core.categories import DEFAULT_CATEGORIES, CategoryContext
from app.core.exceptions import AppError
from app.engines.ambiguity_checklists import CATEGORY_CHECKLIST_RULES
from app.engines.ambiguity_verify import validate_and_finalize_ambiguity_result
from app.prompts.ambiguity import AMBIGUITY_PROMPT_V2
from app.prompts.base import PromptTemplate, sanitize_source_text
from app.providers.base import AIProvider, AIProviderKind
from app.providers.manager import AIProviderManager
from app.schemas.ambiguity import (
    AmbiguityAnalysisResult,
    AmbiguityAnalysisSummary,
    ConflictIssue,
    LLMAmbiguityAnalysisResponse,
    MissingDecisionIssue,
    RequirementAssessment,
)
from app.schemas.decision import DecisionRecord
from app.schemas.enums import DecisionOwner
from app.schemas.evidence import EvidenceRecord
from app.schemas.extraction import Engine2HandoffPayload
from app.schemas.requirement import RequirementRecord
from app.schemas.source import SourceRecord


class AmbiguityInput(BaseModel):
    """Input payload for Engine 2 accepting validated Engine 1 handoff data."""

    project_id: str = Field(..., min_length=1)
    project_category: str = Field(default="general")
    sources: list[SourceRecord] = Field(default_factory=list)
    requirements: list[RequirementRecord] = Field(default_factory=list)
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    decisions: list[DecisionRecord] = Field(default_factory=list)
    category_context: CategoryContext | None = Field(default=None)
    extraction_handoff: Engine2HandoffPayload | None = Field(default=None)


class AmbiguityOutput(BaseModel):
    """Structured Engine 2 output convertible to API AmbiguityAnalysisResult."""

    analysis_id: str = Field(default_factory=lambda: f"amb_{uuid4().hex[:12]}")
    project_id: str = Field(..., min_length=1)
    project_category: str = Field(default="general")
    extraction_run_id: str = Field(default="ext_none")
    analysis_status: Literal["completed", "completed_with_warnings", "stale"] = "completed"
    source_fingerprint: str = Field(default="unlinked")
    source_revisions: dict[str, int] = Field(default_factory=dict)
    provider: AIProviderKind = AIProviderKind.MOCK
    model: str = "unconfigured"
    prompt_version: str = "ambiguity-v2"
    fallback_used: bool = False
    retry_count: int = 0
    assessments: list[RequirementAssessment] = Field(default_factory=list)
    missing_decisions: list[MissingDecisionIssue] = Field(default_factory=list)
    conflicts: list[ConflictIssue] = Field(default_factory=list)
    summary: AmbiguityAnalysisSummary = Field(default_factory=AmbiguityAnalysisSummary)
    classified_requirements: list[RequirementRecord] = Field(default_factory=list)
    pending_decisions: list[DecisionRecord] = Field(default_factory=list)
    unresolved_issues: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    rejected_issues: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def to_analysis_result(self) -> AmbiguityAnalysisResult:
        """Convert Engine 2 output into the canonical API AmbiguityAnalysisResult."""
        return AmbiguityAnalysisResult(
            analysis_id=self.analysis_id,
            project_id=self.project_id,
            project_category=self.project_category,
            extraction_run_id=self.extraction_run_id,
            analysis_status=self.analysis_status,
            source_fingerprint=self.source_fingerprint,
            source_revisions=self.source_revisions,
            is_stale=False,
            provider=self.provider,
            model=self.model,
            prompt_version=self.prompt_version,
            fallback_used=self.fallback_used,
            retry_count=self.retry_count,
            assessments=self.assessments,
            missing_decisions=self.missing_decisions,
            conflicts=self.conflicts,
            summary=self.summary,
            warnings=self.warnings,
            rejected_issues=self.rejected_issues,
            created_at=self.created_at,
        )


def _format_handoff_context(
    handoff: Engine2HandoffPayload,
    project_category: str,
    category_context: CategoryContext | None,
) -> list[tuple[str | None, str]]:
    """Format Engine 1 handoff and category context safely as delimited structured input."""
    resolved_ctx = category_context or DEFAULT_CATEGORIES.get(project_category)
    applicable_topics = [
        rule.title
        for rule in CATEGORY_CHECKLIST_RULES
        if project_category in rule.categories or project_category == "other"
    ]

    meta_payload = {
        "project_id": handoff.project_id,
        "project_category": project_category,
        "focus_areas": resolved_ctx.focus_areas if resolved_ctx else [],
        "category_checklist_hints": applicable_topics,
        "extraction_run_id": handoff.snapshot.run_id,
        "sources": [
            {
                "source_id": s.source_id,
                "source_type": str(s.source_type),
                "evidence_origin": str(s.evidence_origin),
                "client_confirmation": str(s.client_confirmation),
                "revision": s.revision,
            }
            for s in handoff.sources
        ],
    }

    messages: list[tuple[str | None, str]] = [
        ("engine1_context", json.dumps(meta_payload, ensure_ascii=False)),
    ]

    cand_payloads = [
        {
            "requirement_id": cand.candidate_id,
            "title": sanitize_source_text(cand.title),
            "description": sanitize_source_text(cand.description),
            "extraction_category": str(cand.extraction_category),
            "scope_type": str(cand.scope_type),
            "stated_actor": str(cand.stated_actor),
            "is_tentative": cand.is_tentative,
            "is_explicit_exclusion": cand.is_explicit_exclusion,
            "is_potential_conflict": cand.is_potential_conflict,
            "related_candidate_ids": cand.related_candidate_ids,
            "evidence_quotes": [
                {
                    "source_id": ev.evidence.source_id,
                    "source_type": str(ev.source_type),
                    "evidence_origin": str(ev.evidence_origin),
                    "quoted_text": sanitize_source_text(ev.evidence.quoted_text),
                }
                for ev in cand.evidence
            ],
        }
        for cand in handoff.candidates
    ]

    if len(cand_payloads) <= 10:
        for item in cand_payloads:
            messages.append((str(item["requirement_id"]), json.dumps(item, ensure_ascii=False)))
    else:
        batch_size = max(2, (len(cand_payloads) + 9) // 10)
        for batch_idx, start in enumerate(range(0, len(cand_payloads), batch_size), start=1):
            chunk = cand_payloads[start : start + batch_size]
            messages.append(
                (f"candidates_batch_{batch_idx}", json.dumps({"items": chunk}, ensure_ascii=False))
            )

    return messages


class AmbiguityDetectionEngine:
    """Isolated boundary for Engine 2 (Ambiguity Detection)."""

    name = "ambiguity_detection"

    def __init__(
        self,
        provider: AIProviderManager | AIProvider,
        *,
        prompt_template: PromptTemplate | None = None,
    ) -> None:
        self._provider = provider
        self._prompt_template = prompt_template or AMBIGUITY_PROMPT_V2

    async def run(self, payload: AmbiguityInput) -> AmbiguityOutput:
        """Validate Engine 1 handoff, execute AI ambiguity analysis, and enforce guardrails."""
        if not isinstance(self._provider, AIProviderManager) and not hasattr(
            self._provider, "execute_structured"
        ):
            raise NotImplementedError(
                "AmbiguityDetectionEngine requires an AIProviderManager instance."
            )

        handoff = payload.extraction_handoff
        if handoff is None:
            raise AppError(
                "Validated Engine 1 extraction handoff is required before ambiguity analysis.",
                code="EXTRACTION_REQUIRED",
                status_code=422,
            )

        if handoff.project_id != payload.project_id:
            raise AppError(
                "Extraction handoff does not belong to the requested project.",
                code="INVALID_EXTRACTION_HANDOFF",
                status_code=422,
            )

        if handoff.snapshot.is_stale:
            raise AppError(
                "Extraction results are stale because sources changed. "
                "Re-run requirement extraction before ambiguity analysis.",
                code="STALE_EXTRACTION_INPUT",
                status_code=409,
            )

        valid_candidates = [c for c in handoff.candidates if c.has_valid_evidence]
        if not valid_candidates:
            raise AppError(
                "Cannot analyze ambiguity because there are no evidence-backed candidates.",
                code="EMPTY_EXTRACTION_CANDIDATES",
                status_code=422,
            )

        filtered_handoff = handoff.model_copy(update={"candidates": valid_candidates})
        formatted_messages = _format_handoff_context(
            filtered_handoff,
            payload.project_category,
            payload.category_context,
        )

        ai_request = self._prompt_template.build_request(
            formatted_messages,
            context_metadata={
                "project_id": payload.project_id,
                "project_category": payload.project_category,
                "extraction_run_id": filtered_handoff.snapshot.run_id,
                "candidate_count": str(len(valid_candidates)),
            },
        )

        ai_result = await self._provider.execute_structured(
            ai_request, LLMAmbiguityAnalysisResponse
        )

        assessments, missing_issues, conflicts, summary, warnings, rejected = (
            validate_and_finalize_ambiguity_result(
                project_id=payload.project_id,
                project_category=payload.project_category,
                handoff=filtered_handoff,
                llm_output=ai_result.data,
            )
        )

        if len(valid_candidates) < len(handoff.candidates):
            skipped_count = len(handoff.candidates) - len(valid_candidates)
            rejected.append(
                f"Skipped {skipped_count} candidate(s) without verified evidence."
            )
            warnings.append("Excluded invalid Engine 1 candidates prior to Engine 2 analysis.")

        classified_records = [
            RequirementRecord(
                requirement_id=a.requirement_id,
                project_id=a.project_id,
                title=a.title,
                description=a.description,
                category=str(a.extraction_category),
                classification=a.classification,
                scope_type=a.scope_type,
                decision_owner=a.decision_owner,
                approval_state=a.approval_state,
                review_status=a.review_status,
                priority=a.priority,
                evidence_ids=[ev.evidence.evidence_id for ev in a.evidence],
                reason=a.reason,
                has_conflict=a.has_conflict,
                conflict_note="; ".join(
                    c.title for c in conflicts if a.requirement_id in c.related_requirement_ids
                )
                or None,
            )
            for a in assessments
        ]

        pending_decisions = [
            DecisionRecord(
                decision_id=f"DEC-{idx:03d}",
                requirement_id=miss.related_requirement_ids[0],
                decision_owner=miss.suggested_decision_owner
                if miss.suggested_decision_owner != DecisionOwner.DEVELOPER_PROPOSES
                else DecisionOwner.UNASSIGNED,
                proposed_solution=None,
                approval_state=miss.approval_state,
                review_status=miss.review_status,
            )
            for idx, miss in enumerate(missing_issues, start=1)
        ]

        status_val: Literal["completed", "completed_with_warnings", "stale"] = (
            "completed_with_warnings" if warnings or rejected else "completed"
        )

        return AmbiguityOutput(
            analysis_id=f"amb_{uuid4().hex[:12]}",
            project_id=payload.project_id,
            project_category=payload.project_category,
            extraction_run_id=filtered_handoff.snapshot.run_id,
            analysis_status=status_val,
            source_fingerprint=filtered_handoff.snapshot.source_fingerprint,
            source_revisions=dict(filtered_handoff.snapshot.source_revisions),
            provider=ai_result.provider,
            model=ai_result.model,
            prompt_version=ai_result.prompt_version,
            fallback_used=ai_result.fallback_used,
            retry_count=ai_result.retry_count,
            assessments=assessments,
            missing_decisions=missing_issues,
            conflicts=conflicts,
            summary=summary,
            classified_requirements=classified_records,
            pending_decisions=pending_decisions,
            unresolved_issues=[m.title for m in missing_issues] + [c.title for c in conflicts],
            warnings=list(dict.fromkeys(warnings)),
            rejected_issues=rejected,
            created_at=datetime.now(UTC),
        )
