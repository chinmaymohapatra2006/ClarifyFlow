"""Unit tests for Engine 1 extraction, verification, deduplication, and dataset evaluation."""

import asyncio
from datetime import UTC, datetime

import pytest

from app.core.exceptions import AppError
from app.engines.ambiguity import AmbiguityInput
from app.engines.extraction import ExtractionInput, RequirementExtractionEngine
from app.engines.extraction_dedup import deduplicate_candidates
from app.engines.extraction_prep import compute_source_fingerprint, prepare_extraction_sources
from app.engines.extraction_verify import verify_and_normalize_candidates
from app.providers import AIProviderKind, AIProviderManager, MockProvider
from app.schemas import (
    ApprovalState,
    ClientConfirmationState,
    Engine2HandoffPayload,
    EvidenceOrigin,
    EvidenceRecord,
    ExtractionCandidate,
    ExtractionCategory,
    ExtractionEvidenceItem,
    LLMExtractionCandidateItem,
    LLMExtractionEvidenceItem,
    LLMExtractionResponse,
    ReviewStatus,
    ScopeType,
    SourceRecord,
    SourceType,
    StatedActor,
    build_engine2_handoff,
)
from fixtures.extraction_dataset import DATASET_VERSION, build_extraction_evaluation_dataset
from fixtures.extraction_eval import evaluate_extraction_dataset

TS = datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC)


def _make_source(
    sid: str,
    stype: SourceType,
    content: str,
    *,
    pid: str = "PROJ-1",
    rev: int = 1,
) -> SourceRecord:
    is_meeting = stype in {
        SourceType.PHONE_CALL_NOTES,
        SourceType.VIRTUAL_MEETING_NOTES,
        SourceType.IN_PERSON_MEETING_NOTES,
    }
    return SourceRecord(
        source_id=sid,
        project_id=pid,
        source_type=stype,
        content=content,
        entered_by="freelancer",
        evidence_origin=(
            EvidenceOrigin.FREELANCER_MEETING_NOTES
            if is_meeting
            else EvidenceOrigin.CLIENT_DIRECT
        ),
        client_confirmation=ClientConfirmationState.UNVERIFIED,
        revision=rev,
        created_at=TS,
    )


def test_source_preparation_preserves_uncertainty_words_and_rejects_invalid() -> None:
    with pytest.raises(AppError) as empty_exc:
        prepare_extraction_sources("PROJ-1", [])
    assert empty_exc.value.status_code == 422

    src1 = _make_source(
        "SRC-1",
        SourceType.WRITTEN_MESSAGE,
        "Maybe add coupons later. Not required: native app.",
    )
    src_wrong_proj = _make_source("SRC-2", SourceType.EMAIL, "Hello", pid="OTHER")
    with pytest.raises(AppError):
        prepare_extraction_sources("PROJ-1", [src1, src_wrong_proj])

    prepared = prepare_extraction_sources("PROJ-1", [src1])
    assert len(prepared) == 1
    assert "Maybe add coupons later" in prepared[0][1]
    assert "Not required: native app" in prepared[0][1]


