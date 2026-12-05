"""Unit tests for Prompt 13 answer interpretation, guards, schemas, and 30-case eval."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.core.exceptions import AppError
from app.engines.clarification import ClarificationInput, ClarificationIntelligenceEngine
from app.engines.reconciliation import ReconciliationEngine, ReconciliationInput
from app.prompts.clarification import CLARIFICATION_PROMPT_V1, CLARIFICATION_PROMPT_V2
from app.providers import AIProviderKind, AIProviderManager, MockProvider
from app.providers.structured_output import (
    to_gemini_response_schema,
    to_groq_strict_json_schema,
)
from app.schemas.enums import ApprovalState, PriorityLevel
from app.schemas.reconciliation import (
    LLMReconciliationResponse,
    ReconciliationProposal,
    WorkingDraftRequirement,
)
from fixtures.clarification_dataset import build_clarification_evaluation_dataset
from fixtures.reconciliation_dataset import (
    RECONCILIATION_DATASET_VERSION,
    build_clarification_run_for_case,
    build_reconciliation_evaluation_dataset,
)
from fixtures.reconciliation_eval import evaluate_reconciliation_dataset


def test_reconciliation_schemas_compile_for_gemini_and_groq_and_block_auto_approval() -> None:
    assert to_gemini_response_schema(LLMReconciliationResponse)["type"] == "OBJECT"
    assert to_groq_strict_json_schema(LLMReconciliationResponse)["additionalProperties"] is False

    now = datetime.now(UTC)
    with pytest.raises(ValidationError):
        ReconciliationProposal(
            proposal_id="PROP-BAD",
            reconciliation_run_id="rec_1",
            project_id="P-1",
            response_id="RES-1",
            question_id="QUE-1",
            related_requirement_ids=["REQ-1"],
            change_type="clarify_requirement",
            current_value="Old",
            proposed_value="New",
            reason="Test",
            source_fingerprint="fp",
            approval_state=ApprovalState.APPROVED,
            created_at=now,
            updated_at=now,
        )

    with pytest.raises(ValidationError):
        WorkingDraftRequirement(
            requirement_id="REQ-1",
            project_id="P-1",
            title="Online payments",
            original_description="Pay",
            draft_description="Pay with Stripe",
            classification="confirmed",
            approval_state=ApprovalState.APPROVED,
            updated_at=now,
        )


def test_reconciliation_engine_rejects_stale_and_cross_project_inputs() -> None:
    cases = build_reconciliation_evaluation_dataset()
    c0 = cases[0]
    mock = MockProvider(fixtures={"clarification_reconciliation": c0.llm_fixture})
    mgr = AIProviderManager(
        providers={AIProviderKind.MOCK: mock},
        primary_provider=AIProviderKind.MOCK,
        mock_mode=True,
    )
    engine = ReconciliationEngine(mgr)

    stale_run = build_clarification_run_for_case(c0).model_copy(update={"is_stale": True})
    cross_resp = c0.responses[0].model_copy(update={"project_id": "OTHER-PROJ"})

    async def verify() -> None:
        with pytest.raises(AppError) as stale_exc:
            await engine.run(
                ReconciliationInput(
                    project_id="PROJ-REC",
                    clarification_run=stale_run,
                    target_question=c0.question,
                    target_responses=c0.responses,
                    assessments=c0.assessments,
                )
            )
        assert stale_exc.value.code == "STALE_CLARIFICATIONS"

        with pytest.raises(AppError) as cross_exc:
            await engine.run(
                ReconciliationInput(
                    project_id="PROJ-REC",
                    clarification_run=build_clarification_run_for_case(c0),
                    target_question=c0.question,
                    target_responses=[cross_resp],
                    assessments=c0.assessments,
                )
            )
        assert cross_exc.value.code == "CROSS_PROJECT_RESPONSE_FORBIDDEN"

    asyncio.run(verify())


def test_clarification_v1_vs_v2_and_already_resolved_req_avoidance() -> None:
    bench = next(c for c in build_clarification_evaluation_dataset() if c.case_id == "CLR-24")

    async def verify() -> None:
        for tpl in (CLARIFICATION_PROMPT_V1, CLARIFICATION_PROMPT_V2):
            mock = MockProvider(fixtures={"clarification_generation": bench.llm_fixture})
            mgr = AIProviderManager(
                providers={AIProviderKind.MOCK: mock},
                primary_provider=AIProviderKind.MOCK,
                mock_mode=True,
            )
            out = await ClarificationIntelligenceEngine(mgr, prompt_template=tpl).run(
                ClarificationInput(
                    project_id=bench.handoff.project_id,
                    ambiguity_handoff=bench.handoff,
                    already_resolved_req_ids=["REQ-MOD"],
                )
            )
            assert out.prompt_version == tpl.prompt_version
            assert out.questions[0].priority == PriorityLevel.BLOCKING
            assert all("REQ-MOD" not in q.related_requirement_ids for q in out.questions)

    asyncio.run(verify())


def test_reconciliation_evaluation_harness_30_cases() -> None:
    report = asyncio.run(evaluate_reconciliation_dataset())
    assert report.dataset_version == RECONCILIATION_DATASET_VERSION
    assert report.total_cases == 30
    assert report.holdout_cases == 5
    assert report.answer_completeness_accuracy == 1.0
    assert report.answer_mapping_accuracy == 1.0
    assert report.reconciliation_precision == 1.0
    assert report.unsupported_update_rate == 0.0
    assert report.unresolved_issue_recall == 1.0
    assert report.conflict_detection_accuracy == 1.0
    assert report.approval_safeguard_violations == 0
    assert report.schema_validity == 1.0
    assert report.rejected_hallucinations_caught >= 3
    assert report.failure_categories == {}
