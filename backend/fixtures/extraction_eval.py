"""Repeatable quality evaluation harness for Engine 1 (Prompt 9 Section 25)."""

from __future__ import annotations

import argparse
import asyncio
import json

from pydantic import BaseModel, Field

from app.core.exceptions import AppError
from app.engines.extraction import ExtractionInput, RequirementExtractionEngine
from app.prompts.extraction import EXTRACTION_PROMPT_V1, EXTRACTION_PROMPT_V2
from app.providers import AIProviderKind, AIProviderManager, MockProvider
from app.schemas.enums import EvidenceVerificationStatus
from fixtures.extraction_dataset import DATASET_VERSION, build_extraction_evaluation_dataset


class ExtractionQualityReport(BaseModel):
    """Measured extraction-quality metrics keeping text match and semantic support separate."""

    provider: str
    model: str
    prompt_version: str
    dataset_version: str
    total_cases: int
    extractable_cases: int
    negative_cases: int
    holdout_cases: int
    total_references: int
    matched_references: int
    extracted_candidates: int
    rejected_candidates_caught: int
    requirement_precision: float
    requirement_recall: float
    evidence_validity: float
    evidence_support_accuracy: float
    scope_type_accuracy: float
    category_accuracy: float
    unsupported_extraction_rate: float
    duplicate_handling_quality: float
    schema_validity: float
    failure_categories: dict[str, int] = Field(default_factory=dict)
    case_failures: list[str] = Field(default_factory=list)


