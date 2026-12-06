"""Engine 3 — Isolated Answer Interpretation and Proposal Generation module."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from app.core.exceptions import AppError
from app.engines.reconciliation_rules import analyze_recorded_responses
from app.engines.reconciliation_verify import finalize_reconciliation_outputs
from app.prompts.base import PromptTemplate, sanitize_source_text
from app.prompts.clarification import CLARIFICATION_RECONCILIATION_PROMPT_V1
from app.providers.base import AIProvider, AIProviderKind
from app.providers.manager import AIProviderManager
from app.schemas.ambiguity import RequirementAssessment
from app.schemas.clarification import ClarificationQuestion, ClarificationRunResult
from app.schemas.decision import ClarificationResponse
from app.schemas.reconciliation import (
    LLMReconciliationResponse,
    ReconciliationProposal,
    ReconciliationRunResult,
    ResponseInterpretation,
    WorkingDraftRequirement,
)


class ReconciliationInput(BaseModel):
    """Input payload for Engine 3 response interpretation & reconciliation."""

    project_id: str = Field(..., min_length=1)
    project_category: str = Field(default="general")
    clarification_run: ClarificationRunResult
    target_question: ClarificationQuestion
    target_responses: list[ClarificationResponse] = Field(..., min_length=1)
    assessments: list[RequirementAssessment] = Field(default_factory=list)
    working_draft_requirements: list[WorkingDraftRequirement] = Field(default_factory=list)


class ReconciliationOutput(BaseModel):
    """Structured Engine 3 reconciliation result convertible to API contract."""

    reconciliation_run_id: str = Field(default_factory=lambda: f"rec_{uuid4().hex[:12]}")
    project_id: str
    question_id: str
    response_ids: list[str]
    clarification_run_id: str
    analysis_run_id: str
    source_fingerprint: str
    provider: AIProviderKind
    model: str
    prompt_version: str
    fallback_used: bool = False
    retry_count: int = 0
    interpretation: ResponseInterpretation
    proposals: list[ReconciliationProposal] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    rejected_proposals: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def to_run_result(
        self,
        *,
        storage_mode: Literal["memory", "supabase"] = "memory",
        storage_notice: str | None = None,
    ) -> ReconciliationRunResult:
        """Convert engine output into canonical API ReconciliationRunResult."""
        default_notice = (
            "Persisted in Supabase PostgreSQL with project-owner Row Level Security."
            if storage_mode == "supabase"
            else "Temporary session storage: reconciliation history is not persisted across "
            "backend restarts."
        )
        return ReconciliationRunResult(
            reconciliation_run_id=self.reconciliation_run_id,
            project_id=self.project_id,
            question_id=self.question_id,
            response_ids=self.response_ids,
            clarification_run_id=self.clarification_run_id,
            analysis_run_id=self.analysis_run_id,
            source_fingerprint=self.source_fingerprint,
            is_stale=False,
            provider=self.provider,
            model=self.model,
            prompt_version=self.prompt_version,
            fallback_used=self.fallback_used,
            retry_count=self.retry_count,
            interpretation=self.interpretation,
            proposals=self.proposals,
            warnings=self.warnings,
            rejected_proposals=self.rejected_proposals,
            storage_mode=storage_mode,
            storage_notice=storage_notice or default_notice,
            created_at=self.created_at,
        )


def _format_reconciliation_messages(payload: ReconciliationInput) -> list[tuple[str | None, str]]:
    """Format trusted question/requirement context & untrusted responses cleanly."""
    req_context = [
        {
            "requirement_id": a.requirement_id,
            "title": sanitize_source_text(a.title),
            "description": sanitize_source_text(a.description),
            "classification": str(a.classification),
            "scope_type": str(a.scope_type),
        }
        for a in payload.assessments
    ]
    open_questions = [
        {
            "question_id": q.question_id,
            "question_text": sanitize_source_text(q.question_text),
            "related_requirement_ids": q.related_requirement_ids or [q.related_requirement_id],
        }
        for q in payload.clarification_run.questions
    ]
    meta = {
        "project_id": payload.project_id,
        "target_question": {
            "question_id": payload.target_question.question_id,
            "question_text": sanitize_source_text(payload.target_question.question_text),
            "related_requirement_ids": (
                payload.target_question.related_requirement_ids
                or [payload.target_question.related_requirement_id]
            ),
            "related_issue_ids": payload.target_question.related_issue_ids,
        },
        "requirements": req_context,
        "open_questions": open_questions,
    }
    messages: list[tuple[str | None, str]] = [
        ("reconciliation_context", json.dumps(meta, ensure_ascii=False))
    ]
    resp_payloads = [
        {
            "response_id": resp.response_id,
            "decision_option": str(resp.decision_option) if resp.decision_option else None,
            "response_source_type": str(resp.response_source_type),
            "provided_by_client_directly": resp.provided_by_client_directly,
            "response_text": sanitize_source_text(resp.response_text or ""),
            "proposal_text": sanitize_source_text(resp.proposal_text or ""),
            "explanatory_note": sanitize_source_text(resp.explanatory_note or ""),
        }
        for resp in payload.target_responses
    ]
    if len(resp_payloads) <= 10:
        for item in resp_payloads:
            messages.append((str(item["response_id"]), json.dumps(item, ensure_ascii=False)))
    else:
        batch_size = max(2, (len(resp_payloads) + 9) // 10)
        for batch_idx, start in enumerate(range(0, len(resp_payloads), batch_size), start=1):
            chunk = resp_payloads[start : start + batch_size]
            messages.append(
                (f"responses_batch_{batch_idx}", json.dumps({"items": chunk}, ensure_ascii=False))
            )
    return messages


class ReconciliationEngine:
    """Isolated boundary for Engine 3 Answer Interpretation & Reconciliation."""

    name = "clarification_reconciliation"

    def __init__(
        self,
        provider: AIProviderManager | AIProvider,
        *,
        prompt_template: PromptTemplate | None = None,
    ) -> None:
        self._provider = provider
        self._prompt_template = prompt_template or CLARIFICATION_RECONCILIATION_PROMPT_V1

    async def run(self, payload: ReconciliationInput) -> ReconciliationOutput:
        """Interpret recorded clarification responses & propose safe draft changes."""
        if not isinstance(self._provider, AIProviderManager) and not hasattr(
            self._provider, "execute_structured"
        ):
            raise NotImplementedError(
                "ReconciliationEngine requires an AIProviderManager instance."
            )

        if payload.clarification_run.project_id != payload.project_id:
            raise AppError(
                "Clarification run does not belong to the requested project.",
                code="INVALID_PROJECT_CONTEXT",
                status_code=422,
            )

        if payload.clarification_run.is_stale:
            raise AppError(
                "Clarification questions are stale relative to current project sources. "
                "Refresh analysis before reconciling responses.",
                code="STALE_CLARIFICATIONS",
                status_code=409,
            )

        if any(r.project_id != payload.project_id for r in payload.target_responses):
            raise AppError(
                "Response record belongs to a different project.",
                code="CROSS_PROJECT_RESPONSE_FORBIDDEN",
                status_code=422,
            )

        assessments_by_id = {a.requirement_id: a for a in payload.assessments}
        drafts_by_id = {d.requirement_id: d for d in payload.working_draft_requirements}

        det_bundle = analyze_recorded_responses(
            question=payload.target_question,
            responses=payload.target_responses,
            all_questions=payload.clarification_run.questions,
            assessments=assessments_by_id,
            drafts=drafts_by_id,
        )

        messages = _format_reconciliation_messages(payload)
        ai_request = self._prompt_template.build_request(
            messages,
            context_metadata={
                "project_id": payload.project_id,
                "question_id": payload.target_question.question_id,
                "response_count": str(len(payload.target_responses)),
            },
        )
        ai_result = await self._provider.execute_structured(
            ai_request, LLMReconciliationResponse
        )

        rec_run_id = f"rec_{uuid4().hex[:12]}"
        interpretation, proposals, warnings, rejected = finalize_reconciliation_outputs(
            reconciliation_run_id=rec_run_id,
            project_id=payload.project_id,
            question=payload.target_question,
            responses=payload.target_responses,
            all_questions=payload.clarification_run.questions,
            assessments=assessments_by_id,
            drafts=drafts_by_id,
            analysis_run_id=payload.clarification_run.analysis_run_id,
            source_fingerprint=payload.clarification_run.source_fingerprint,
            llm_output=ai_result.data,
            det_bundle=det_bundle,
        )

        return ReconciliationOutput(
            reconciliation_run_id=rec_run_id,
            project_id=payload.project_id,
            question_id=payload.target_question.question_id,
            response_ids=[r.response_id for r in payload.target_responses],
            clarification_run_id=payload.clarification_run.clarification_run_id,
            analysis_run_id=payload.clarification_run.analysis_run_id,
            source_fingerprint=payload.clarification_run.source_fingerprint,
            provider=ai_result.provider,
            model=ai_result.model,
            prompt_version=ai_result.prompt_version,
            fallback_used=ai_result.fallback_used,
            retry_count=ai_result.retry_count,
            interpretation=interpretation,
            proposals=proposals,
            warnings=warnings,
            rejected_proposals=rejected,
            created_at=interpretation.created_at,
        )
