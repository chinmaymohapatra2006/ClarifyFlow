"""Engine 3 — Clarification Intelligence generation, deduplication, and priority engine."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from app.core.exceptions import AppError
from app.engines.clarification_dedup import (
    CandidateClarificationDraft,
    deduplicate_question_drafts,
)
from app.engines.clarification_priority import (
    limit_clarification_drafts,
    sort_clarification_drafts,
)
from app.engines.clarification_rules import (
    synthesize_question_for_issue,
    validate_proposed_question,
)
from app.prompts.base import PromptTemplate, sanitize_source_text
from app.prompts.clarification import CLARIFICATION_PROMPT_V2
from app.providers.base import AIProvider, AIProviderKind
from app.providers.manager import AIProviderManager
from app.schemas.ambiguity import Engine3HandoffPayload, Engine3UnresolvedIssue
from app.schemas.clarification import (
    ClarificationQuestion,
    ClarificationRunResult,
    DecisionDispositionOption,
    LLMClarificationResponse,
)
from app.schemas.decision import DecisionRecord
from app.schemas.enums import (
    AnswerType,
    ApprovalState,
    ClientConfirmationState,
    DecisionOwner,
    EvidenceOrigin,
    PriorityLevel,
    QuestionStatus,
    ReviewStatus,
)
from app.schemas.requirement import RequirementRecord


class ClarificationInput(BaseModel):
    """Input payload for Engine 3 consuming validated Engine 2 handoff data."""

    project_id: str = Field(..., min_length=1)
    project_category: str = Field(default="general")
    requirements: list[RequirementRecord] = Field(default_factory=list)
    pending_decisions: list[DecisionRecord] = Field(default_factory=list)
    ambiguity_handoff: Engine3HandoffPayload | None = Field(default=None)
    max_questions: int = Field(default=10, ge=1, le=25)
    excluded_topics: list[str] = Field(default_factory=list)
    deferred_issue_ids: list[str] = Field(default_factory=list)
    already_resolved_req_ids: list[str] = Field(default_factory=list)


class ClarificationOutput(BaseModel):
    """Structured Engine 3 output convertible to API ClarificationRunResult."""

    clarification_run_id: str = Field(default_factory=lambda: f"clr_{uuid4().hex[:12]}")
    project_id: str = Field(..., min_length=1)
    project_category: str = Field(default="general")
    analysis_run_id: str = Field(default="amb_none")
    extraction_run_id: str = Field(default="ext_none")
    generation_status: Literal["completed", "completed_with_warnings", "stale"] = "completed"
    source_fingerprint: str = Field(default="unlinked")
    source_revisions: dict[str, int] = Field(default_factory=dict)
    provider: AIProviderKind = AIProviderKind.MOCK
    model: str = "unconfigured"
    prompt_version: str = "clarification-v2"
    fallback_used: bool = False
    retry_count: int = 0
    max_questions_limit: int = 10
    total_unresolved_issues: int = 0
    deferred_issue_ids: list[str] = Field(default_factory=list)
    remaining_unresolved_issue_ids: list[str] = Field(default_factory=list)
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    decisions: list[DecisionRecord] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    rejected_questions: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def to_run_result(
        self,
        *,
        storage_mode: Literal["memory", "supabase"] = "memory",
        storage_notice: str | None = None,
    ) -> ClarificationRunResult:
        """Convert Engine 3 output into the canonical API ClarificationRunResult."""
        default_notice = (
            "Persisted in Supabase PostgreSQL with project-owner Row Level Security."
            if storage_mode == "supabase"
            else "Temporary session storage: Engine 3 clarifications are not persisted across "
            "backend restarts."
        )
        return ClarificationRunResult(
            clarification_run_id=self.clarification_run_id,
            project_id=self.project_id,
            project_category=self.project_category,
            analysis_run_id=self.analysis_run_id,
            extraction_run_id=self.extraction_run_id,
            generation_status=self.generation_status,
            source_fingerprint=self.source_fingerprint,
            source_revisions=self.source_revisions,
            is_stale=False,
            provider=self.provider,
            model=self.model,
            prompt_version=self.prompt_version,
            fallback_used=self.fallback_used,
            retry_count=self.retry_count,
            max_questions_limit=self.max_questions_limit,
            total_unresolved_issues=self.total_unresolved_issues,
            deferred_issue_ids=self.deferred_issue_ids,
            remaining_unresolved_issue_ids=self.remaining_unresolved_issue_ids,
            questions=self.questions,
            decisions=self.decisions,
            responses=[],
            warnings=self.warnings,
            rejected_questions=self.rejected_questions,
            storage_mode=storage_mode,
            storage_notice=storage_notice or default_notice,
            created_at=self.created_at,
            updated_at=self.created_at,
        )


def _format_handoff_for_clarification(
    handoff: Engine3HandoffPayload,
    issues: list[Engine3UnresolvedIssue],
    max_questions: int,
) -> list[tuple[str | None, str]]:
    """Format validated Engine 2 handoff safely as delimited untrusted context."""
    meta = {
        "project_id": handoff.project_id,
        "project_category": handoff.project_category,
        "analysis_id": handoff.analysis_id,
        "extraction_run_id": handoff.extraction_run_id,
        "max_questions": max_questions,
        "unresolved_count": len(issues),
        "confirmed_titles": [
            sanitize_source_text(item.title) for item in handoff.confirmed_context
        ],
    }
    messages: list[tuple[str | None, str]] = [
        ("engine2_context", json.dumps(meta, ensure_ascii=False)),
    ]

    priority_rank = {"blocking": 0, "important": 1, "preference": 2}
    ordered_issues = sorted(
        issues,
        key=lambda iss: priority_rank.get(str(iss.priority).lower(), 3),
    )

    max_prompt_chars = 55_000
    running_chars = len(messages[0][1])
    issue_payloads: list[dict[str, object]] = []
    for issue in ordered_issues:
        item_payload = {
            "issue_id": issue.issue_id,
            "issue_category": issue.issue_category,
            "classification_context": str(issue.classification_context),
            "title": sanitize_source_text(issue.title),
            "explanation": sanitize_source_text(issue.explanation),
            "priority": str(issue.priority),
            "priority_reason": sanitize_source_text(issue.priority_reason),
            "related_requirement_ids": issue.related_requirement_ids,
            "source_ids": issue.source_ids,
            "evidence_ids": issue.evidence_ids,
            "recommended_clarification_approach": issue.recommended_clarification_approach,
            "can_defer": issue.can_defer,
            "can_exclude": issue.can_exclude,
        }
        serialized_len = len(json.dumps(item_payload, ensure_ascii=False))
        if issue_payloads and (running_chars + serialized_len) > max_prompt_chars:
            break
        issue_payloads.append(item_payload)
        running_chars += serialized_len

    if len(issue_payloads) <= 10:
        for item in issue_payloads:
            messages.append((str(item["issue_id"]), json.dumps(item, ensure_ascii=False)))
    else:
        batch_size = max(2, (len(issue_payloads) + 9) // 10)
        for batch_idx, start in enumerate(range(0, len(issue_payloads), batch_size), start=1):
            chunk = issue_payloads[start : start + batch_size]
            messages.append(
                (f"issues_batch_{batch_idx}", json.dumps({"items": chunk}, ensure_ascii=False))
            )

    return messages


def _priority_min(a: PriorityLevel, b: PriorityLevel) -> PriorityLevel:
    order = {PriorityLevel.BLOCKING: 0, PriorityLevel.IMPORTANT: 1, PriorityLevel.PREFERENCE: 2}
    return a if order[a] <= order[b] else b


def _normalize_ai_options(
    llm_options: list[DecisionDispositionOption],
    fallback_options: list[DecisionDispositionOption],
    *,
    allow_dev: bool,
) -> list[DecisionDispositionOption]:
    source = llm_options or fallback_options
    filtered: list[DecisionDispositionOption] = []
    for opt in source:
        if opt == "developer_proposes" and not allow_dev:
            continue
        if opt not in filtered:
            filtered.append(opt)
    if "client_specifies" not in filtered:
        filtered.insert(0, "client_specifies")
    for required_opt in ("decide_later", "not_required"):
        if required_opt in fallback_options and required_opt not in filtered:
            filtered.append(required_opt)
    return filtered


class ClarificationIntelligenceEngine:
    """Isolated boundary for Engine 3 (Clarification Intelligence)."""

    name = "clarification_intelligence"

    def __init__(
        self,
        provider: AIProviderManager | AIProvider,
        *,
        prompt_template: PromptTemplate | None = None,
    ) -> None:
        self._provider = provider
        self._prompt_template = prompt_template or CLARIFICATION_PROMPT_V2

    async def run(self, payload: ClarificationInput) -> ClarificationOutput:
        """Validate Engine 2 handoff, generate prioritized questions, and enforce guardrails."""
        if not isinstance(self._provider, AIProviderManager) and not hasattr(
            self._provider, "execute_structured"
        ):
            raise NotImplementedError(
                "ClarificationIntelligenceEngine requires an AIProviderManager instance."
            )

        handoff = payload.ambiguity_handoff
        if handoff is None:
            raise AppError(
                "Validated Engine 2 ambiguity analysis is required before clarification "
                "generation.",
                code="AMBIGUITY_ANALYSIS_REQUIRED",
                status_code=422,
            )

        if handoff.project_id != payload.project_id:
            raise AppError(
                "Ambiguity handoff does not belong to the requested project.",
                code="INVALID_AMBIGUITY_HANDOFF",
                status_code=422,
            )

        if handoff.is_stale:
            raise AppError(
                "Ambiguity analysis is stale because sources changed. "
                "Re-run extraction and ambiguity analysis before generating questions.",
                code="STALE_AMBIGUITY_INPUT",
                status_code=409,
            )

        # Infer excluded feature topics from confirmed exclusions so Engine 3 never asks for them
        excluded_topics = {t.lower() for t in payload.excluded_topics}
        for item in handoff.confirmed_context:
            if item.is_explicit_exclusion:
                lower_title = f"{item.title} {item.description}".lower()
                for key in ("loyalty", "auth", "tracking", "inventory", "reviews", "blockchain"):
                    if key in lower_title or (
                        key == "auth" and ("registration" in lower_title or "login" in lower_title)
                    ):
                        excluded_topics.add(key)

        deferred_set = set(payload.deferred_issue_ids)
        resolved_reqs = set(payload.already_resolved_req_ids)
        active_issues = [
            issue
            for issue in handoff.unresolved_issues
            if issue.issue_id not in deferred_set
            and issue.approval_state != ApprovalState.APPROVED
            and not (
                issue.related_requirement_ids
                and all(rid in resolved_reqs for rid in issue.related_requirement_ids)
            )
        ]

        now = datetime.now(UTC)
        if not active_issues:
            return ClarificationOutput(
                project_id=payload.project_id,
                project_category=handoff.project_category,
                analysis_run_id=handoff.analysis_id,
                extraction_run_id=handoff.extraction_run_id,
                generation_status="completed",
                source_fingerprint=handoff.source_fingerprint,
                source_revisions=dict(handoff.source_revisions),
                provider=AIProviderKind.MOCK,
                model="no-ai-call-needed",
                prompt_version=self._prompt_template.prompt_version,
                max_questions_limit=payload.max_questions,
                total_unresolved_issues=len(handoff.unresolved_issues),
                deferred_issue_ids=sorted(deferred_set),
                remaining_unresolved_issue_ids=[],
                questions=[],
                decisions=[],
                warnings=[],
                rejected_questions=[],
                created_at=now,
            )

        issues_by_id = {issue.issue_id: issue for issue in active_issues}
        messages = _format_handoff_for_clarification(
            handoff, active_issues, payload.max_questions
        )
        ai_request = self._prompt_template.build_request(
            messages,
            context_metadata={
                "project_id": payload.project_id,
                "project_category": handoff.project_category,
                "analysis_run_id": handoff.analysis_id,
                "issue_count": str(len(active_issues)),
            },
        )

        ai_result = await self._provider.execute_structured(
            ai_request, LLMClarificationResponse
        )

        drafts: list[CandidateClarificationDraft] = []
        rejected: list[str] = []
        warnings: list[str] = list(ai_result.data.warnings)
        covered_issue_ids: set[str] = set()

        # 1. Validate LLM-proposed questions and merge deterministic metadata safely
        for item in ai_result.data.questions:
            ok, reason = validate_proposed_question(
                question_text=item.question_text,
                related_issue_ids=item.related_issue_ids,
                issues_by_id=issues_by_id,
                excluded_topics=excluded_topics,
            )
            if not ok:
                if reason:
                    rejected.append(reason)
                continue

            valid_issue_ids = list(
                dict.fromkeys(iid for iid in item.related_issue_ids if iid in issues_by_id)
            )
            primary_issue = issues_by_id[valid_issue_ids[0]]
            synth = synthesize_question_for_issue(primary_issue)

            rel_reqs: list[str] = []
            rel_sources: list[str] = []
            rel_ev: list[str] = []
            for iid in valid_issue_ids:
                iss = issues_by_id[iid]
                rel_reqs.extend(iss.related_requirement_ids)
                rel_sources.extend(iss.source_ids)
                rel_ev.extend(iss.evidence_ids)
                covered_issue_ids.add(iid)

            allow_dev = synth["developer_can_recommend"] and item.developer_can_recommend
            effective_priority = _priority_min(synth["priority"], item.priority)
            options = _normalize_ai_options(
                item.suggested_ownership_options,
                synth["decision_ownership_options"],
                allow_dev=allow_dev,
            )

            drafts.append(
                CandidateClarificationDraft(
                    topic_key=synth["topic_key"],
                    question_text=item.question_text.strip(),
                    reason=item.reason.strip() or synth["reason"],
                    priority=effective_priority,
                    priority_reason=synth["priority_reason"] or primary_issue.priority_reason,
                    question_type=synth["question_type"],
                    question_group=item.question_group,
                    related_issue_ids=valid_issue_ids,
                    related_requirement_ids=list(dict.fromkeys(rel_reqs)),
                    source_ids=list(dict.fromkeys(rel_sources)),
                    evidence_ids=list(dict.fromkeys(rel_ev)),
                    developer_can_recommend=allow_dev,
                    decision_ownership_options=options,
                )
            )

        # 2. Deterministically fill any active unresolved issue omitted by the model
        for issue in active_issues:
            if issue.issue_id in covered_issue_ids:
                continue
            # Avoid noisy extra items for unverified notes whose requirement is covered
            if issue.issue_category == "unverified_meeting_note" and any(
                rid in covered_req
                for rid in issue.related_requirement_ids
                for d in drafts
                for covered_req in [d.related_requirement_ids]
            ):
                continue

            synth = synthesize_question_for_issue(issue)
            drafts.append(
                CandidateClarificationDraft(
                    topic_key=synth["topic_key"],
                    question_text=synth["question_text"],
                    reason=synth["reason"],
                    priority=synth["priority"],
                    priority_reason=synth["priority_reason"],
                    question_type=synth["question_type"],
                    question_group=synth["question_group"],
                    related_issue_ids=[issue.issue_id],
                    related_requirement_ids=list(issue.related_requirement_ids),
                    source_ids=list(issue.source_ids),
                    evidence_ids=list(issue.evidence_ids),
                    developer_can_recommend=synth["developer_can_recommend"],
                    decision_ownership_options=synth["decision_ownership_options"],
                )
            )

        deduped_drafts, dedup_notes = deduplicate_question_drafts(drafts)
        if dedup_notes:
            warnings.extend(dedup_notes)

        ordered_drafts = sort_clarification_drafts(deduped_drafts)
        selected_drafts, overflow_issue_ids, limit_warnings = limit_clarification_drafts(
            ordered_drafts, max_questions=payload.max_questions
        )
        warnings.extend(limit_warnings)

        questions: list[ClarificationQuestion] = []
        decisions: list[DecisionRecord] = []

        for idx, draft in enumerate(selected_drafts, start=1):
            qid = f"QUE-{idx:03d}"
            primary_req = draft.related_requirement_ids[0]
            ans_type = (
                AnswerType.MULTIPLE_CHOICE
                if draft.developer_can_recommend
                else AnswerType.FREE_TEXT
            )
            questions.append(
                ClarificationQuestion(
                    question_id=qid,
                    project_id=payload.project_id,
                    analysis_run_id=handoff.analysis_id,
                    related_requirement_id=primary_req,
                    related_requirement_ids=draft.related_requirement_ids,
                    related_issue_ids=draft.related_issue_ids,
                    source_ids=draft.source_ids,
                    evidence_ids=draft.evidence_ids,
                    question_text=draft.question_text,
                    original_question_text=draft.question_text,
                    reason=draft.reason,
                    priority=draft.priority,
                    priority_reason=draft.priority_reason,
                    question_type=draft.question_type,
                    question_group=draft.question_group,
                    answer_type=ans_type,
                    decision_ownership_options=list(draft.decision_ownership_options),
                    status=QuestionStatus.PENDING,
                    review_status=ReviewStatus.PENDING_REVIEW,
                    ready_to_share=False,
                    decision_owner=DecisionOwner.UNASSIGNED,
                    developer_can_recommend=draft.developer_can_recommend,
                    approval_state=ApprovalState.NOT_APPROVED,
                    client_confirmation=ClientConfirmationState.UNVERIFIED,
                    created_at=now,
                    updated_at=now,
                )
            )
            decisions.append(
                DecisionRecord(
                    decision_id=f"DEC-{idx:03d}",
                    project_id=payload.project_id,
                    related_question_id=qid,
                    requirement_id=primary_req,
                    decision_owner=DecisionOwner.UNASSIGNED,
                    decision_status="unresolved",
                    proposed_solution=None,
                    approval_state=ApprovalState.NOT_APPROVED,
                    origin_of_decision=EvidenceOrigin.AI_PROPOSED,
                    review_status=ReviewStatus.PENDING_REVIEW,
                    client_confirmation=ClientConfirmationState.UNVERIFIED,
                    created_at=now,
                    updated_at=now,
                )
            )

        status_val: Literal["completed", "completed_with_warnings", "stale"] = (
            "completed_with_warnings" if warnings or rejected else "completed"
        )

        return ClarificationOutput(
            project_id=payload.project_id,
            project_category=handoff.project_category,
            analysis_run_id=handoff.analysis_id,
            extraction_run_id=handoff.extraction_run_id,
            generation_status=status_val,
            source_fingerprint=handoff.source_fingerprint,
            source_revisions=dict(handoff.source_revisions),
            provider=ai_result.provider,
            model=ai_result.model,
            prompt_version=ai_result.prompt_version,
            fallback_used=ai_result.fallback_used,
            retry_count=ai_result.retry_count,
            max_questions_limit=payload.max_questions,
            total_unresolved_issues=len(handoff.unresolved_issues),
            deferred_issue_ids=sorted(deferred_set),
            remaining_unresolved_issue_ids=overflow_issue_ids,
            questions=questions,
            decisions=decisions,
            warnings=list(dict.fromkeys(warnings)),
            rejected_questions=rejected,
            created_at=now,
        )