async def evaluate_extraction_dataset(
    *,
    use_v1_prompt: bool = False,
    ai_manager: AIProviderManager | None = None,
    provider_label: str = "mock",
) -> ExtractionQualityReport:
    """Execute the 30-case synthetic dataset and compute exact separated quality metrics."""
    cases = build_extraction_evaluation_dataset()
    prompt_tpl = EXTRACTION_PROMPT_V1 if use_v1_prompt else EXTRACTION_PROMPT_V2

    total_cases = len(cases)
    extractable_cases = sum(1 for c in cases if not c.expect_input_error)
    negative_cases = sum(1 for c in cases if c.expect_input_error)
    holdout_cases = sum(1 for c in cases if c.is_unseen_holdout)

    schema_valid_cases = 0
    total_references = 0
    matched_references = 0
    scope_type_matches = 0
    category_matches = 0

    extracted_candidates = 0
    supported_reference_candidates = 0
    rejected_caught = 0

    total_evidence_records = 0
    verified_text_evidence_records = 0
    semantic_aligned_candidates = 0

    dup_conflict_checks = 0
    dup_conflict_passed = 0

    failure_categories: dict[str, int] = {}
    case_failures: list[str] = []
    seen_model = "mock-deterministic-v1"

    def record_failure(category: str, message: str) -> None:
        failure_categories[category] = failure_categories.get(category, 0) + 1
        case_failures.append(f"[{category}] {message}")

    for case in cases:
        if ai_manager is not None:
            manager = ai_manager
        else:
            mock = MockProvider(
                scenario="success",
                fixtures={
                    "requirement_extraction": {
                        "candidates": case.mock_candidates,
                        "warnings": [],
                    }
                },
            )
            manager = AIProviderManager(
                providers={AIProviderKind.MOCK: mock},
                primary_provider=AIProviderKind.MOCK,
                mock_mode=True,
            )
        engine = RequirementExtractionEngine(manager, prompt_template=prompt_tpl)

        if case.expect_input_error:
            try:
                await engine.run(
                    ExtractionInput(
                        project_id=case.project_id,
                        project_category=case.project_category,
                        sources=case.sources,
                    )
                )
                record_failure("negative_input_missed", f"{case.case_id} did not raise AppError")
            except AppError:
                schema_valid_cases += 1
            continue

        out = await engine.run(
            ExtractionInput(
                project_id=case.project_id,
                project_category=case.project_category,
                sources=case.sources,
            )
        )
        seen_model = out.model
        schema_valid_cases += 1
        rejected_caught += len(out.rejected_candidates)
        extracted_candidates += len(out.candidates)

        if len(out.rejected_candidates) < case.expected_rejected_count:
            record_failure(
                "missed_hallucination_or_contradiction",
                f"{case.case_id}: expected >= {case.expected_rejected_count} rejections, "
                f"got {len(out.rejected_candidates)}",
            )

        for cand in out.candidates:
            total_evidence_records += len(cand.evidence)
            for ev in cand.evidence:
                if (
                    ev.evidence.verification_status
                    == EvidenceVerificationStatus.VERIFIED_EXACT_MATCH
                ):
                    verified_text_evidence_records += 1

            aligned_with_ref = any(
                cand.extraction_category == ref.category
                and cand.scope_type == ref.scope_type
                and cand.has_valid_evidence
                and any(
                    ev.evidence.source_id == ref.source_id
                    and ref.supporting_quote in ev.evidence.quoted_text
                    for ev in cand.evidence
                )
                for ref in case.references
            )
            if aligned_with_ref:
                supported_reference_candidates += 1
                semantic_aligned_candidates += 1
            elif cand.has_valid_evidence:
                # Candidate has verified quote but missed reference semantics
                record_failure(
                    "unaligned_candidate",
                    f"{case.case_id} ({cand.candidate_id}): '{cand.title}'",
                )

        for ref in case.references:
            total_references += 1
            quote_hits = [
                cand
                for cand in out.candidates
                if any(
                    ev.evidence.source_id == ref.source_id
                    and ref.supporting_quote in ev.evidence.quoted_text
                    for ev in cand.evidence
                )
            ]
            if quote_hits:
                matched_references += 1
                best = quote_hits[0]
                if best.scope_type == ref.scope_type:
                    scope_type_matches += 1
                else:
                    record_failure(
                        "scope_mismatch",
                        f"{case.case_id}: expected scope {ref.scope_type}, got {best.scope_type}",
                    )
                if best.extraction_category == ref.category:
                    category_matches += 1
                else:
                    record_failure(
                        "category_mismatch",
                        f"{case.case_id}: expected category {ref.category}, "
                        f"got {best.extraction_category}",
                    )
            else:
                record_failure(
                    "missed_reference",
                    f"{case.case_id}: missing '{ref.expected_fact}'",
                )

        if case.expect_dedup_merge:
            dup_conflict_checks += 1
            if (
                case.expected_candidate_count is not None
                and len(out.candidates) == case.expected_candidate_count
                and len(out.candidates[0].evidence) >= 2
            ):
                dup_conflict_passed += 1
            else:
                record_failure(
                    "dedup_merge_failure",
                    f"{case.case_id}: expected single merged candidate with >=2 evidence items",
                )

        if case.expect_conflict_link:
            dup_conflict_checks += 1
            if any(c.is_potential_conflict and c.related_candidate_ids for c in out.candidates):
                dup_conflict_passed += 1
            else:
                record_failure(
                    "conflict_link_failure",
                    f"{case.case_id}: conflicting candidates were not flagged and linked",
                )

    def ratio(num: int, den: int) -> float:
        return round(num / den, 4) if den else 1.0

    unsupported_remaining = max(0, extracted_candidates - semantic_aligned_candidates)

    return ExtractionQualityReport(
        provider=provider_label,
        model=seen_model,
        prompt_version=prompt_tpl.prompt_version,
        dataset_version=DATASET_VERSION,
        total_cases=total_cases,
        extractable_cases=extractable_cases,
        negative_cases=negative_cases,
        holdout_cases=holdout_cases,
        total_references=total_references,
        matched_references=matched_references,
        extracted_candidates=extracted_candidates,
        rejected_candidates_caught=rejected_caught,
        requirement_precision=ratio(supported_reference_candidates, extracted_candidates),
        requirement_recall=ratio(matched_references, total_references),
        evidence_validity=ratio(verified_text_evidence_records, total_evidence_records),
        evidence_support_accuracy=ratio(semantic_aligned_candidates, extracted_candidates),
        scope_type_accuracy=ratio(scope_type_matches, matched_references),
        category_accuracy=ratio(category_matches, matched_references),
        unsupported_extraction_rate=ratio(unsupported_remaining, extracted_candidates),
        duplicate_handling_quality=ratio(dup_conflict_passed, dup_conflict_checks),
        schema_validity=ratio(schema_valid_cases, total_cases),
        failure_categories=failure_categories,
        case_failures=case_failures,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate ClarifyFlow extraction prompts.")
    parser.add_argument(
        "--live",
        action="store_true",
        help=(
            "Run against configured live AI providers "
            "instead of deterministic MockProvider fixtures."
        ),
    )
    args = parser.parse_args()

    live_manager: AIProviderManager | None = None
    label = "mock"
    if args.live:
        from app.core.config import get_settings
        from app.providers.dependencies import build_ai_provider_manager

        settings = get_settings()
        live_manager = build_ai_provider_manager(settings)
        label = settings.ai_primary_provider

    v1_report = asyncio.run(
        evaluate_extraction_dataset(
            use_v1_prompt=True, ai_manager=live_manager, provider_label=label
        )
    )
    v2_report = asyncio.run(
        evaluate_extraction_dataset(
            use_v1_prompt=False, ai_manager=live_manager, provider_label=label
        )
    )
    print(
        json.dumps(
            {
                "v1_baseline": v1_report.model_dump(),
                "v2_refined": v2_report.model_dump(),
            },
            indent=2,
        )
    )
