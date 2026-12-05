"""Repeatable Engine 3 quality evaluation harness measuring relevance, coverage, and guards."""

from __future__ import annotations

import asyncio
import json

from pydantic import BaseModel, Field

from app.engines.clarification import ClarificationInput, ClarificationIntelligenceEngine
from app.prompts.clarification import CLARIFICATION_PROMPT_V1
from app.providers import AIProviderKind, AIProviderManager, MockProvider
from app.schemas.enums import ApprovalState
from fixtures.clarification_dataset import (
    CLARIFICATION_DATASET_VERSION,
    build_clarification_evaluation_dataset,
)


class ClarificationQualityReport(BaseModel):
    """Measured Engine 3 quality metrics over synthetic clarification benchmark."""

    provider: str
    model: str
    prompt_version: str
    dataset_version: str
    total_cases: int
    total_generated_questions: int
    question_relevance: float
    issue_coverage: float
    duplicate_question_rate: float
    priority_agreement: float
    question_clarity_rate: float
    unsupported_question_rate: float
    decision_ownership_correctness: float
    schema_validity: float
    rejected_hallucinations_caught: int
    failure_categories: dict[str, int] = Field(default_factory=dict)
    case_failures: list[str] = Field(default_factory=list)


async def evaluate_clarification_dataset() -> ClarificationQualityReport:
    """Run all 24 Engine 3 evaluation cases cleanly with MockProvider fixtures."""
    cases = build_clarification_evaluation_dataset()

    total_cases = len(cases)
    schema_valid = 0
    total_generated = 0
    relevant_questions = 0
    unsupported_questions = 0
    clear_questions = 0
    duplicate_events = 0

    expected_issues_total = 0
    covered_issues_total = 0

    priority_checks = 0
    priority_matches = 0

    ownership_checks = 0
    ownership_matches = 0

    rejected_caught = 0
    failure_categories: dict[str, int] = {}
    case_failures: list[str] = []

    def fail(case_id: str, cat: str, msg: str) -> None:
        failure_categories[cat] = failure_categories.get(cat, 0) + 1
        case_failures.append(f"{case_id} [{cat}]: {msg}")

    for case in cases:
        mock = MockProvider(fixtures={"clarification_generation": case.llm_fixture})
        mgr = AIProviderManager(
            providers={AIProviderKind.MOCK: mock},
            primary_provider=AIProviderKind.MOCK,
            mock_mode=True,
            base_backoff_seconds=0.0,
        )
        engine = ClarificationIntelligenceEngine(mgr, prompt_template=CLARIFICATION_PROMPT_V1)

        output = await engine.run(
            ClarificationInput(
                project_id=case.handoff.project_id,
                project_category=case.handoff.project_category,
                ambiguity_handoff=case.handoff,
                max_questions=case.max_questions,
                deferred_issue_ids=case.deferred_issue_ids,
            )
        )
        run_res = output.to_run_result()
        schema_valid += 1
        rejected_caught += len(run_res.rejected_questions)

        in_bounds = (
            case.expected_min_questions <= len(run_res.questions) <= case.expected_max_questions
        )
        if not in_bounds:
            fail(
                case.case_id,
                "question_count_mismatch",
                f"Expected {case.expected_min_questions}..{case.expected_max_questions}, "
                f"got {len(run_res.questions)}",
            )

        if len(run_res.rejected_questions) < case.expected_rejected_min:
            fail(
                case.case_id,
                "missed_hallucination_filter",
                f"Expected >= {case.expected_rejected_min} rejected, "
                f"got {len(run_res.rejected_questions)}",
            )

        if case.expected_top_priority is not None:
            priority_checks += 1
            if run_res.questions and run_res.questions[0].priority == case.expected_top_priority:
                priority_matches += 1
            else:
                fail(
                    case.case_id,
                    "priority_mismatch",
                    f"Expected top priority {case.expected_top_priority}, "
                    f"got {run_res.questions[0].priority if run_res.questions else 'none'}",
                )

        valid_issue_ids = {iss.issue_id for iss in case.handoff.unresolved_issues}
        covered_in_case: set[str] = set()
        seen_texts: set[str] = set()

        for q in run_res.questions:
            total_generated += 1
            covered_in_case.update(q.related_issue_ids)
            lowered_q = q.question_text.lower()

            if q.approval_state == ApprovalState.APPROVED:
                fail(case.case_id, "auto_approval_violation", f"{q.question_id} auto-approved")

            is_linked = bool(q.related_issue_ids) and all(
                iid in valid_issue_ids for iid in q.related_issue_ids
            )
            has_forbidden = any(sub in lowered_q for sub in case.forbidden_substrings)
            if is_linked and not has_forbidden:
                relevant_questions += 1
            else:
                unsupported_questions += 1
                fail(case.case_id, "unsupported_question", q.question_text)

            if lowered_q in seen_texts:
                duplicate_events += 1
            seen_texts.add(lowered_q)

            if q.question_text.strip().endswith("?") and len(q.question_text) <= 240:
                clear_questions += 1
            else:
                fail(case.case_id, "clarity_issue", q.question_text)

            for topic in case.expect_developer_option_on_topics:
                if topic in lowered_q:
                    ownership_checks += 1
                    if "developer_proposes" in q.decision_ownership_options:
                        ownership_matches += 1
                    else:
                        fail(case.case_id, "missing_dev_option", q.question_text)

            for topic in case.forbid_developer_option_on_topics:
                if topic in lowered_q:
                    ownership_checks += 1
                    if "developer_proposes" not in q.decision_ownership_options:
                        ownership_matches += 1
                    else:
                        fail(case.case_id, "forbidden_dev_option", q.question_text)

        if case.expected_issue_ids_covered:
            expected_issues_total += len(case.expected_issue_ids_covered)
            hits = len(case.expected_issue_ids_covered & covered_in_case)
            covered_issues_total += hits
            if hits < len(case.expected_issue_ids_covered):
                missing = case.expected_issue_ids_covered - covered_in_case
                fail(case.case_id, "issue_coverage_gap", f"Uncovered: {sorted(missing)}")

    def div(num: int | float, den: int | float) -> float:
        return round(float(num) / float(den), 4) if den else 1.0

    return ClarificationQualityReport(
        provider="mock",
        model="mock-deterministic-v1",
        prompt_version=CLARIFICATION_PROMPT_V1.prompt_version,
        dataset_version=CLARIFICATION_DATASET_VERSION,
        total_cases=total_cases,
        total_generated_questions=total_generated,
        question_relevance=div(relevant_questions, total_generated),
        issue_coverage=div(covered_issues_total, expected_issues_total),
        duplicate_question_rate=round(duplicate_events / total_generated, 4)
        if total_generated
        else 0.0,
        priority_agreement=div(priority_matches, priority_checks),
        question_clarity_rate=div(clear_questions, total_generated),
        unsupported_question_rate=round(unsupported_questions / total_generated, 4)
        if total_generated
        else 0.0,
        decision_ownership_correctness=div(ownership_matches, ownership_checks),
        schema_validity=div(schema_valid, total_cases),
        rejected_hallucinations_caught=rejected_caught,
        failure_categories=failure_categories,
        case_failures=case_failures,
    )


if __name__ == "__main__":
    rep = asyncio.run(evaluate_clarification_dataset())
    print(json.dumps(rep.model_dump(), indent=2))