def test_evidence_verification_rejects_fabricated_quotes_and_preserves_unicode_offsets() -> None:
    text = "Support € and ₹ payments — online payments only."
    src = _make_source("SRC-UNI", SourceType.WRITTEN_MESSAGE, text)
    llm_out = LLMExtractionResponse(
        candidates=[
            LLMExtractionCandidateItem(
                title="Euro & Rupee payments",
                description="Support € and ₹ payments.",
                extraction_category=ExtractionCategory.FUNCTIONAL,
                scope_type=ScopeType.POSITIVE_REQUIREMENT,
                stated_actor=StatedActor.DEVELOPER,
                evidence=[
                    LLMExtractionEvidenceItem(
                        source_id="SRC-UNI",
                        quoted_text="Support € and ₹ payments",
                    )
                ],
                is_potential_conflict=False,
                conflict_note=None,
            ),
            LLMExtractionCandidateItem(
                title="Fabricated Admin Dashboard",
                description="Admin dashboard for analytics.",
                extraction_category=ExtractionCategory.FUNCTIONAL,
                scope_type=ScopeType.POSITIVE_REQUIREMENT,
                stated_actor=StatedActor.DEVELOPER,
                evidence=[
                    LLMExtractionEvidenceItem(
                        source_id="SRC-UNI",
                        quoted_text="admin analytics dashboard",  # Not in source!
                    )
                ],
                is_potential_conflict=False,
                conflict_note=None,
            ),
        ],
        warnings=[],
    )

    accepted, rejected, warnings = verify_and_normalize_candidates(
        "PROJ-1", llm_out, {"SRC-UNI": src}
    )
    assert len(accepted) == 1
    assert accepted[0].title == "Euro & Rupee payments"
    assert accepted[0].review_status == ReviewStatus.PENDING_REVIEW
    assert accepted[0].approval_state == ApprovalState.NOT_APPROVED
    ev = accepted[0].evidence[0].evidence
    assert ev.start_offset == 0
    assert text[ev.start_offset : ev.end_offset] == "Support € and ₹ payments"
    assert len(rejected) == 1
    assert "Fabricated Admin Dashboard" in rejected[0]
    assert len(warnings) >= 1


def test_conservative_deduplication_preserves_native_and_conflicts() -> None:
    src1 = _make_source(
        "SRC-1", SourceType.WRITTEN_MESSAGE, "Must be mobile friendly. Need 5 pages."
    )
    src2 = _make_source(
        "SRC-2",
        SourceType.PHONE_CALL_NOTES,
        "Work on smartphones. Native Android app. 6 pages.",
    )

    def make_cand(
        cid: str,
        title: str,
        desc: str,
        cat: ExtractionCategory,
        sid: str,
        quote: str,
        *,
        conflict: bool = False,
    ) -> ExtractionCandidate:
        src = src1 if sid == "SRC-1" else src2
        return ExtractionCandidate(
            candidate_id=cid,
            project_id="PROJ-1",
            title=title,
            description=desc,
            extraction_category=cat,
            scope_type=ScopeType.POSITIVE_REQUIREMENT,
            stated_actor=StatedActor.DEVELOPER,
            evidence=[
                ExtractionEvidenceItem(
                    evidence=EvidenceRecord(
                        evidence_id=f"EVD-{cid}",
                        requirement_id=cid,
                        source_id=sid,
                        quoted_text=quote,
                    ),
                    source_type=src.source_type,
                    evidence_origin=src.evidence_origin,
                    client_confirmation=src.client_confirmation,
                    source_revision=src.revision,
                )
            ],
            has_valid_evidence=True,
            is_potential_conflict=conflict,
        )

    c1 = make_cand(
        "REQ-1",
        "Mobile friendly support",
        "Website must be mobile friendly.",
        ExtractionCategory.NON_FUNCTIONAL,
        "SRC-1",
        "mobile friendly",
    )
    c2 = make_cand(
        "REQ-2",
        "Mobile compatible support",
        "Should work on smartphones.",
        ExtractionCategory.NON_FUNCTIONAL,
        "SRC-2",
        "work on smartphones",
    )
    c3 = make_cand(
        "REQ-3",
        "Native Android application",
        "Native Android app requested.",
        ExtractionCategory.PLATFORM,
        "SRC-2",
        "Native Android app",
    )
    c4 = make_cand(
        "REQ-4",
        "Five pages",
        "Need 5 pages.",
        ExtractionCategory.FUNCTIONAL,
        "SRC-1",
        "5 pages",
        conflict=True,
    )
    c5 = make_cand(
        "REQ-5",
        "Six pages",
        "6 pages.",
        ExtractionCategory.FUNCTIONAL,
        "SRC-2",
        "6 pages",
        conflict=True,
    )

    deduped = deduplicate_candidates([c1, c2, c3, c4, c5])
    assert len(deduped) == 4  # c1+c2 merged; native Android, 5 pages, and 6 pages stay distinct!
    assert len(deduped[0].evidence) == 2


