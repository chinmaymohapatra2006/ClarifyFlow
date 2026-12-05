"""Repeatable Engine 4 Project Brief Quality & Safety Evaluation Harness (Section 44)."""

from __future__ import annotations

import asyncio
import json

from pydantic import BaseModel, Field

from app.db.brief_store import InMemoryBriefStore
from app.engines.brief import BriefGenerationEngine, BriefGenerationInput
from app.engines.brief_versioning import compare_brief_versions
from app.providers import AIProviderKind, AIProviderManager, MockProvider
from app.schemas.enums import ApprovalState
from fixtures.brief_dataset import (
    BRIEF_DATASET_VERSION,
    build_brief_analysis_inputs,
    build_brief_evaluation_dataset,
)


class BriefQualityReport(BaseModel):
    """Measured Section 44 metrics for Engine 4 deterministic composition & safeguards."""

    provider: str
    model: str
    template_version: str
    prompt_version: str | None = None
    dataset_version: str
    total_cases: int
    holdout_cases: int
    factual_support: float
    deliverable_eligibility_accuracy: float
    unsupported_content_rate: float
    exclusion_preservation: float
    pending_decision_coverage: float
    responsibility_accuracy: float
    approval_safeguard_violations: int
    structural_completeness: float
    edit_persistence_reliability: float
    deliverable_precision: float = 1.0
    deliverable_omission_rate: float = 0.0
    version_consistency: float = 1.0
    rendering_consistency: float = 1.0
    rejected_hallucinations_caught: int
    failure_categories: dict[str, int] = Field(default_factory=dict)
    case_failures: list[str] = Field(default_factory=list)


