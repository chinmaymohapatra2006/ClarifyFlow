"""Comprehensive unit tests for Engine 3 rules, dedup, prioritization, ownership, and eval."""

from __future__ import annotations

import asyncio

import pytest

from app.core.exceptions import AppError
from app.engines.clarification import ClarificationInput, ClarificationIntelligenceEngine
from app.engines.clarification_dedup import (
    CandidateClarificationDraft,
    deduplicate_question_drafts,
)
from app.engines.clarification_ownership import apply_question_update, record_question_response
from app.engines.clarification_priority import limit_clarification_drafts, sort_clarification_drafts
from app.providers import AIProviderKind, AIProviderManager, MockProvider
from app.schemas.ambiguity import Engine3HandoffPayload, Engine3UnresolvedIssue
from app.schemas.clarification import (
    ClarificationQuestion,
    ClarificationQuestionUpdateRequest,
    ClarificationResponseCreateRequest,
)
from app.schemas.decision import DecisionRecord
from app.schemas.enums import (
    ApprovalState,
    ClientConfirmationState,
    DecisionOwner,
    PriorityLevel,
    QuestionStatus,
    QuestionType,
    RequirementClassification,
    SourceType,
)
from fixtures.clarification_eval import evaluate_clarification_dataset


def _make_handoff(
    issues: list[Engine3UnresolvedIssue], *, is_stale: bool = False
) -> Engine3HandoffPayload:
    return Engine3HandoffPayload(
        project_id="proj-e3",
        project_category="website_development",
        analysis_id="amb-001",
        extraction_run_id="ext-001",
        source_fingerprint="fp-1",
        source_revisions={"SRC-1": 1},
        is_stale=is_stale,
        unresolved_issues=issues,
        confirmed_context=[],
    )


def _issue(
    iid: str,
    title: str,
    explanation: str,
    *,
    category: str = "unclear_requirement",
    priority: PriorityLevel = PriorityLevel.IMPORTANT,
    req_id: str = "REQ-1",
    approach: str = "client_must_choose",
) -> Engine3UnresolvedIssue:
    return Engine3UnresolvedIssue(
        issue_id=iid,
        project_id="proj-e3",
        analysis_run_id="amb-001",
        issue_category=category,  # type: ignore[arg-type]
        classification_context=(
            RequirementClassification.MISSING
            if category == "missing_decision"
            else RequirementClassification.UNCLEAR
        ),
        title=title,
        explanation=explanation,
        priority=priority,
        priority_reason=f"{priority} rationale",
        related_requirement_ids=[req_id],
        source_ids=["SRC-1"],
        evidence_ids=[] if category == "missing_decision" else ["EVD-1"],
        recommended_clarification_approach=approach,  # type: ignore[arg-type]
        can_defer=category != "contradiction",
        can_exclude=category in {"contradiction", "tentative_scope"},
    )


def _mock_engine(fixture: dict) -> ClarificationIntelligenceEngine:
    mock = MockProvider(fixtures={"clarification_generation": fixture})
    mgr = AIProviderManager(
        providers={AIProviderKind.MOCK: mock},
        primary_provider=AIProviderKind.MOCK,
        mock_mode=True,
        base_backoff_seconds=0.0,
    )
    return ClarificationIntelligenceEngine(mgr)


def test_engine3_rejects_missing_mismatched_and_stale_handoff() -> None:
    engine = _mock_engine({"questions": [], "warnings": []})

    async def verify() -> None:
        with pytest.raises(AppError) as no_handoff:
            await engine.run(ClarificationInput(project_id="proj-e3"))
        assert no_handoff.value.code == "AMBIGUITY_ANALYSIS_REQUIRED"

        with pytest.raises(AppError) as mismatch:
            await engine.run(
                ClarificationInput(
                    project_id="other-proj",
                    ambiguity_handoff=_make_handoff([]),
                )
            )
        assert mismatch.value.code == "INVALID_AMBIGUITY_HANDOFF"

        with pytest.raises(AppError) as stale:
            await engine.run(
                ClarificationInput(
                    project_id="proj-e3",
                    ambiguity_handoff=_make_handoff([], is_stale=True),
                )
            )
        assert stale.value.code == "STALE_AMBIGUITY_INPUT"

    asyncio.run(verify())