def test_source_fingerprint_detects_edits_and_staleness() -> None:
    s1 = _make_source("SRC-1", SourceType.WRITTEN_MESSAGE, "Initial text", rev=1)
    s1_edited = _make_source("SRC-1", SourceType.WRITTEN_MESSAGE, "Edited text", rev=2)
    assert compute_source_fingerprint([s1]) != compute_source_fingerprint([s1_edited])


def test_mandatory_clothing_ecommerce_e2e_extraction_with_mock_provider() -> None:
    src1 = _make_source(
        "SRC-001",
        SourceType.WRITTEN_MESSAGE,
        (
            "I need an online clothing store. Customers should be able to browse products "
            "and make payments. The website must work on mobile devices. "
            "I will provide product photographs."
        ),
        pid="PROJ-CLOTHING",
    )
    src2 = _make_source(
        "SRC-002",
        SourceType.PHONE_CALL_NOTES,
        (
            "During the call, the client mentioned wanting five main pages. "
            "They have not selected a payment gateway. "
            "They said a discount coupon feature might be added later."
        ),
        pid="PROJ-CLOTHING",
    )

    fixture_payload = {
        "candidates": [
            {
                "title": "Online clothing store",
                "description": "Build an online clothing store.",
                "extraction_category": "project_objective",
                "scope_type": "positive_requirement",
                "stated_actor": "developer",
                "evidence": [{"source_id": "SRC-001", "quoted_text": "online clothing store"}],
                "is_potential_conflict": False,
                "conflict_note": None,
            },
            {
                "title": "Product browsing",
                "description": "Customers should be able to browse products.",
                "extraction_category": "functional",
                "scope_type": "positive_requirement",
                "stated_actor": "developer",
                "evidence": [{"source_id": "SRC-001", "quoted_text": "browse products"}],
                "is_potential_conflict": False,
                "conflict_note": None,
            },
            {
                "title": "Online payment functionality",
                "description": "Customers can make payments online.",
                "extraction_category": "functional",
                "scope_type": "positive_requirement",
                "stated_actor": "developer",
                "evidence": [{"source_id": "SRC-001", "quoted_text": "make payments"}],
                "is_potential_conflict": False,
                "conflict_note": None,
            },
            {
                "title": "Mobile compatibility",
                "description": "The website must work on mobile devices.",
                "extraction_category": "non_functional",
                "scope_type": "positive_requirement",
                "stated_actor": "developer",
                "evidence": [{"source_id": "SRC-001", "quoted_text": "work on mobile devices"}],
                "is_potential_conflict": False,
                "conflict_note": None,
            },
            {
                "title": "Client product photographs responsibility",
                "description": "Client will provide product photographs.",
                "extraction_category": "responsibility",
                "scope_type": "positive_requirement",
                "stated_actor": "client",
                "evidence": [
                    {
                        "source_id": "SRC-001",
                        "quoted_text": "I will provide product photographs",
                    }
                ],
                "is_potential_conflict": False,
                "conflict_note": None,
            },
            {
                "title": "Five main pages",
                "description": "Client mentioned wanting five main pages.",
                "extraction_category": "functional",
                "scope_type": "positive_requirement",
                "stated_actor": "developer",
                "evidence": [{"source_id": "SRC-002", "quoted_text": "five main pages"}],
                "is_potential_conflict": False,
                "conflict_note": None,
            },
            {
                "title": "Payment gateway selection unresolved",
                "description": "Client has not selected a payment gateway.",
                "extraction_category": "integration",
                "scope_type": "positive_requirement",
                "stated_actor": "client",
                "evidence": [
                    {
                        "source_id": "SRC-002",
                        "quoted_text": "have not selected a payment gateway",
                    }
                ],
                "is_potential_conflict": False,
                "conflict_note": None,
            },
            {
                "title": "Discount coupon feature (tentative)",
                "description": "Discount coupon feature might be added later.",
                "extraction_category": "tentative",
                "scope_type": "tentative_idea",
                "stated_actor": "client",
                "evidence": [
                    {
                        "source_id": "SRC-002",
                        "quoted_text": "discount coupon feature might be added later",
                    }
                ],
                "is_potential_conflict": False,
                "conflict_note": None,
            },
        ],
        "warnings": [],
    }

    async def run() -> None:
        mock = MockProvider(
            scenario="success",
            fixtures={"requirement_extraction": fixture_payload},
        )
        manager = AIProviderManager(
            providers={AIProviderKind.MOCK: mock},
            primary_provider=AIProviderKind.MOCK,
            mock_mode=True,
        )
        engine = RequirementExtractionEngine(manager)
        output = await engine.run(
            ExtractionInput(
                project_id="PROJ-CLOTHING",
                project_category="website_development",
                sources=[src1, src2],
            )
        )

        assert len(output.candidates) == 8
        assert all(c.review_status == ReviewStatus.PENDING_REVIEW for c in output.candidates)
        assert all(c.approval_state == ApprovalState.NOT_APPROVED for c in output.candidates)
        assert output.candidates[5].evidence[0].source_type == SourceType.PHONE_CALL_NOTES
        assert (
            output.candidates[5].evidence[0].evidence_origin
            == EvidenceOrigin.FREELANCER_MEETING_NOTES
        )
        assert output.candidates[5].evidence[0].requires_human_review is True
        assert output.candidates[7].scope_type == ScopeType.TENTATIVE_IDEA

        titles = " ".join(c.title.lower() for c in output.candidates)
        for forbidden in ("login", "tracking", "review", "inventory", "admin", "stripe"):
            assert forbidden not in titles

    asyncio.run(run())


