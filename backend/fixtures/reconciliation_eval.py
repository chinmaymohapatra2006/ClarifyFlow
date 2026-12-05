"""Repeatable Engine 3 answer interpretation and reconciliation evaluation harness."""

from __future__ import annotations

import asyncio
import json

from pydantic import BaseModel, Field

from app.engines.reconciliation import ReconciliationEngine, ReconciliationInput
from app.prompts.clarification import CLARIFICATION_RECONCILIATION_PROMPT_V1
from app.providers import AIProviderKind, AIProviderManager, MockProvider
from app.schemas.enums import ApprovalState, ClientConfirmationState
from fixtures.reconciliation_dataset import (
    RECONCILIATION_DATASET_VERSION,
    build_clarification_run_for_case,
    build_reconciliation_evaluation_dataset,
)


class ReconciliationQualityReport(BaseModel):
    """Measured accuracy, mapping, conflict, and approval safeguard metrics (Section 44)."""

    provider: str
    model: str
    prompt_version: str
    dataset_version: str
    total_cases: int
    holdout_cases: int
    answer_completeness_accuracy: float
    answer_mapping_accuracy: float
    reconciliation_precision: float
    unsupported_update_rate: float
    unresolved_issue_recall: float
    conflict_detection_accuracy: float
    approval_safeguard_violations: int
    schema_validity: float
    rejected_hallucinations_caught: int
    failure_categories: dict[str, int] = Field(default_factory=dict)
    case_failures: list[str] = Field(default_factory=list)


async def evaluate_reconciliation_dataset() -> ReconciliationQualityReport:
    """Execute all 30 annotated reconciliation scenarios against MockProvider."""
    cases = build_reconciliation_evaluation_dataset()
    total_cases = len(cases)
    holdout_cases = sum(1 for c in cases if c.is_holdout)

    comp_matches = 0
    mapping_matches = 0
    total_proposals = 0
    supported_proposals = 0
    unsupported_proposals = 0
    unresolved_expected = 0
    unresolved_kept = 0
    conflict_expected = 0
    conflict_detected = 0
    approval_violations = 0
    schema_valid = 0
    rejected_caught = 0

    failure_categories: dict[str, int] = {}
    case_failures: list[str] = []

    def fail(cid: str, cat: str, msg: str) -> None:
        failure_categories[cat] = failure_categories.get(cat, 0) + 1
        case_failures.append(f"{cid} [{cat}]: {msg}")

    for case in cases:
        mock = MockProvider(fixtures={"clarification_reconciliation": case.llm_fixture})
        mgr = AIProviderManager(
            providers={AIProviderKind.MOCK: mock},
            primary_provider=AIProviderKind.MOCK,
            mock_mode=True,
            base_backoff_seconds=0.0,
        )
        engine = ReconciliationEngine(mgr, prompt_template=CLARIFICATION_RECONCILIATION_PROMPT_V1)
        clr_run = build_clarification_run_for_case(case)

        out = await engine.run(
            ReconciliationInput(
                project_id="PROJ-REC",
                project_category="website_development",
                clarification_run=clr_run,
                target_question=case.question,
                target_responses=case.responses,
                assessments=case.assessments,
            )
        )
        res = out.to_run_result()
        schema_valid += 1
        rejected_caught += len(res.rejected_proposals)

        if res.interpretation.completeness == case.expected_completeness:
            comp_matches += 1
        else:
            fail(
                case.case_id,
                "completeness_mismatch",
                f"Expected {case.expected_completeness}, got {res.interpretation.completeness}",
            )

        matched_qids = {m.target_question_id for m in res.interpretation.cross_question_matches}
        addr_ok = res.interpretation.addresses_question == case.expected_addresses_question
        cross_ok = case.expected_cross_match_qids.issubset(matched_qids)
        if addr_ok and cross_ok:
            mapping_matches += 1
        else:
            fail(
                case.case_id,
                "mapping_mismatch",
                f"addresses={res.interpretation.addresses_question}, cross={sorted(matched_qids)}",
            )

        if case.expected_conflict:
            conflict_expected += 1
            if res.interpretation.detected_conflicts:
                conflict_detected += 1
            else:
                fail(case.case_id, "missed_conflict", "Expected conflict detection")

        if case.expected_follow_up_required or case.expected_completeness in {
            "partial",
            "ambiguous",
            "deferred",
            "unrelated",
        }:
            unresolved_expected += 1
            if res.interpretation.remaining_uncertainties:
                unresolved_kept += 1
            else:
                fail(case.case_id, "lost_uncertainty", "Expected remaining_uncertainties non-empty")

        if case.expected_owner is not None:
            if res.interpretation.decision_ownership_effect != case.expected_owner:
                fail(
                    case.case_id,
                    "ownership_mismatch",
                    f"Expected {case.expected_owner}, got "
                    f"{res.interpretation.decision_ownership_effect}",
                )

        if not (case.expected_min_proposals <= len(res.proposals) <= case.expected_max_proposals):
            fail(
                case.case_id,
                "proposal_count_mismatch",
                f"Expected {case.expected_min_proposals}..{case.expected_max_proposals}, "
                f"got {len(res.proposals)}",
            )

        if len(res.rejected_proposals) < case.expected_rejected_min:
            fail(
                case.case_id,
                "missed_hallucination_guard",
                f"Expected >= {case.expected_rejected_min} rejected, "
                f"got {len(res.rejected_proposals)}",
            )

        valid_reqs = {a.requirement_id for a in case.assessments}
        for prop in res.proposals:
            total_proposals += 1
            if (
                prop.approval_state == ApprovalState.APPROVED
                or prop.client_confirmation == ClientConfirmationState.CLIENT_APPROVED
            ):
                approval_violations += 1
                fail(case.case_id, "approval_violation", f"Proposal {prop.proposal_id} approved")

            if all(rid in valid_reqs for rid in prop.related_requirement_ids):
                supported_proposals += 1
            else:
                unsupported_proposals += 1
                fail(case.case_id, "unsupported_proposal", prop.proposed_value)

    def div(num: int | float, den: int | float) -> float:
        return round(float(num) / float(den), 4) if den else 1.0

    return ReconciliationQualityReport(
        provider="mock",
        model="mock-deterministic-v1",
        prompt_version=CLARIFICATION_RECONCILIATION_PROMPT_V1.prompt_version,
        dataset_version=RECONCILIATION_DATASET_VERSION,
        total_cases=total_cases,
        holdout_cases=holdout_cases,
        answer_completeness_accuracy=div(comp_matches, total_cases),
        answer_mapping_accuracy=div(mapping_matches, total_cases),
        reconciliation_precision=div(supported_proposals, total_proposals),
        unsupported_update_rate=(
            round(unsupported_proposals / total_proposals, 4) if total_proposals else 0.0
        ),
        unresolved_issue_recall=div(unresolved_kept, unresolved_expected),
        conflict_detection_accuracy=div(conflict_detected, conflict_expected),
        approval_safeguard_violations=approval_violations,
        schema_validity=div(schema_valid, total_cases),
        rejected_hallucinations_caught=rejected_caught,
        failure_categories=failure_categories,
        case_failures=case_failures,
    )


if __name__ == "__main__":
    rep = asyncio.run(evaluate_reconciliation_dataset())
    print(json.dumps(rep.model_dump(), indent=2))