def test_dedup_merges_equivalent_paraphrases_but_keeps_fees_distinct() -> None:
    d1 = CandidateClarificationDraft(
        topic_key="payment_provider",
        question_text="Which payment gateway should be used?",
        reason="Gateway unset.",
        priority=PriorityLevel.IMPORTANT,
        priority_reason="Important choice",
        question_type=QuestionType.MISSING_INFORMATION,
        question_group="integrations",
        related_issue_ids=["ISS-1"],
        related_requirement_ids=["REQ-1"],
        source_ids=["SRC-1"],
        evidence_ids=[],
        developer_can_recommend=True,
        decision_ownership_options=["client_specifies", "developer_proposes"],
    )
    d2 = CandidateClarificationDraft(
        topic_key="payment_provider",
        question_text="Has the client selected a payment service?",
        reason="Provider unset.",
        priority=PriorityLevel.BLOCKING,
        priority_reason="Blocking choice",
        question_type=QuestionType.MISSING_INFORMATION,
        question_group="integrations",
        related_issue_ids=["ISS-2"],
        related_requirement_ids=["REQ-2"],
        source_ids=["SRC-2"],
        evidence_ids=[],
        developer_can_recommend=True,
        decision_ownership_options=["client_specifies", "developer_proposes"],
    )
    d_fees = CandidateClarificationDraft(
        topic_key="payment_fees",
        question_text="Who will cover payment gateway transaction charges?",
        reason="Fees unset.",
        priority=PriorityLevel.IMPORTANT,
        priority_reason="Financial responsibility",
        question_type=QuestionType.MISSING_INFORMATION,
        question_group="project_scope",
        related_issue_ids=["ISS-3"],
        related_requirement_ids=["REQ-1"],
        source_ids=["SRC-1"],
        evidence_ids=[],
        developer_can_recommend=False,
        decision_ownership_options=["client_specifies", "decide_later"],
    )

    merged, notes = deduplicate_question_drafts([d1, d2, d_fees])
    assert len(merged) == 2
    assert len(notes) == 1
    gw = next(item for item in merged if item.topic_key == "payment_provider")
    assert set(gw.related_issue_ids) == {"ISS-1", "ISS-2"}
    assert gw.priority == PriorityLevel.BLOCKING
    assert any(item.topic_key == "payment_fees" for item in merged)


def test_priority_sorting_and_cap_never_hide_blocking_questions() -> None:
    pref = CandidateClarificationDraft(
        topic_key="design_preferences",
        question_text="Any reference sites?",
        reason="Design",
        priority=PriorityLevel.PREFERENCE,
        priority_reason="Pref",
        question_type=QuestionType.AMBIGUITY_RESOLUTION,
        question_group="design_preferences",
        related_issue_ids=["ISS-PREF"],
        related_requirement_ids=["REQ-3"],
        source_ids=["SRC-1"],
        evidence_ids=[],
        developer_can_recommend=True,
        decision_ownership_options=["client_specifies"],
    )
    blk1 = CandidateClarificationDraft(
        topic_key="page_count_conflict",
        question_text="Five or six pages?",
        reason="Pages",
        priority=PriorityLevel.BLOCKING,
        priority_reason="Blk1",
        question_type=QuestionType.CONFLICT_RESOLUTION,
        question_group="conflicting_requirements",
        related_issue_ids=["CONF-1"],
        related_requirement_ids=["REQ-1"],
        source_ids=["SRC-1"],
        evidence_ids=["EVD-1"],
        developer_can_recommend=False,
        decision_ownership_options=["client_specifies"],
    )
    blk2 = CandidateClarificationDraft(
        topic_key="payment_conflict",
        question_text="Payments needed or not?",
        reason="Pay",
        priority=PriorityLevel.BLOCKING,
        priority_reason="Blk2",
        question_type=QuestionType.CONFLICT_RESOLUTION,
        question_group="conflicting_requirements",
        related_issue_ids=["CONF-2"],
        related_requirement_ids=["REQ-2"],
        source_ids=["SRC-1"],
        evidence_ids=["EVD-2"],
        developer_can_recommend=False,
        decision_ownership_options=["client_specifies"],
    )

    ordered = sort_clarification_drafts([pref, blk2, blk1])
    assert [d.priority for d in ordered] == [
        PriorityLevel.BLOCKING,
        PriorityLevel.BLOCKING,
        PriorityLevel.PREFERENCE,
    ]
    selected, overflow, warns = limit_clarification_drafts(ordered, max_questions=1)
    assert len(selected) == 2
    assert overflow == ["ISS-PREF"]
    assert any("blocking" in w.lower() for w in warns)