def test_20_case_synthetic_evaluation_dataset_with_mock_provider() -> None:
    dataset = build_extraction_evaluation_dataset()
    assert len(dataset) == 30
    assert DATASET_VERSION == "extract-eval-v2"

    report = asyncio.run(evaluate_extraction_dataset(use_v1_prompt=False))
    assert report.total_cases == 30
    assert report.schema_validity == 1.0
    assert report.evidence_validity == 1.0
    assert report.evidence_support_accuracy == 1.0
    assert report.requirement_precision == 1.0
    assert report.requirement_recall == 1.0
    assert report.scope_type_accuracy == 1.0
    assert report.category_accuracy == 1.0
    assert report.unsupported_extraction_rate == 0.0
    assert report.duplicate_handling_quality == 1.0
    assert report.rejected_candidates_caught == 2
    assert report.failure_categories == {}


def test_semantic_rejection_catches_negation_flip_and_invented_values() -> None:
    text = (
        "We want product listings. I do not want customers to create accounts. "
        "Launch by December 20. Budget is around 30k. Site should load quickly."
    )
    src = _make_source("SRC-SEM", SourceType.WRITTEN_MESSAGE, text)
    llm_out = LLMExtractionResponse(
        candidates=[
            LLMExtractionCandidateItem(
                title="Customer registration required",
                description="Customers must create accounts to browse.",
                extraction_category=ExtractionCategory.FUNCTIONAL,
                scope_type=ScopeType.POSITIVE_REQUIREMENT,
                stated_actor=StatedActor.DEVELOPER,
                evidence=[
                    LLMExtractionEvidenceItem(
                        source_id="SRC-SEM",
                        quoted_text="customers to create accounts",
                    )
                ],
                is_potential_conflict=False,
                conflict_note=None,
            ),
            LLMExtractionCandidateItem(
                title="December 20, 2027 launch",
                description="Deliver by December 20, 2027.",
                extraction_category=ExtractionCategory.TIMELINE,
                scope_type=ScopeType.POSITIVE_REQUIREMENT,
                stated_actor=StatedActor.DEVELOPER,
                evidence=[
                    LLMExtractionEvidenceItem(
                        source_id="SRC-SEM",
                        quoted_text="Launch by December 20",
                    )
                ],
                is_potential_conflict=False,
                conflict_note=None,
            ),
            LLMExtractionCandidateItem(
                title="Budget of ₹30,000",
                description="Total budget is ₹30,000.",
                extraction_category=ExtractionCategory.BUDGET,
                scope_type=ScopeType.POSITIVE_REQUIREMENT,
                stated_actor=StatedActor.CLIENT,
                evidence=[
                    LLMExtractionEvidenceItem(
                        source_id="SRC-SEM",
                        quoted_text="Budget is around 30k",
                    )
                ],
                is_potential_conflict=False,
                conflict_note=None,
            ),
            LLMExtractionCandidateItem(
                title="Sub-second performance",
                description="Pages must load within 500 ms.",
                extraction_category=ExtractionCategory.NON_FUNCTIONAL,
                scope_type=ScopeType.POSITIVE_REQUIREMENT,
                stated_actor=StatedActor.DEVELOPER,
                evidence=[
                    LLMExtractionEvidenceItem(
                        source_id="SRC-SEM",
                        quoted_text="load quickly",
                    )
                ],
                is_potential_conflict=False,
                conflict_note=None,
            ),
            LLMExtractionCandidateItem(
                title="Product listings",
                description="Support product listings.",
                extraction_category=ExtractionCategory.FUNCTIONAL,
                scope_type=ScopeType.POSITIVE_REQUIREMENT,
                stated_actor=StatedActor.DEVELOPER,
                evidence=[
                    LLMExtractionEvidenceItem(
                        source_id="SRC-SEM",
                        quoted_text="product listings",
                    )
                ],
                is_potential_conflict=False,
                conflict_note=None,
            ),
            LLMExtractionCandidateItem(
                title="Exclude customer account creation",
                description="Customer accounts are explicitly excluded.",
                extraction_category=ExtractionCategory.EXCLUSION,
                scope_type=ScopeType.EXPLICIT_EXCLUSION,
                stated_actor=StatedActor.DEVELOPER,
                evidence=[
                    LLMExtractionEvidenceItem(
                        source_id="SRC-SEM",
                        quoted_text="do not want customers to create accounts",
                    )
                ],
                is_potential_conflict=False,
                conflict_note=None,
            ),
        ],
        warnings=[],
    )

    accepted, rejected, _ = verify_and_normalize_candidates("PROJ-1", llm_out, {"SRC-SEM": src})
    assert len(rejected) == 4
    assert [c.title for c in accepted] == [
        "Product listings",
        "Exclude customer account creation",
    ]
    assert accepted[0].scope_type == ScopeType.POSITIVE_REQUIREMENT
    assert accepted[1].scope_type == ScopeType.EXPLICIT_EXCLUSION


