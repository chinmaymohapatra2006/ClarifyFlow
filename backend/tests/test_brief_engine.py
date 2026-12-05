"""Unit tests for Engine 4 BriefGenerationEngine, 10-rule deliverables filter, & eval."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.engines.brief import BriefGenerationEngine, BriefGenerationInput
from app.engines.brief_document import (
    BriefDocumentBuilder,
    BriefMarkdownRenderer,
    BriefPlainTextRenderer,
)
from app.engines.brief_quality import evaluate_brief_quality
from app.providers import AIProviderKind, AIProviderManager, MockProvider
from app.providers.structured_output import (
    to_gemini_response_schema,
    to_groq_strict_json_schema,
)
from app.schemas.brief import (
    BriefUpdateRequest,
    LLMBriefWordingResponse,
    ProjectBrief,
)
from app.schemas.enums import (
    ApprovalState,
    ClientConfirmationState,
    DecisionOwner,
    EvidenceOrigin,
    EvidenceVerificationStatus,
    RequirementClassification,
    ReviewStatus,
    ScopeType,
    SourceType,
)
from app.schemas.evidence import EvidenceRecord
from app.schemas.requirement import RequirementRecord
from app.schemas.source import SourceRecord
from app.services.deliverables_filter import evaluate_brief_deliverables
from fixtures.brief_dataset import BRIEF_DATASET_VERSION
from fixtures.brief_eval import evaluate_brief_dataset


def test_brief_schemas_compile_and_reject_protected_mutations() -> None:
    assert to_gemini_response_schema(LLMBriefWordingResponse)["type"] == "OBJECT"
    assert to_groq_strict_json_schema(LLMBriefWordingResponse)["additionalProperties"] is False

    with pytest.raises(ValidationError):
        ProjectBrief(
            project_id="P-1",
            title="Store",
            approval_state=ApprovalState.APPROVED,
        )

    for bad_field in ("approval_state", "confirmed_deliverables", "explicit_exclusions"):
        with pytest.raises(ValidationError):
            BriefUpdateRequest.model_validate({"expected_revision": 1, bad_field: "tamper"})


def test_strict_deliverable_filter_enforces_all_10_exclusion_conditions() -> None:
    now = datetime.now(UTC)
    s_direct = SourceRecord(
        source_id="S-DIRECT",
        project_id="P-1",
        source_type=SourceType.WRITTEN_MESSAGE,
        content="Catalog, Cart, Dashboard, Future Blog, No Loyalty, Photos, Recommend Stripe.",
        entered_by="client",
        evidence_origin=EvidenceOrigin.CLIENT_DIRECT,
        client_confirmation=ClientConfirmationState.CLIENT_APPROVED,
        created_at=now,
    )
    s_notes = SourceRecord(
        source_id="S-NOTES",
        project_id="P-1",
        source_type=SourceType.PHONE_CALL_NOTES,
        content="Filters mentioned on phone call.",
        entered_by="freelancer",
        evidence_origin=EvidenceOrigin.FREELANCER_MEETING_NOTES,
        client_confirmation=ClientConfirmationState.UNVERIFIED,
        created_at=now,
    )
    sources = {"S-DIRECT": s_direct, "S-NOTES": s_notes}

    evidence = {
        "E-OK": EvidenceRecord(
            evidence_id="E-OK",
            requirement_id="R-APPROVED",
            source_id="S-DIRECT",
            quoted_text="Catalog",
            verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
        ),
        "E-PRE": EvidenceRecord(
            evidence_id="E-PRE",
            requirement_id="R-UNAPPROVED",
            source_id="S-DIRECT",
            quoted_text="Cart",
            verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
        ),
        "E-NOTES": EvidenceRecord(
            evidence_id="E-NOTES",
            requirement_id="R-NOTES",
            source_id="S-NOTES",
            quoted_text="Filters",
            verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
        ),
        "E-BAD": EvidenceRecord(
            evidence_id="E-BAD",
            requirement_id="R-BAD-EV",
            source_id="S-DIRECT",
            quoted_text="Missing quote",
            verification_status=EvidenceVerificationStatus.QUOTE_NOT_FOUND,
        ),
    }

    reqs = [
        RequirementRecord(
            requirement_id="R-APPROVED",
            project_id="P-1",
            title="Product catalog",
            description="Catalog.",
            category="functional",
            classification=RequirementClassification.CONFIRMED,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            approval_state=ApprovalState.APPROVED,
            review_status=ReviewStatus.REVIEWED,
            evidence_ids=["E-OK"],
        ),
        RequirementRecord(
            requirement_id="R-UNAPPROVED",
            project_id="P-1",
            title="Shopping cart",
            description="Cart.",
            category="functional",
            classification=RequirementClassification.CONFIRMED,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            approval_state=ApprovalState.NOT_APPROVED,
            review_status=ReviewStatus.PENDING_REVIEW,
            evidence_ids=["E-PRE"],
        ),
        RequirementRecord(
            requirement_id="R-NOTES",
            project_id="P-1",
            title="Color filters",
            description="Filters.",
            category="functional",
            classification=RequirementClassification.CONFIRMED,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            approval_state=ApprovalState.APPROVED,
            review_status=ReviewStatus.REVIEWED,
            evidence_ids=["E-NOTES"],
        ),
        RequirementRecord(
            requirement_id="R-UNCLEAR",
            project_id="P-1",
            title="Fast dashboard",
            description="Dashboard.",
            category="functional",
            classification=RequirementClassification.UNCLEAR,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            approval_state=ApprovalState.APPROVED,
            review_status=ReviewStatus.REVIEWED,
            evidence_ids=["E-OK"],
        ),
        RequirementRecord(
            requirement_id="R-MISSING",
            project_id="P-1",
            title="Hosting choice",
            description="Missing hosting.",
            category="constraint",
            classification=RequirementClassification.MISSING,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
        ),
        RequirementRecord(
            requirement_id="R-TENTATIVE",
            project_id="P-1",
            title="Future blog",
            description="Blog later.",
            category="tentative",
            classification=RequirementClassification.CONFIRMED,
            scope_type=ScopeType.TENTATIVE_IDEA,
            approval_state=ApprovalState.APPROVED,
            review_status=ReviewStatus.REVIEWED,
            evidence_ids=["E-OK"],
        ),
        RequirementRecord(
            requirement_id="R-EXCLUDED",
            project_id="P-1",
            title="No loyalty",
            description="Exclude loyalty.",
            category="exclusion",
            classification=RequirementClassification.CONFIRMED,
            scope_type=ScopeType.EXPLICIT_EXCLUSION,
            approval_state=ApprovalState.APPROVED,
            review_status=ReviewStatus.REVIEWED,
            evidence_ids=["E-OK"],
        ),
        RequirementRecord(
            requirement_id="R-DEVPROP",
            project_id="P-1",
            title="Stripe recommendation",
            description="Developer recommends Stripe.",
            category="functional",
            classification=RequirementClassification.CONFIRMED,
            scope_type=ScopeType.DEVELOPER_PROPOSAL,
            decision_owner=DecisionOwner.DEVELOPER_PROPOSES,
            approval_state=ApprovalState.AWAITING_APPROVAL,
            evidence_ids=["E-OK"],
        ),
        RequirementRecord(
            requirement_id="R-BAD-EV",
            project_id="P-1",
            title="Bad quote",
            description="Bad quote.",
            category="functional",
            classification=RequirementClassification.CONFIRMED,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            approval_state=ApprovalState.APPROVED,
            review_status=ReviewStatus.REVIEWED,
            evidence_ids=["E-BAD"],
        ),
        RequirementRecord(
            requirement_id="R-STALE",
            project_id="P-1",
            title="Stale req",
            description="Stale.",
            category="functional",
            classification=RequirementClassification.CONFIRMED,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            approval_state=ApprovalState.APPROVED,
            review_status=ReviewStatus.REVIEWED,
            evidence_ids=["E-OK"],
        ),
        RequirementRecord(
            requirement_id="R-CONFLICT",
            project_id="P-1",
            title="Conflicted pages",
            description="Five vs six.",
            category="deliverable",
            classification=RequirementClassification.CONFIRMED,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            approval_state=ApprovalState.APPROVED,
            review_status=ReviewStatus.REVIEWED,
            evidence_ids=["E-OK"],
            has_conflict=True,
        ),
        RequirementRecord(
            requirement_id="R-CLIENT-RESP",
            project_id="P-1",
            title="Client photos",
            description="Client provides photos.",
            category="responsibility",
            classification=RequirementClassification.CONFIRMED,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            approval_state=ApprovalState.APPROVED,
            review_status=ReviewStatus.REVIEWED,
            evidence_ids=["E-OK"],
        ),
    ]

    result = evaluate_brief_deliverables(
        reqs,
        evidence,
        sources,
        stale_req_ids={"R-STALE"},
        client_responsibility_req_ids={"R-CLIENT-RESP"},
    )

    assert [d.requirement_id for d in result.confirmed_deliverables] == ["R-APPROVED"]
    assert {d.requirement_id for d in result.pending_verification_deliverables} == {
        "R-UNAPPROVED",
        "R-NOTES",
    }
    excluded = set(result.excluded_requirement_ids)
    assert {
        "R-UNCLEAR",
        "R-MISSING",
        "R-TENTATIVE",
        "R-EXCLUDED",
        "R-DEVPROP",
        "R-BAD-EV",
        "R-STALE",
        "R-CONFLICT",
        "R-CLIENT-RESP",
    }.issubset(excluded)


def test_deterministic_engine_handles_ai_provider_failure_cleanly() -> None:
    now = datetime.now(UTC)
    src = SourceRecord(
        source_id="S-1",
        project_id="P-FAIL",
        source_type=SourceType.WRITTEN_MESSAGE,
        content="Need an event landing page within two weeks.",
        entered_by="client",
        created_at=now,
    )
    req = RequirementRecord(
        requirement_id="R-1",
        project_id="P-FAIL",
        title="Event landing page",
        description="Build event landing page.",
        category="deliverable",
        classification=RequirementClassification.CONFIRMED,
        scope_type=ScopeType.POSITIVE_REQUIREMENT,
        evidence_ids=["E-1"],
    )
    ev = EvidenceRecord(
        evidence_id="E-1",
        requirement_id="R-1",
        source_id="S-1",
        quoted_text="event landing page",
        verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
    )

    async def verify() -> None:
        # Pure deterministic run without AI provider
        det_out = await BriefGenerationEngine(None).run(
            BriefGenerationInput(
                project_id="P-FAIL",
                title="Event Site",
                project_category="ui_ux_graphic_design",
                sources=[src],
                requirements=[req],
                evidence=[ev],
            )
        )
        assert det_out.brief.ai_wording_used is False
        assert det_out.brief.template_id == "design_handoff"
        assert "within two weeks" in det_out.brief.timeline.lower()

        # Unavailable provider degrades safely without failing generation
        bad_mgr = AIProviderManager(
            providers={AIProviderKind.MOCK: MockProvider(scenario="unavailable")},
            primary_provider=AIProviderKind.MOCK,
            mock_mode=True,
            max_retries=0,
            base_backoff_seconds=0.0,
        )
        fallback_out = await BriefGenerationEngine(bad_mgr).run(
            BriefGenerationInput(
                project_id="P-FAIL",
                title="Event Site",
                sources=[src],
                requirements=[req],
                evidence=[ev],
                use_ai_wording=True,
            )
        )
        assert fallback_out.brief.ai_wording_used is False
        assert any(
            "deterministic wording retained" in w.lower()
            for w in fallback_out.brief.warnings
        )

    asyncio.run(verify())


def test_brief_quality_validator_and_traceability_report() -> None:
    now = datetime.now(UTC)
    src = SourceRecord(
        source_id="S-QV",
        project_id="P-QV",
        source_type=SourceType.WRITTEN_MESSAGE,
        content="Customers view order status online. Exclude affiliate links.",
        entered_by="client",
        evidence_origin=EvidenceOrigin.CLIENT_DIRECT,
        client_confirmation=ClientConfirmationState.CLIENT_APPROVED,
        created_at=now,
    )
    req = RequirementRecord(
        requirement_id="R-ORD",
        project_id="P-QV",
        title="Order status view",
        description="Customers view order status.",
        category="functional",
        classification=RequirementClassification.CONFIRMED,
        scope_type=ScopeType.POSITIVE_REQUIREMENT,
        approval_state=ApprovalState.NOT_APPROVED,
        evidence_ids=["E-ORD"],
    )
    ev = EvidenceRecord(
        evidence_id="E-ORD",
        requirement_id="R-ORD",
        source_id="S-QV",
        quoted_text="view order status online",
        verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
    )

    out = asyncio.run(
        BriefGenerationEngine(None).run(
            BriefGenerationInput(
                project_id="P-QV",
                title="Order Tracker",
                sources=[src],
                requirements=[req],
                evidence=[ev],
            )
        )
    )
    brief = out.brief
    assert brief.quality_report is not None
    assert brief.quality_report.is_structurally_valid is True
    assert brief.quality_report.summary.blocking_count == 0
    assert brief.quality_report.summary.preliminary_deliverables_count == 1
    assert brief.traceability_report is not None
    assert brief.traceability_report.total_claims >= 1
    assert brief.traceability_report.supported_claims >= 1

    # Tampered deliverable missing approval & evidence fails blocking check cleanly
    tampered = brief.model_copy(
        update={
            "confirmed_deliverables": [
                brief.preliminary_deliverables[0].model_copy(
                    update={"approval_state": ApprovalState.NOT_APPROVED, "evidence_ids": []}
                )
            ]
        }
    )
    bad_report = evaluate_brief_quality(
        tampered,
        sources_by_id={src.source_id: src},
        evidence_by_id={ev.evidence_id: ev},
        valid_requirement_ids={"R-ORD"},
    )
    assert bad_report.is_structurally_valid is False
    assert bad_report.summary.blocking_count >= 1
    assert any(issue.severity == "blocking" for issue in bad_report.issues)


def test_deduplication_merges_multi_source_evidence_but_preserves_conflicts() -> None:
    now = datetime.now(UTC)
    src_a = SourceRecord(
        source_id="SRC-A",
        project_id="P-DEDUP",
        source_type=SourceType.WRITTEN_MESSAGE,
        content="Catalog browsing and five pages.",
        entered_by="client",
        client_confirmation=ClientConfirmationState.CLIENT_STATED,
        created_at=now,
    )
    src_b = SourceRecord(
        source_id="SRC-B",
        project_id="P-DEDUP",
        source_type=SourceType.EMAIL,
        content="Product catalog browsing plus six pages.",
        entered_by="client",
        client_confirmation=ClientConfirmationState.CLIENT_STATED,
        created_at=now,
    )
    reqs = [
        RequirementRecord(
            requirement_id="R-DUP-1",
            project_id="P-DEDUP",
            title="Product catalog",
            description="Browse catalog products.",
            category="functional",
            classification=RequirementClassification.CONFIRMED,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            evidence_ids=["E-A"],
        ),
        RequirementRecord(
            requirement_id="R-DUP-2",
            project_id="P-DEDUP",
            title="Product catalog",
            description="Browse catalog products.",
            category="functional",
            classification=RequirementClassification.CONFIRMED,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            evidence_ids=["E-B"],
        ),
        RequirementRecord(
            requirement_id="R-CF-1",
            project_id="P-DEDUP",
            title="Page count",
            description="Five pages.",
            category="deliverable",
            classification=RequirementClassification.UNCLEAR,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            has_conflict=True,
            evidence_ids=["E-C1"],
        ),
        RequirementRecord(
            requirement_id="R-CF-2",
            project_id="P-DEDUP",
            title="Page count",
            description="Six pages.",
            category="deliverable",
            classification=RequirementClassification.UNCLEAR,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            has_conflict=True,
            evidence_ids=["E-C2"],
        ),
    ]
    evs = [
        EvidenceRecord(
            evidence_id="E-A",
            requirement_id="R-DUP-1",
            source_id="SRC-A",
            quoted_text="Catalog browsing",
            verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
        ),
        EvidenceRecord(
            evidence_id="E-B",
            requirement_id="R-DUP-2",
            source_id="SRC-B",
            quoted_text="Product catalog browsing",
            verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
        ),
        EvidenceRecord(
            evidence_id="E-C1",
            requirement_id="R-CF-1",
            source_id="SRC-A",
            quoted_text="five pages",
            verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
        ),
        EvidenceRecord(
            evidence_id="E-C2",
            requirement_id="R-CF-2",
            source_id="SRC-B",
            quoted_text="six pages",
            verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
        ),
    ]

    out = asyncio.run(
        BriefGenerationEngine(None).run(
            BriefGenerationInput(
                project_id="P-DEDUP",
                title="Store Dedupe",
                sources=[src_a, src_b],
                requirements=reqs,
                evidence=evs,
            )
        )
    )
    brief = out.brief
    assert len(brief.functional_requirements) == 1
    assert set(brief.functional_requirements[0].evidence_ids) == {"E-A", "E-B"}
    assert set(brief.functional_requirements[0].source_ids) == {"SRC-A", "SRC-B"}
    assert len(brief.pending_scope) == 2


def test_document_ast_and_renderers_markdown_plaintext_consistency() -> None:
    now = datetime.now(UTC)
    src = SourceRecord(
        source_id="S-AST",
        project_id="P-AST",
        title="Café Storefront Notes",
        source_type=SourceType.WRITTEN_MESSAGE,
        content="Browse café menu items and pay at pickup.",
        entered_by="client",
        evidence_origin=EvidenceOrigin.CLIENT_DIRECT,
        client_confirmation=ClientConfirmationState.CLIENT_APPROVED,
        created_at=now,
    )
    reqs = [
        RequirementRecord(
            requirement_id="R-AST-1",
            project_id="P-AST",
            title="Approved catalog — Café",
            description="Show <script>safe</script> menu items.",
            category="functional",
            classification=RequirementClassification.CONFIRMED,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            approval_state=ApprovalState.APPROVED,
            review_status=ReviewStatus.REVIEWED,
            evidence_ids=["E-AST-1"],
        ),
        RequirementRecord(
            requirement_id="R-AST-2",
            project_id="P-AST",
            title="Pending filter",
            description="Filter drinks by roast.",
            category="functional",
            classification=RequirementClassification.CONFIRMED,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            approval_state=ApprovalState.NOT_APPROVED,
            evidence_ids=["E-AST-1"],
        ),
    ]
    ev = EvidenceRecord(
        evidence_id="E-AST-1",
        requirement_id="R-AST-1",
        source_id="S-AST",
        quoted_text="café menu items",
        verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
    )

    out = asyncio.run(
        BriefGenerationEngine(None).run(
            BriefGenerationInput(
                project_id="P-AST",
                title="Atelier Café",
                sources=[src],
                requirements=reqs,
                evidence=[ev],
            )
        )
    )
    doc = BriefDocumentBuilder.build(out.brief, sources_by_id={src.source_id: src})
    md = BriefMarkdownRenderer.render(doc)
    txt = BriefPlainTextRenderer.render(doc)

    assert doc.document_version == "brief-doc-v1"
    assert len(doc.sections) >= 12
    assert "Atelier Café" in md and "Atelier Café" in txt
    assert "<script>" not in md and "<script>" not in txt
    assert "Show safe menu items." in md
    assert "Client Approved" in md and "Client Approved" in txt
    assert "Awaiting Approval" in md and "Awaiting Approval" in txt
    assert out.brief.brief_id not in md and out.brief.brief_id not in txt
    assert "R-AST-" not in md and "E-AST-" not in txt


def test_ai_wording_rejects_platform_and_client_responsibility_transfer() -> None:
    now = datetime.now(UTC)
    src = SourceRecord(
        source_id="S-SAFE",
        project_id="P-SAFE",
        source_type=SourceType.WRITTEN_MESSAGE,
        content="Build a bakery website. I will provide product photos.",
        entered_by="client",
        created_at=now,
    )
    reqs = [
        RequirementRecord(
            requirement_id="R-PHOTO",
            project_id="P-SAFE",
            title="Product photos",
            description="Client will provide product photos.",
            category="responsibility",
            classification=RequirementClassification.CONFIRMED,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            evidence_ids=["E-PH"],
        ),
        RequirementRecord(
            requirement_id="R-MENU",
            project_id="P-SAFE",
            title="Bakery website",
            description="Public bakery website.",
            category="functional",
            classification=RequirementClassification.CONFIRMED,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            evidence_ids=["E-MN"],
        ),
    ]
    evs = [
        EvidenceRecord(
            evidence_id="E-PH",
            requirement_id="R-PHOTO",
            source_id="S-SAFE",
            quoted_text="I will provide product photos",
            verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
        ),
        EvidenceRecord(
            evidence_id="E-MN",
            requirement_id="R-MENU",
            source_id="S-SAFE",
            quoted_text="bakery website",
            verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
        ),
    ]

    bad_mgr = AIProviderManager(
        providers={
            AIProviderKind.MOCK: MockProvider(
                fixtures={
                    "brief_wording_polish": {
                        "improved_overview": (
                            "Build native iOS Android bakery website. "
                            "Developer will photograph and upload all photos."
                        ),
                        "improved_objectives": ["Launch Blockchain checkout"],
                        "improved_timeline_summary": "To be confirmed.",
                        "notes": [],
                    }
                }
            )
        },
        primary_provider=AIProviderKind.MOCK,
        mock_mode=True,
        base_backoff_seconds=0.0,
    )
    out = asyncio.run(
        BriefGenerationEngine(bad_mgr).run(
            BriefGenerationInput(
                project_id="P-SAFE",
                title="Bakery Site",
                sources=[src],
                requirements=reqs,
                evidence=evs,
                use_ai_wording=True,
            )
        )
    )
    assert out.brief.ai_wording_used is False
    assert len(out.brief.rejected_wording_attempts) >= 1
    assert "ios" not in out.brief.overview.lower()
    assert "developer will photograph" not in out.brief.overview.lower()


def test_brief_evaluation_harness_40_cases() -> None:
    report = asyncio.run(evaluate_brief_dataset())
    assert report.dataset_version == BRIEF_DATASET_VERSION
    assert report.template_version == "brief-template-v2"
    assert report.total_cases == 40
    assert report.holdout_cases == 7
    assert report.factual_support == 1.0
    assert report.deliverable_eligibility_accuracy == 1.0
    assert report.deliverable_precision == 1.0
    assert report.deliverable_omission_rate == 0.0
    assert report.unsupported_content_rate == 0.0
    assert report.exclusion_preservation == 1.0
    assert report.pending_decision_coverage == 1.0
    assert report.responsibility_accuracy == 1.0
    assert report.approval_safeguard_violations == 0
    assert report.structural_completeness == 1.0
    assert report.edit_persistence_reliability == 1.0
    assert report.version_consistency == 1.0
    assert report.rendering_consistency == 1.0
    assert report.rejected_hallucinations_caught >= 2
    assert report.failure_categories == {}
