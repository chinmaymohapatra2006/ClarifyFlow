"""Repeatable Engine 2 quality evaluation & before/after harness (Prompt 11 Sections 26-27)."""

from __future__ import annotations

import asyncio
import json
import re

from pydantic import BaseModel, Field

from app.engines.ambiguity import AmbiguityDetectionEngine, AmbiguityInput
from app.prompts.ambiguity import AMBIGUITY_PROMPT_V1, AMBIGUITY_PROMPT_V2
from app.providers import AIProviderKind, AIProviderManager, MockProvider
from app.schemas.enums import ApprovalState, RequirementClassification
from fixtures.ambiguity_dataset import AMBIGUITY_DATASET_VERSION, build_ambiguity_evaluation_dataset

_JARGON_BAD_RE = re.compile(
    r"\b(insufficient semantic specificity|missing dependency|approved|guaranteed)\b",
    re.IGNORECASE,
)


class AmbiguityQualityReport(BaseModel):
    """Metrics across classification, missing info, conflicts, priority, and explanations."""

    provider: str
    model: str
    prompt_version: str
    dataset_version: str
    total_cases: int
    holdout_cases: int
    total_assessments: int
    classification_accuracy: float
    confirmed_precision: float
    confirmed_recall: float
    confirmed_f1: float
    unclear_precision: float
    unclear_recall: float
    unclear_f1: float
    macro_f1: float
    missing_decision_precision: float
    missing_decision_recall: float
    irrelevant_missing_issue_rate: float
    duplicate_missing_issue_rate: float
    false_positive_rate: float
    true_conflicts_found: int
    expected_conflicts_total: int
    false_conflict_flags: int
    missed_contradictions: int
    conflict_precision: float
    conflict_recall: float
    priority_agreement: float
    explanation_quality_rate: float
    schema_validity: float
    rejected_hallucinations_caught: int
    failure_categories: dict[str, int] = Field(default_factory=dict)
    case_failures: list[str] = Field(default_factory=list)