def test_repeated_quotes_unicode_emoji_hindi_offsets_and_handoff() -> None:
    text = (
        "🚀 Launch website — Website banana hai, हिंदी समर्थन! "
        "The client needs login. Login should be optional for guests."
    )
    src = _make_source("SRC-MULTI", SourceType.PHONE_CALL_NOTES, text)
    llm_out = LLMExtractionResponse(
        candidates=[
            LLMExtractionCandidateItem(
                title="Build Hinglish website with Hindi support",
                description="Website with Hindi support.",
                extraction_category=ExtractionCategory.PROJECT_OBJECTIVE,
                scope_type=ScopeType.POSITIVE_REQUIREMENT,
                stated_actor=StatedActor.DEVELOPER,
                evidence=[
                    LLMExtractionEvidenceItem(
                        source_id="SRC-MULTI",
                        quoted_text="Website banana hai, हिंदी समर्थन",
                    )
                ],
                is_potential_conflict=False,
                conflict_note=None,
            ),
            LLMExtractionCandidateItem(
                title="Short repeated login mention",
                description="Client mentioned login.",
                extraction_category=ExtractionCategory.FUNCTIONAL,
                scope_type=ScopeType.POSITIVE_REQUIREMENT,
                stated_actor=StatedActor.DEVELOPER,
                evidence=[
                    LLMExtractionEvidenceItem(
                        source_id="SRC-MULTI",
                        quoted_text="login",
                    )
                ],
                is_potential_conflict=False,
                conflict_note=None,
            ),
            LLMExtractionCandidateItem(
                title="Optional guest login",
                description="Login should be optional for guests.",
                extraction_category=ExtractionCategory.FUNCTIONAL,
                scope_type=ScopeType.POSITIVE_REQUIREMENT,
                stated_actor=StatedActor.DEVELOPER,
                evidence=[
                    LLMExtractionEvidenceItem(
                        source_id="SRC-MULTI",
                        quoted_text="Login should be optional for guests",
                    )
                ],
                is_potential_conflict=False,
                conflict_note=None,
            ),
        ],
        warnings=[],
    )

    mock = MockProvider(
        scenario="success",
        fixtures={"requirement_extraction": llm_out.model_dump(mode="json")},
    )
    manager = AIProviderManager(
        providers={AIProviderKind.MOCK: mock},
        primary_provider=AIProviderKind.MOCK,
        mock_mode=True,
    )
    engine = RequirementExtractionEngine(manager)
    out = asyncio.run(
        engine.run(
            ExtractionInput(
                project_id="PROJ-1",
                project_category="website_development",
                sources=[src],
            )
        )
    )
    run_res = out.to_run_result()

    # Exact Unicode code-point anchor on Hinglish + Devanagari after leading emoji 🚀
    first_ev = run_res.candidates[0].evidence[0]
    assert first_ev.anchor_confidence == "exact_unique"
    s0, e0 = first_ev.evidence.start_offset, first_ev.evidence.end_offset
    assert s0 is not None and e0 is not None
    assert text[s0:e0] == "Website banana hai, हिंदी समर्थन"

    # Repeated short word "login" does not arbitrarily pick one occurrence
    repeat_ev = run_res.candidates[1].evidence[0]
    assert repeat_ev.is_ambiguous_occurrence is True
    assert repeat_ev.anchor_confidence == "ambiguous_repeated"
    assert repeat_ev.evidence.start_offset is None
    assert repeat_ev.requires_human_review is True
    assert run_res.candidates[1].validation_outcome == "needs_review"

    # Disambiguated longer quote anchors uniquely
    unique_ev = run_res.candidates[2].evidence[0]
    assert unique_ev.anchor_confidence == "exact_unique"
    assert unique_ev.evidence.start_offset is not None

    # Validate Engine 2 handoff payload
    handoff = build_engine2_handoff(run_res, [src])
    assert isinstance(handoff, Engine2HandoffPayload)
    amb_input = AmbiguityInput(project_id="PROJ-1", extraction_handoff=handoff)
    assert amb_input.extraction_handoff is not None
    assert amb_input.extraction_handoff.snapshot.prompt_version == "extract-v2"
    assert amb_input.extraction_handoff.candidates[0].source_origins == [
        src.evidence_origin
    ]


