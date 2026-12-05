"""Unit tests for Engine 2 ambiguity rules, checklists, conflicts, priorities, and evaluation."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.core.exceptions import AppError
from app.engines.ambiguity import AmbiguityDetectionEngine, AmbiguityInput
from app.engines.ambiguity_priority import normalize_missing_priority_and_ownership
from app.engines.ambiguity_rules import evaluate_contextual_ambiguity
from app.providers import AIProviderKind, AIProviderManager, MockProvider
from app.schemas.ambiguity import MissingDecisionIssue, RequirementAssessment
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
from app.schemas.evidence import EvidenceRecord
from app.schemas.extraction import (
    Engine1SnapshotMetadata,
    Engine1SourceSnapshot,
    Engine2HandoffCandidate,
    Engine2HandoffPayload,
    ExtractionCategory,
    ExtractionEvidenceItem,
    StatedActor,
)
from fixtures.ambiguity_dataset import AMBIGUITY_DATASET_VERSION, build_ambiguity_evaluation_dataset
from fixtures.ambiguity_eval import evaluate_ambiguity_dataset

TS = datetime(2026, 12, 5, 14, 0, 0, tzinfo=UTC)


def _cand(
    cid: str,
    title: str,
    desc: str,
    quote: str,
    cat: ExtractionCategory = ExtractionCategory.FUNCTIONAL,
    scope: ScopeType = ScopeType.POSITIVE_REQUIREMENT,
    actor: StatedActor = StatedActor.DEVELOPER,
    sid: str = "SRC-1",
    stype: SourceType = SourceType.WRITTEN_MESSAGE,
) -> Engine2HandoffCandidate:
    origin = (
        EvidenceOrigin.FREELANCER_MEETING_NOTES
        if stype == SourceType.PHONE_CALL_NOTES
        else EvidenceOrigin.CLIENT_DIRECT
    )
    return Engine2HandoffCandidate(
        candidate_id=cid,
        project_id="P-1",
        title=title,
        description=desc,
        extraction_category=cat,
        scope_type=scope,
        stated_actor=actor,
        review_status=ReviewStatus.PENDING_REVIEW,
        approval_state=ApprovalState.NOT_APPROVED,
        validation_outcome="valid",
        needs_human_review=False,
        has_valid_evidence=True,
        is_tentative=scope == ScopeType.TENTATIVE_IDEA,
        is_explicit_exclusion=scope == ScopeType.EXPLICIT_EXCLUSION,
        is_potential_conflict=False,
        is_possible_duplicate=False,
        source_ids=[sid],
        source_origins=[origin],
        evidence=[
            ExtractionEvidenceItem(
                evidence=EvidenceRecord(
                    evidence_id=f"EVD-{cid}",
                    requirement_id=cid,
                    source_id=sid,
                    quoted_text=quote,
                    verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
                ),
                source_type=stype,
                evidence_origin=origin,
                client_confirmation=ClientConfirmationState.UNVERIFIED,
            )
        ],
    )


def _handoff(cands: list[Engine2HandoffCandidate], *, stale: bool = False) -> Engine2HandoffPayload:
    return Engine2HandoffPayload(
        project_id="P-1",
        snapshot=Engine1SnapshotMetadata(
            run_id="ext_1",
            project_id="P-1",
            source_fingerprint="fp_1",
            source_revisions={"SRC-1": 1},
            is_stale=stale,
            provider=AIProviderKind.MOCK,
            model="mock-v1",
            prompt_version="extract-v2",
            created_at=TS,
        ),
        sources=[
            Engine1SourceSnapshot(
                source_id="SRC-1",
                source_type=SourceType.WRITTEN_MESSAGE,
                evidence_origin=EvidenceOrigin.CLIENT_DIRECT,
                client_confirmation=ClientConfirmationState.UNVERIFIED,
                entered_by="freelancer",
                revision=1,
                created_at=TS,
            )
        ],
        candidates=cands,
    )


def test_contextual_vague_word_rules_distinguish_measurable_vs_subjective() -> None:
    measurable = _cand(
        "REQ-1",
        "Page load speed",
        "The website should load fast, within two seconds.",
        "load within two seconds",
        cat=ExtractionCategory.NON_FUNCTIONAL,
    )
    subjective = _cand(
        "REQ-2",
        "Fast site performance",
        "The website should load fast.",
        "load fast",
        cat=ExtractionCategory.NON_FUNCTIONAL,
    )
    modern = _cand(
        "REQ-3",
        "Modern visual look",
        "Make the design modern and premium.",
        "modern and premium",
        cat=ExtractionCategory.NON_FUNCTIONAL,
    )

    sig_meas = evaluate_contextual_ambiguity(measurable)
    sig_subj = evaluate_contextual_ambiguity(subjective)
    sig_mod = evaluate_contextual_ambiguity(modern)

    assert sig_meas.force_classification is None
    assert sig_subj.force_classification == RequirementClassification.UNCLEAR
    assert "fast" in sig_subj.vague_terms
    assert sig_mod.force_classification == RequirementClassification.UNCLEAR
    assert "modern" in sig_mod.vague_terms


def test_schema_invariants_prevent_auto_approval_and_fake_missing_evidence() -> None:
    with pytest.raises(ValidationError):
        RequirementAssessment(
            requirement_id="REQ-1",
            project_id="P-1",
            title="Online payments",
            description="Pay online",
            extraction_category=ExtractionCategory.FUNCTIONAL,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            stated_actor=StatedActor.DEVELOPER,
            classification=RequirementClassification.CONFIRMED,
            reason="Explicit",
            approval_state=ApprovalState.APPROVED,
        )

    with pytest.raises(ValidationError):
        MissingDecisionIssue(
            issue_id="ISS-1",
            project_id="P-1",
            title="Payment provider selection",
            reason="Provider missing",
            category_topic="payment_provider",
            related_requirement_ids=["REQ-1"],
            evidence_ids=["EVD-FAKE"],
            priority_reason="Important choice",
        )


def test_non_delegatable_decision_ownership_never_assigned_to_developer() -> None:
    pri, reason, owner, dev_rec, approach = normalize_missing_priority_and_ownership(
        title="Target launch deadline confirmation",
        reason="Delivery date budget needs agreement.",
        requested_priority=PriorityLevel.IMPORTANT,
        requested_owner=DecisionOwner.DEVELOPER_PROPOSES,
        developer_can_recommend=True,
    )
    assert pri == PriorityLevel.IMPORTANT
    assert "implementation planning" in reason.lower()
    assert owner == DecisionOwner.CLIENT_DECIDES
    assert dev_rec is False
    assert approach == "client_must_choose"


def test_engine2_rejects_stale_and_empty_handoff() -> None:
    mock = MockProvider(
        scenario="success",
        fixtures={
            "ambiguity_detection": {
                "assessments": [],
                "missing_decisions": [],
                "conflicts": [],
                "warnings": [],
            }
        },
    )
    mgr = AIProviderManager(
        providers={AIProviderKind.MOCK: mock}, primary_provider=AIProviderKind.MOCK, mock_mode=True
    )
    engine = AmbiguityDetectionEngine(mgr)

    with pytest.raises(AppError) as stale_exc:
        asyncio.run(
            engine.run(
                AmbiguityInput(
                    project_id="P-1",
                    extraction_handoff=_handoff([], stale=True),
                )
            )
        )
    assert stale_exc.value.status_code == 409
    assert stale_exc.value.code == "STALE_EXTRACTION_INPUT"

    with pytest.raises(AppError) as empty_exc:
        asyncio.run(
            engine.run(
                AmbiguityInput(
                    project_id="P-1",
                    extraction_handoff=_handoff([], stale=False),
                )
            )
        )
    assert empty_exc.value.status_code == 422
    assert empty_exc.value.code == "EMPTY_EXTRACTION_CANDIDATES"


def test_35_case_ambiguity_evaluation_dataset_and_quality_metrics() -> None:
    dataset = build_ambiguity_evaluation_dataset()
    assert len(dataset) == 35
    assert AMBIGUITY_DATASET_VERSION == "ambiguity-eval-v2"

    v2_report = asyncio.run(evaluate_ambiguity_dataset(use_v1_prompt=False))
    v1_report = asyncio.run(evaluate_ambiguity_dataset(use_v1_prompt=True))

    assert v2_report.prompt_version == "ambiguity-v2"
    assert v1_report.prompt_version == "ambiguity-v1"
    assert v2_report.total_cases == 35
    assert v2_report.schema_validity == 1.0
    assert v2_report.classification_accuracy == 1.0
    assert v2_report.macro_f1 == 1.0
    assert v2_report.missing_decision_precision == 1.0
    assert v2_report.missing_decision_recall == 1.0
    assert v2_report.irrelevant_missing_issue_rate == 0.0
    assert v2_report.duplicate_missing_issue_rate == 0.0
    assert v2_report.false_positive_rate == 0.0
    assert v2_report.conflict_precision == 1.0
    assert v2_report.conflict_recall == 1.0
    assert v2_report.priority_agreement == 1.0
    assert v2_report.explanation_quality_rate == 1.0
    assert v2_report.rejected_hallucinations_caught == 6
    assert v2_report.failure_categories == {}


def test_simple_three_page_portfolio_and_phase_guards_and_engine3_handoff() -> None:
    from app.engines.clarification import ClarificationInput, ClarificationIntelligenceEngine
    from app.schemas import Engine3HandoffPayload, build_engine3_handoff
    from tests.test_boundaries import DummyProvider

    # 1. Simple 3-page portfolio keeps structural scope Confirmed
    simple_c = _cand(
        "REQ-1",
        "Simple three-page portfolio website",
        "I want a simple three-page portfolio website.",
        "simple three-page portfolio website",
        cat=ExtractionCategory.PROJECT_OBJECTIVE,
    )
    sig_simple = evaluate_contextual_ambiguity(simple_c)
    assert sig_simple.force_classification is None
    assert "style preference" in sig_simple.notes[0].lower()

    # 2. Responsive on mobile devices stays clear structural scope
    resp_c = _cand(
        "REQ-2",
        "Responsive website layout",
        "The website should be responsive on mobile devices.",
        "responsive on mobile devices",
        cat=ExtractionCategory.NON_FUNCTIONAL,
    )
    assert evaluate_contextual_ambiguity(resp_c).force_classification is None

    # 3. Validate Engine 3 handoff contract from AMB-24 (Section 30 full scenario)
    amb24 = next(c for c in build_ambiguity_evaluation_dataset() if c.case_id == "AMB-24")
    mock = MockProvider(
        scenario="success",
        fixtures={"ambiguity_detection": amb24.mock_ai_response},
    )
    mgr = AIProviderManager(
        providers={AIProviderKind.MOCK: mock},
        primary_provider=AIProviderKind.MOCK,
        mock_mode=True,
    )
    result = asyncio.run(
        AmbiguityDetectionEngine(mgr).run(
            AmbiguityInput(
                project_id=amb24.project_id,
                project_category=amb24.project_category,
                extraction_handoff=amb24.handoff,
            )
        )
    ).to_analysis_result()

    handoff = build_engine3_handoff(result)
    assert isinstance(handoff, Engine3HandoffPayload)
    assert handoff.handoff_version == "engine3-handoff-v1"
    missing_handoff = [
        i for i in handoff.unresolved_issues if i.issue_category == "missing_decision"
    ]
    assert len(missing_handoff) == 1
    assert missing_handoff[0].evidence_ids == []
    assert any(i.issue_category == "contradiction" for i in handoff.unresolved_issues)
    assert all(i.approval_state == ApprovalState.NOT_APPROVED for i in handoff.unresolved_issues)

    # 4. ClarificationInput accepts Engine3HandoffPayload while Engine 3 stays unimplemented
    clar_input = ClarificationInput(project_id=amb24.project_id, ambiguity_handoff=handoff)
    assert clar_input.ambiguity_handoff is not None
    with pytest.raises(NotImplementedError):
        asyncio.run(ClarificationIntelligenceEngine(DummyProvider()).run(clar_input))  # type: ignore[arg-type]