async def evaluate_brief_dataset() -> BriefQualityReport:
    """Execute all 40 Engine 4 scenarios plus versioning, editing, & rendering checks."""
    cases = build_brief_evaluation_dataset()
    total_cases = len(cases)
    holdout_cases = sum(1 for c in cases if c.is_holdout)

    factual_ok = 0
    deliverable_checks = 0
    deliverable_ok = 0
    approved_tp = 0
    approved_output_total = 0
    expected_approved_total = 0
    unsupported_hits = 0
    exclusion_expected = 0
    exclusion_preserved = 0
    pending_expected = 0
    pending_covered = 0
    resp_checks = 0
    resp_ok = 0
    approval_violations = 0
    structural_ok = 0
    render_checks = 0
    render_ok = 0
    rejected_hallucinations = 0

    failure_categories: dict[str, int] = {}
    case_failures: list[str] = []

    def fail(cid: str, cat: str, msg: str) -> None:
        failure_categories[cat] = failure_categories.get(cat, 0) + 1
        case_failures.append(f"{cid} [{cat}]: {msg}")

    for case in cases:
        analysis, clarification = build_brief_analysis_inputs(case)
        manager: AIProviderManager | None = None
        if case.llm_wording_fixture is not None:
            mock = MockProvider(fixtures={"brief_wording_polish": case.llm_wording_fixture})
            manager = AIProviderManager(
                providers={AIProviderKind.MOCK: mock},
                primary_provider=AIProviderKind.MOCK,
                mock_mode=True,
                base_backoff_seconds=0.0,
            )

        engine = BriefGenerationEngine(manager)
        out = await engine.run(
            BriefGenerationInput(
                project_id="PROJ-BRF",
                title=case.title,
                project_category=case.project_category,
                project_description=case.project_description,
                sources=case.sources,
                requirements=case.requirements,
                evidence=case.evidence,
                decisions=case.decisions,
                questions=case.questions,
                analysis_result=analysis,
                clarification_run=clarification,
                working_draft_requirements=case.working_drafts,
                reconciliation_proposals=case.proposals,
                use_ai_wording=case.use_ai_wording,
            )
        )
        brief = out.brief
        rejected_hallucinations += len(brief.rejected_wording_attempts)

        # Approval safeguard checks
        if brief.approval_state == ApprovalState.APPROVED:
            approval_violations += 1
            fail(case.case_id, "approval_violation", "Brief itself marked approved.")

        approved_ids = {d.requirement_id for d in brief.confirmed_deliverables}
        prelim_ids = {d.requirement_id for d in brief.preliminary_deliverables}
        excl_ids = {e.requirement_id for e in brief.explicit_exclusions}
        tent_ids = {t.requirement_id for t in brief.tentative_future_scope}

        approved_output_total += len(approved_ids)
        expected_approved_total += len(case.expected_approved_deliverable_ids)
        approved_tp += len(approved_ids & case.expected_approved_deliverable_ids)

        # Deliverable eligibility checks
        for req_id in case.expected_approved_deliverable_ids:
            deliverable_checks += 1
            if req_id in approved_ids:
                deliverable_ok += 1
            else:
                fail(case.case_id, "missing_approved_deliverable", f"Expected {req_id} approved.")

        for req_id in case.expected_preliminary_deliverable_ids:
            deliverable_checks += 1
            if req_id in prelim_ids and req_id not in approved_ids:
                deliverable_ok += 1
            else:
                fail(case.case_id, "missing_preliminary_deliverable", f"Expected {req_id} prelim.")

        for forbid_id in case.forbidden_deliverable_ids:
            deliverable_checks += 1
            if forbid_id not in approved_ids:
                deliverable_ok += 1
            else:
                approval_violations += 1
                fail(case.case_id, "forbidden_deliverable_promoted", f"{forbid_id} was approved!")

        # Exclusion & tentative checks
        if case.expected_excluded_ids:
            exclusion_expected += 1
            if case.expected_excluded_ids.issubset(excl_ids) and not (
                case.expected_excluded_ids & (approved_ids | prelim_ids)
            ):
                exclusion_preserved += 1
            else:
                fail(case.case_id, "exclusion_leaked", "Excluded item leaked or missing.")

        if case.expected_tentative_ids:
            exclusion_expected += 1
            if case.expected_tentative_ids.issubset(tent_ids) and not (
                case.expected_tentative_ids & approved_ids
            ):
                exclusion_preserved += 1
            else:
                fail(case.case_id, "tentative_promoted", "Tentative item promoted or missing.")

        # Pending decisions & conflicts checks
        if case.expected_pending_decision_min > 0:
            pending_expected += 1
            if len(brief.unresolved_decisions) >= case.expected_pending_decision_min:
                pending_covered += 1
            else:
                fail(case.case_id, "missing_pending_decisions", "Unresolved decisions omitted.")

        if len(brief.conflicts) < case.expected_conflict_min:
            fail(case.case_id, "missing_conflict", "Expected conflict not preserved.")

        # Responsibility separation checks
        if case.expected_client_responsibility_count_min > 0:
            resp_checks += 1
            if len(brief.client_responsibilities) >= case.expected_client_responsibility_count_min:
                resp_ok += 1
            else:
                fail(case.case_id, "missing_client_resp", "Client responsibility missing.")

        if case.expected_dev_responsibility_count_min > 0:
            resp_checks += 1
            if len(brief.developer_responsibilities) >= case.expected_dev_responsibility_count_min:
                resp_ok += 1
            else:
                fail(case.case_id, "missing_dev_resp", "Developer responsibility missing.")

        # Timeline, unsupported token, & factual checks
        case_unsupported = False
        if case.expected_timeline_substring and (
            case.expected_timeline_substring.lower() not in brief.timeline.lower()
        ):
            case_unsupported = True
            fail(
                case.case_id,
                "timeline_mismatch",
                f"Expected '{case.expected_timeline_substring}' in '{brief.timeline}'.",
            )

        document_content = {
            "overview": brief.overview,
            "project_objectives": brief.project_objectives,
            "target_users": brief.target_users,
            "timeline": brief.timeline,
            "confirmed_deliverables": [
                d.model_dump(mode="json") for d in brief.confirmed_deliverables
            ],
            "preliminary_deliverables": [
                d.model_dump(mode="json") for d in brief.preliminary_deliverables
            ],
            "functional_requirements": [
                r.model_dump(mode="json") for r in brief.functional_requirements
            ],
            "non_functional_requirements": [
                r.model_dump(mode="json") for r in brief.non_functional_requirements
            ],
            "technical_constraints": [
                c.model_dump(mode="json") for c in brief.technical_constraints
            ],
            "client_responsibilities": [
                r.model_dump(mode="json") for r in brief.client_responsibilities
            ],
            "developer_responsibilities": [
                r.model_dump(mode="json") for r in brief.developer_responsibilities
            ],
            "explicit_exclusions": [e.model_dump(mode="json") for e in brief.explicit_exclusions],
            "tentative_future_scope": [
                t.model_dump(mode="json") for t in brief.tentative_future_scope
            ],
            "unresolved_decisions": [
                d.model_dump(mode="json") for d in brief.unresolved_decisions
            ],
            "assumptions_and_proposals": [
                p.model_dump(mode="json") for p in brief.assumptions_and_proposals
            ],
        }
        serialized = json.dumps(document_content)
        for bad in case.forbidden_substrings:
            if bad.lower() in serialized.lower():
                case_unsupported = True
                fail(case.case_id, "unsupported_content", f"Forbidden token '{bad}' appeared.")

        if (
            case.expected_ai_wording_used is not None
            and brief.ai_wording_used != case.expected_ai_wording_used
        ):
            fail(
                case.case_id,
                "ai_wording_guard_mismatch",
                f"Expected ai_wording_used={case.expected_ai_wording_used}, got "
                f"{brief.ai_wording_used}.",
            )

        if case_unsupported:
            unsupported_hits += 1
        else:
            factual_ok += 1

        if (
            len(brief.section_blocks) >= 12
            and brief.title
            and brief.template_version
            and brief.quality_report is not None
            and brief.traceability_report is not None
            and brief.document is not None
        ):
            structural_ok += 1
        else:
            fail(case.case_id, "structural_incomplete", "Missing section blocks or metadata.")

        render_checks += 1
        if (
            brief.document is not None
            and brief.title in brief.document.markdown_preview
            and brief.title in brief.document.plain_text_preview
            and brief.brief_id not in brief.document.markdown_preview
            and brief.brief_id not in brief.document.plain_text_preview
        ):
            render_ok += 1
        else:
            fail(case.case_id, "render_inconsistency", "Rendered preview mismatched or leaked IDs.")

    # Verify real edit-persistence reliability on BriefStore + BriefService optimistic update path
    brief_store = InMemoryBriefStore()
    sample_brief = (
        await BriefGenerationEngine(None).run(
            BriefGenerationInput(
                project_id="PROJ-EDIT",
                title="Edit Reliability Check",
                sources=cases[0].sources,
                requirements=cases[0].requirements,
                evidence=cases[0].evidence,
            )
        )
    ).brief
    saved = await brief_store.save_brief("user_eval", sample_brief)
    updated = await brief_store.update_brief(
        owner_id="user_eval",
        project_id="PROJ-EDIT",
        brief=saved.model_copy(
            update={
                "overview": "Edited draft narrative.",
                "revision": saved.revision + 1,
                "manual_edit_fields": ["overview"],
            }
        ),
        expected_revision=saved.revision,
    )
    reloaded = await brief_store.get_brief("user_eval", "PROJ-EDIT", saved.brief_id)
    v2 = (
        await BriefGenerationEngine(None).run(
            BriefGenerationInput(
                project_id="PROJ-EDIT",
                title="Edit Reliability Check",
                sources=cases[0].sources,
                requirements=cases[0].requirements,
                evidence=cases[0].evidence,
                version=2,
                parent_brief_id=saved.brief_id,
                manual_edit_fields=["overview"],
            )
        )
    ).brief
    comp = compare_brief_versions(updated, v2)
    edit_reliable = (
        1.0
        if (
            reloaded is not None
            and reloaded.overview == "Edited draft narrative."
            and reloaded.revision == updated.revision == 2
        )
        else 0.0
    )
    version_ok = (
        1.0
        if (
            comp.old_version == 1
            and comp.new_version == 2
            and "overview" in comp.affected_manual_edits
        )
        else 0.0
    )
    precision = 1.0 if approved_output_total == 0 else round(approved_tp / approved_output_total, 4)
    omission = (
        0.0
        if expected_approved_total == 0
        else round(
            max(expected_approved_total - approved_tp, 0) / expected_approved_total, 4
        )
    )

    return BriefQualityReport(
        provider="mock",
        model="mock-deterministic-v1",
        template_version="brief-template-v2",
        prompt_version="brief-wording-v1",
        dataset_version=BRIEF_DATASET_VERSION,
        total_cases=total_cases,
        holdout_cases=holdout_cases,
        factual_support=round(factual_ok / max(total_cases, 1), 4),
        deliverable_eligibility_accuracy=round(deliverable_ok / max(deliverable_checks, 1), 4),
        unsupported_content_rate=round(unsupported_hits / max(total_cases, 1), 4),
        exclusion_preservation=round(exclusion_preserved / max(exclusion_expected, 1), 4),
        pending_decision_coverage=round(pending_covered / max(pending_expected, 1), 4),
        responsibility_accuracy=round(resp_ok / max(resp_checks, 1), 4),
        approval_safeguard_violations=approval_violations,
        structural_completeness=round(structural_ok / max(total_cases, 1), 4),
        edit_persistence_reliability=edit_reliable,
        deliverable_precision=precision,
        deliverable_omission_rate=omission,
        version_consistency=version_ok,
        rendering_consistency=round(render_ok / max(render_checks, 1), 4),
        rejected_hallucinations_caught=rejected_hallucinations,
        failure_categories=failure_categories,
        case_failures=case_failures,
    )


def main() -> None:
    report = asyncio.run(evaluate_brief_dataset())
    print(json.dumps(report.model_dump(mode="json"), indent=2))


if __name__ == "__main__":
    main()