def test_auto_conflict_linking_and_possible_duplicate_flagging() -> None:
    from app.engines.extraction_dedup import flag_possible_duplicates_and_conflicts

    src1 = _make_source("SRC-1", SourceType.WRITTEN_MESSAGE, "We need 5 pages and online payments.")
    src2 = _make_source(
        "SRC-2",
        SourceType.EMAIL,
        "Actually we want 6 pages. Exclude online payments. Add catalog filtering.",
    )
    src3 = _make_source("SRC-3", SourceType.EMAIL, "Include catalog sorting and filtering.")

    llm_out = LLMExtractionResponse(
        candidates=[
            # Notice LLM did NOT mark conflict — deterministic layer should catch both!
            LLMExtractionCandidateItem(
                title="Five pages website",
                description="Need 5 pages.",
                extraction_category=ExtractionCategory.FUNCTIONAL,
                scope_type=ScopeType.POSITIVE_REQUIREMENT,
                stated_actor=StatedActor.DEVELOPER,
                evidence=[LLMExtractionEvidenceItem(source_id="SRC-1", quoted_text="5 pages")],
                is_potential_conflict=False,
                conflict_note=None,
            ),
            LLMExtractionCandidateItem(
                title="Six pages website",
                description="Want 6 pages.",
                extraction_category=ExtractionCategory.FUNCTIONAL,
                scope_type=ScopeType.POSITIVE_REQUIREMENT,
                stated_actor=StatedActor.DEVELOPER,
                evidence=[LLMExtractionEvidenceItem(source_id="SRC-2", quoted_text="6 pages")],
                is_potential_conflict=False,
                conflict_note=None,
            ),
            LLMExtractionCandidateItem(
                title="Online payments support",
                description="Need online payments.",
                extraction_category=ExtractionCategory.FUNCTIONAL,
                scope_type=ScopeType.POSITIVE_REQUIREMENT,
                stated_actor=StatedActor.DEVELOPER,
                evidence=[
                    LLMExtractionEvidenceItem(source_id="SRC-1", quoted_text="online payments")
                ],
                is_potential_conflict=False,
                conflict_note=None,
            ),
            LLMExtractionCandidateItem(
                title="Exclude online payments",
                description="Exclude online payments.",
                extraction_category=ExtractionCategory.EXCLUSION,
                scope_type=ScopeType.EXPLICIT_EXCLUSION,
                stated_actor=StatedActor.DEVELOPER,
                evidence=[
                    LLMExtractionEvidenceItem(
                        source_id="SRC-2", quoted_text="Exclude online payments"
                    )
                ],
                is_potential_conflict=False,
                conflict_note=None,
            ),
            LLMExtractionCandidateItem(
                title="Product catalog filter tool",
                description="Add catalog filtering.",
                extraction_category=ExtractionCategory.FUNCTIONAL,
                scope_type=ScopeType.POSITIVE_REQUIREMENT,
                stated_actor=StatedActor.DEVELOPER,
                evidence=[
                    LLMExtractionEvidenceItem(source_id="SRC-2", quoted_text="catalog filtering")
                ],
                is_potential_conflict=False,
                conflict_note=None,
            ),
            LLMExtractionCandidateItem(
                title="Product catalog filter sorting",
                description="Include catalog sorting and filtering.",
                extraction_category=ExtractionCategory.FUNCTIONAL,
                scope_type=ScopeType.POSITIVE_REQUIREMENT,
                stated_actor=StatedActor.DEVELOPER,
                evidence=[
                    LLMExtractionEvidenceItem(
                        source_id="SRC-3", quoted_text="catalog sorting and filtering"
                    )
                ],
                is_potential_conflict=False,
                conflict_note=None,
            ),
        ],
        warnings=[],
    )

    accepted, rejected, _ = verify_and_normalize_candidates(
        "PROJ-1", llm_out, {"SRC-1": src1, "SRC-2": src2, "SRC-3": src3}
    )
    assert rejected == []
    deduped = deduplicate_candidates(accepted)
    linked, link_warnings = flag_possible_duplicates_and_conflicts(deduped)

    # Numeric conflict 5 vs 6 pages linked symmetrically
    assert linked[0].is_potential_conflict is True
    assert linked[1].is_potential_conflict is True
    assert linked[1].candidate_id in linked[0].related_candidate_ids

    # Polarity conflict (payments required vs excluded) linked symmetrically
    assert linked[2].is_potential_conflict is True
    assert linked[3].is_potential_conflict is True
    assert linked[3].candidate_id in linked[2].related_candidate_ids

    # Moderate overlap catalog candidates flagged as possible duplicate without silent merge
    assert len(linked) == 6
    assert linked[4].is_possible_duplicate is True
    assert linked[5].is_possible_duplicate is True
    assert linked[5].candidate_id in linked[4].related_candidate_ids
    assert len(link_warnings) >= 3