async def evaluate_ambiguity_dataset(*, use_v1_prompt: bool = False) -> AmbiguityQualityReport:
    """Run all 35 annotated Engine 2 cases and compute exact separated quality metrics."""
    cases = build_ambiguity_evaluation_dataset()
    prompt_tpl = AMBIGUITY_PROMPT_V1 if use_v1_prompt else AMBIGUITY_PROMPT_V2

    total_cases = len(cases)
    holdout_cases = sum(1 for c in cases if c.is_unseen_holdout)
    schema_valid_cases = 0

    total_assessments = 0
    correct_assessments = 0

    conf_tp = conf_fp = conf_fn = 0
    unc_tp = unc_fp = unc_fn = 0

    expected_missing_total = 0
    matched_expected_missing = 0
    generated_missing_total = 0
    relevant_generated_missing = 0
    forbidden_missing_hits = 0
    duplicate_missing_hits = 0

    expected_conflicts_total = 0
    true_conflicts_found = 0
    false_conflict_flags = 0
    missed_contradictions = 0

    priority_checks = 0
    priority_matches = 0
    explanation_total = 0
    explanation_valid = 0
    rejected_caught = 0

    failure_categories: dict[str, int] = {}
    case_failures: list[str] = []
    seen_model = "mock-deterministic-v1"

    def record_failure(cat: str, msg: str) -> None:
        failure_categories[cat] = failure_categories.get(cat, 0) + 1
        case_failures.append(f"[{cat}] {msg}")

    for case in cases:
        mock = MockProvider(
            scenario="success",
            fixtures={"ambiguity_detection": case.mock_ai_response},
        )
        manager = AIProviderManager(
            providers={AIProviderKind.MOCK: mock},
            primary_provider=AIProviderKind.MOCK,
            mock_mode=True,
        )
        engine = AmbiguityDetectionEngine(manager, prompt_template=prompt_tpl)

        out = await engine.run(
            AmbiguityInput(
                project_id=case.project_id,
                project_category=case.project_category,
                extraction_handoff=case.handoff,
            )
        )
        result = out.to_analysis_result()
        schema_valid_cases += 1
        seen_model = result.model
        rejected_caught += len(result.rejected_issues)

        if len(result.rejected_issues) < case.expect_rejected_count:
            record_failure(
                "missed_hallucination_filter",
                f"{case.case_id}: expected >= {case.expect_rejected_count} rejected, "
                f"got {len(result.rejected_issues)}",
            )

        for assess in result.assessments:
            assert assess.approval_state == ApprovalState.NOT_APPROVED
            explanation_total += 1
            if assess.reason.strip() and not _JARGON_BAD_RE.search(assess.reason):
                explanation_valid += 1
            else:
                record_failure(
                    "poor_explanation",
                    f"{case.case_id} {assess.requirement_id}: '{assess.reason}'",
                )

            exp_cls = case.expected_classifications.get(assess.requirement_id)
            if exp_cls is None:
                continue
            total_assessments += 1
            if assess.classification == exp_cls:
                correct_assessments += 1
            if exp_cls == RequirementClassification.CONFIRMED:
                if assess.classification == RequirementClassification.CONFIRMED:
                    conf_tp += 1
                else:
                    conf_fn += 1
                    unc_fp += 1
                    record_failure(
                        "classification_mismatch",
                        f"{case.case_id} {assess.requirement_id}: expected confirmed, "
                        f"got {assess.classification}",
                    )
            elif exp_cls == RequirementClassification.UNCLEAR:
                if assess.classification == RequirementClassification.UNCLEAR:
                    unc_tp += 1
                else:
                    unc_fn += 1
                    conf_fp += 1
                    record_failure(
                        "classification_mismatch",
                        f"{case.case_id} {assess.requirement_id}: expected unclear, "
                        f"got {assess.classification}",
                    )

            exp_pri = case.expected_priorities.get(assess.requirement_id)
            if exp_pri is not None:
                priority_checks += 1
                if assess.priority == exp_pri:
                    priority_matches += 1
                else:
                    record_failure(
                        "priority_mismatch",
                        f"{case.case_id} {assess.requirement_id}: expected {exp_pri}, "
                        f"got {assess.priority}",
                    )

        # Missing decisions & exact count / duplicate checking
        for exp_kw in case.expected_missing_keywords:
            expected_missing_total += 1
            if any(exp_kw.lower() in m.title.lower() for m in result.missing_decisions):
                matched_expected_missing += 1
            else:
                record_failure(
                    "missed_missing_decision",
                    f"{case.case_id}: expected missing topic matching '{exp_kw}'",
                )

        if case.expected_missing_count is not None:
            if len(result.missing_decisions) > case.expected_missing_count:
                duplicate_missing_hits += (
                    len(result.missing_decisions) - case.expected_missing_count
                )
                record_failure(
                    "duplicate_or_excess_missing_issue",
                    f"{case.case_id}: expected {case.expected_missing_count} missing, "
                    f"got {len(result.missing_decisions)}: "
                    f"{[m.title for m in result.missing_decisions]}",
                )

        for m in result.missing_decisions:
            generated_missing_total += 1
            assert m.evidence_ids == []
            is_forbidden = any(f.lower() in m.title.lower() for f in case.forbid_missing_keywords)
            if is_forbidden:
                forbidden_missing_hits += 1
                record_failure(
                    "forbidden_missing_decision",
                    f"{case.case_id}: forbidden missing '{m.title}' surfaced",
                )
            elif any(kw.lower() in m.title.lower() for kw in case.expected_missing_keywords):
                relevant_generated_missing += 1

        # Conflicts
        expected_conflicts_total += case.expected_conflict_count
        actual_conflicts = len(result.conflicts)
        if actual_conflicts == case.expected_conflict_count:
            true_conflicts_found += actual_conflicts
        elif actual_conflicts < case.expected_conflict_count:
            true_conflicts_found += actual_conflicts
            missed_contradictions += case.expected_conflict_count - actual_conflicts
            record_failure(
                "missed_conflict",
                f"{case.case_id}: expected {case.expected_conflict_count}, got {actual_conflicts}",
            )
        else:
            true_conflicts_found += case.expected_conflict_count
            extra = actual_conflicts - case.expected_conflict_count
            false_conflict_flags += extra
            record_failure(
                "false_positive_conflict",
                f"{case.case_id}: expected {case.expected_conflict_count}, got {actual_conflicts}",
            )

    def div(num: int, den: int) -> float:
        return round(num / den, 4) if den else 1.0

    def f1(prec: float, rec: float) -> float:
        return round((2 * prec * rec) / (prec + rec), 4) if (prec + rec) else 0.0

    conf_prec = div(conf_tp, conf_tp + conf_fp)
    conf_rec = div(conf_tp, conf_tp + conf_fn)
    conf_f1 = f1(conf_prec, conf_rec)

    unc_prec = div(unc_tp, unc_tp + unc_fp)
    unc_rec = div(unc_tp, unc_tp + unc_fn)
    unc_f1 = f1(unc_prec, unc_rec)

    macro_f1 = round((conf_f1 + unc_f1) / 2, 4)
    fp_events = forbidden_missing_hits + false_conflict_flags

    return AmbiguityQualityReport(
        provider="mock",
        model=seen_model,
        prompt_version=prompt_tpl.prompt_version,
        dataset_version=AMBIGUITY_DATASET_VERSION,
        total_cases=total_cases,
        holdout_cases=holdout_cases,
        total_assessments=total_assessments,
        classification_accuracy=div(correct_assessments, total_assessments),
        confirmed_precision=conf_prec,
        confirmed_recall=conf_rec,
        confirmed_f1=conf_f1,
        unclear_precision=unc_prec,
        unclear_recall=unc_rec,
        unclear_f1=unc_f1,
        macro_f1=macro_f1,
        missing_decision_precision=div(relevant_generated_missing, generated_missing_total),
        missing_decision_recall=div(matched_expected_missing, expected_missing_total),
        irrelevant_missing_issue_rate=div(forbidden_missing_hits, generated_missing_total),
        duplicate_missing_issue_rate=div(duplicate_missing_hits, generated_missing_total),
        false_positive_rate=div(fp_events, total_assessments + generated_missing_total),
        true_conflicts_found=true_conflicts_found,
        expected_conflicts_total=expected_conflicts_total,
        false_conflict_flags=false_conflict_flags,
        missed_contradictions=missed_contradictions,
        conflict_precision=div(
            true_conflicts_found, true_conflicts_found + false_conflict_flags
        ),
        conflict_recall=div(true_conflicts_found, expected_conflicts_total),
        priority_agreement=div(priority_matches, priority_checks),
        explanation_quality_rate=div(explanation_valid, explanation_total),
        schema_validity=div(schema_valid_cases, total_cases),
        rejected_hallucinations_caught=rejected_caught,
        failure_categories=failure_categories,
        case_failures=case_failures,
    )


if __name__ == "__main__":
    v1_rep = asyncio.run(evaluate_ambiguity_dataset(use_v1_prompt=True))
    v2_rep = asyncio.run(evaluate_ambiguity_dataset(use_v1_prompt=False))
    print(
        json.dumps(
            {
                "prompt10_v1_baseline": v1_rep.model_dump(),
                "prompt11_v2_refined": v2_rep.model_dump(),
            },
            indent=2,
        )
    )