def test_ownership_transitions_preserve_approval_and_provenance_boundaries() -> None:
    q = ClarificationQuestion(
        question_id="QUE-001",
        project_id="proj-e3",
        related_requirement_id="REQ-1",
        question_text="Do you have a preferred payment gateway?",
        reason="Unset provider.",
        priority=PriorityLevel.IMPORTANT,
        decision_ownership_options=[
            "client_specifies",
            "developer_proposes",
            "decide_later",
            "not_required",
        ],
        developer_can_recommend=True,
    )
    d = DecisionRecord(
        decision_id="DEC-001",
        project_id="proj-e3",
        related_question_id="QUE-001",
        requirement_id="REQ-1",
        decision_owner=DecisionOwner.UNASSIGNED,
        approval_state=ApprovalState.NOT_APPROVED,
    )

    # 1. Developer proposes -> awaiting_approval, NEVER approved
    q_dev, d_dev = apply_question_update(
        question=q,
        decision=d,
        payload=ClarificationQuestionUpdateRequest(
            decision_option="developer_proposes",
            proposal_text="Recommend Stripe Checkout for client approval.",
        ),
        actor_user_id="freelancer-1",
    )
    assert q_dev.decision_owner == DecisionOwner.DEVELOPER_PROPOSES
    assert q_dev.approval_state == ApprovalState.AWAITING_APPROVAL
    assert d_dev.decision_status == "awaiting_approval"

    # 2. Decide later -> deferred, status deferred, NOT approved
    q_def, d_def = apply_question_update(
        question=q_dev,
        decision=d_dev,
        payload=ClarificationQuestionUpdateRequest(decision_option="decide_later"),
        actor_user_id="freelancer-1",
    )
    assert q_def.status == QuestionStatus.DEFERRED
    assert q_def.decision_owner == DecisionOwner.DECISION_DEFERRED
    assert q_def.approval_state == ApprovalState.NOT_APPROVED
    assert d_def.decision_status == "deferred"

    # 3. Not required + freelancer answer preserves unverified provenance
    resp, q_nr, d_nr = record_question_response(
        question=q_def,
        decision=d_def,
        payload=ClarificationResponseCreateRequest(
            decision_option="not_required",
            response_text="The client said online payments are not needed in MVP.",
            response_source_type=SourceType.PHONE_CALL_NOTES,
            provided_by_client_directly=False,
        ),
        actor_user_id="freelancer-1",
    )
    assert resp.client_confirmation == ClientConfirmationState.UNVERIFIED
    assert resp.approval_state == ApprovalState.NOT_APPROVED
    assert q_nr.status == QuestionStatus.NOT_REQUIRED
    assert d_nr.decision_status == "exclusion_proposed"
    assert d_nr.approval_state == ApprovalState.AWAITING_APPROVAL


def test_non_delegatable_question_blocks_developer_proposes_option() -> None:
    q = ClarificationQuestion(
        question_id="QUE-002",
        project_id="proj-e3",
        related_requirement_id="REQ-2",
        question_text="What completion date are you aiming for?",
        reason="ASAP timeline.",
        priority=PriorityLevel.IMPORTANT,
        decision_ownership_options=["client_specifies", "decide_later"],
        developer_can_recommend=False,
    )
    d = DecisionRecord(
        decision_id="DEC-002",
        project_id="proj-e3",
        related_question_id="QUE-002",
        requirement_id="REQ-2",
        decision_owner=DecisionOwner.UNASSIGNED,
        approval_state=ApprovalState.NOT_APPROVED,
    )

    with pytest.raises(AppError) as disallowed:
        apply_question_update(
            question=q,
            decision=d,
            payload=ClarificationQuestionUpdateRequest(decision_option="developer_proposes"),
            actor_user_id="freelancer-1",
        )
    assert disallowed.value.code == "DECISION_OPTION_NOT_ALLOWED"


def test_clarification_evaluation_harness_24_cases() -> None:
    report = asyncio.run(evaluate_clarification_dataset())
    assert report.dataset_version == "clarification-eval-v1"
    assert report.total_cases == 24
    assert report.schema_validity == 1.0
    assert report.question_relevance == 1.0
    assert report.issue_coverage == 1.0
    assert report.duplicate_question_rate == 0.0
    assert report.priority_agreement == 1.0
    assert report.question_clarity_rate == 1.0
    assert report.unsupported_question_rate == 0.0
    assert report.decision_ownership_correctness == 1.0
    assert report.rejected_hallucinations_caught >= 5
    assert report.failure_categories == {}
