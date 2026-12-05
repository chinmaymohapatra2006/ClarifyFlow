"""Unit and negative tests for ClarifyFlow domain validation utilities and fixtures."""

from datetime import UTC, datetime

from app.schemas import (
    ApprovalState,
    ClientConfirmationState,
    DecisionOwner,
    DecisionRecord,
    DeveloperProposal,
    EvidenceOrigin,
    EvidenceRecord,
    EvidenceVerificationStatus,
    RequirementClassification,
    RequirementRecord,
    ScopeType,
    SourceRecord,
    SourceType,
)
from app.services import (
    filter_confirmed_deliverables,
    validate_decision_record,
    validate_developer_proposal,
    validate_requirement_record,
    validate_source_record,
    verify_evidence_record,
)
from fixtures.discovery_scenarios import build_clothing_store_project_fixture


def test_source_validation_flags_unverified_call_notes() -> None:
    source = SourceRecord(
        source_id="SRC-CALL",
        project_id="PROJ-1",
        source_type=SourceType.PHONE_CALL_NOTES,
        content="Client said the project requires five pages.",
        entered_by="freelancer",
        evidence_origin=EvidenceOrigin.FREELANCER_MEETING_NOTES,
        client_confirmation=ClientConfirmationState.UNVERIFIED,
        created_at=datetime.now(UTC),
    )

    result = validate_source_record(source)
    assert result.is_valid is True
    assert result.is_client_verified is False
    assert any("unverified" in w.lower() for w in result.warnings)


def test_source_validation_rejects_meeting_notes_claiming_client_direct() -> None:
    source = SourceRecord(
        source_id="SRC-CALL-BAD",
        project_id="PROJ-1",
        source_type=SourceType.VIRTUAL_MEETING_NOTES,
        content="Client wants SSO.",
        entered_by="freelancer",
        evidence_origin=EvidenceOrigin.CLIENT_DIRECT,
        created_at=datetime.now(UTC),
    )

    result = validate_source_record(source)
    assert result.is_valid is False
    assert result.is_client_verified is False


def test_evidence_verification_exact_unicode_and_offsets() -> None:
    text = "Build an online store — support € and ₹ payments."
    source = SourceRecord(
        source_id="SRC-UNI",
        project_id="PROJ-1",
        source_type=SourceType.WRITTEN_MESSAGE,
        content=text,
        entered_by="client",
        created_at=datetime.now(UTC),
    )
    quote = "support € and ₹ payments"
    start = text.index(quote)
    end = start + len(quote)

    evidence = EvidenceRecord(
        evidence_id="EVD-UNI",
        requirement_id="REQ-1",
        source_id="SRC-UNI",
        quoted_text=quote,
        start_offset=start,
        end_offset=end,
    )

    result = verify_evidence_record(evidence, {"SRC-UNI": source})
    assert result.is_valid is True
    assert result.status == EvidenceVerificationStatus.VERIFIED_EXACT_MATCH
    assert "not semantic correctness" in result.semantic_caveat.lower()


def test_evidence_verification_rejects_missing_source_and_mismatches() -> None:
    source = SourceRecord(
        source_id="SRC-1",
        project_id="PROJ-1",
        source_type=SourceType.EMAIL,
        content="We need user login.",
        entered_by="client",
        created_at=datetime.now(UTC),
    )

    missing_src = verify_evidence_record(
        EvidenceRecord(
            evidence_id="EVD-1",
            requirement_id="REQ-1",
            source_id="SRC-DOES-NOT-EXIST",
            quoted_text="user login",
        ),
        {"SRC-1": source},
    )
    assert missing_src.is_valid is False
    assert missing_src.status == EvidenceVerificationStatus.MISSING_SOURCE
    assert missing_src.requires_human_review is True

    quote_missing = verify_evidence_record(
        EvidenceRecord(
            evidence_id="EVD-2",
            requirement_id="REQ-1",
            source_id="SRC-1",
            quoted_text="blockchain wallet",
        ),
        {"SRC-1": source},
    )
    assert quote_missing.is_valid is False
    assert quote_missing.status == EvidenceVerificationStatus.QUOTE_NOT_FOUND

    bad_offset = verify_evidence_record(
        EvidenceRecord(
            evidence_id="EVD-3",
            requirement_id="REQ-1",
            source_id="SRC-1",
            quoted_text="user login",
            start_offset=0,
            end_offset=5,
        ),
        {"SRC-1": source},
    )
    assert bad_offset.is_valid is False
    assert bad_offset.status == EvidenceVerificationStatus.OFFSET_MISMATCH


def test_missing_requirement_cannot_carry_fabricated_evidence() -> None:
    source = SourceRecord(
        source_id="SRC-1",
        project_id="PROJ-1",
        source_type=SourceType.EMAIL,
        content="We need online payments.",
        entered_by="client",
        created_at=datetime.now(UTC),
    )
    missing_req = RequirementRecord(
        requirement_id="REQ-MISS",
        project_id="PROJ-1",
        title="Payment gateway",
        description="No provider selected.",
        category="integration",
        classification=RequirementClassification.MISSING,
        evidence_ids=["EVD-FAB"],
    )

    req_validation = validate_requirement_record(missing_req)
    assert req_validation.is_valid is False

    ev_validation = verify_evidence_record(
        EvidenceRecord(
            evidence_id="EVD-FAB",
            requirement_id="REQ-MISS",
            source_id="SRC-1",
            quoted_text="online payments",
        ),
        {"SRC-1": source},
        {"REQ-MISS": missing_req},
    )
    assert ev_validation.is_valid is False
    assert ev_validation.status == EvidenceVerificationStatus.NOT_APPLICABLE_MISSING_REQUIREMENT


def test_developer_proposal_cannot_be_approved_without_explicit_client_approval() -> None:
    proposal = DeveloperProposal(
        proposal_id="PROP-1",
        requirement_id="REQ-1",
        proposed_solution="Stripe Checkout",
        proposed_by="developer",
        approval_state=ApprovalState.APPROVED,
    )
    res_unverified = validate_developer_proposal(proposal, has_explicit_client_approval=False)
    assert res_unverified.is_valid is False

    decision = DecisionRecord(
        decision_id="DEC-1",
        requirement_id="REQ-1",
        decision_owner=DecisionOwner.DEVELOPER_PROPOSES,
        proposed_solution="Stripe Checkout",
        approval_state=ApprovalState.APPROVED,
        origin_of_decision=EvidenceOrigin.AI_PROPOSED,
    )
    dec_unverified = validate_decision_record(decision, has_explicit_client_approval=False)
    assert dec_unverified.is_valid is False


def test_confirmed_deliverables_filter_enforces_strict_safeguards() -> None:
    project = build_clothing_store_project_fixture()
    sources_by_id = {s.source_id: s for s in project.sources}

    # Build verified evidence map from fixture quotes
    evidence_list = [
        EvidenceRecord(
            evidence_id="EVD-001",
            requirement_id="REQ-001",
            source_id="SRC-001",
            quoted_text="online clothing store",
            verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
        ),
        EvidenceRecord(
            evidence_id="EVD-002",
            requirement_id="REQ-002",
            source_id="SRC-001",
            quoted_text="mobile compatibility",
            verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
        ),
        EvidenceRecord(
            evidence_id="EVD-003",
            requirement_id="REQ-003",
            source_id="SRC-001",
            quoted_text="payment functionality",
            verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
        ),
        EvidenceRecord(
            evidence_id="EVD-004",
            requirement_id="REQ-004",
            source_id="SRC-001",
            quoted_text="I will supply product photos.",
            verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
        ),
        EvidenceRecord(
            evidence_id="EVD-006",
            requirement_id="REQ-007",
            source_id="SRC-002",
            quoted_text="No native mobile app needed, web only.",
            verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
        ),
        EvidenceRecord(
            evidence_id="EVD-007",
            requirement_id="REQ-008",
            source_id="SRC-002",
            quoted_text="Maybe add a blog later",
            verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
        ),
        EvidenceRecord(
            evidence_id="EVD-008",
            requirement_id="REQ-009",
            source_id="SRC-003",
            quoted_text="size and color filters",
            verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
        ),
    ]
    evidence_by_id = {e.evidence_id: e for e in evidence_list}

    # Add an unrequested AI-inferred requirement with no evidence
    unrequested = RequirementRecord(
        requirement_id="REQ-UNREQ",
        project_id="PROJ-001",
        title="Loyalty points system",
        description="AI assumed loyalty points",
        category="functional",
        classification=RequirementClassification.CONFIRMED,
        scope_type=ScopeType.POSITIVE_REQUIREMENT,
        evidence_ids=[],
    )

    result = filter_confirmed_deliverables(
        [*project.requirements, unrequested],
        evidence_by_id,
        sources_by_id,
    )

    confirmed_ids = {item.requirement_id for item in result.confirmed_deliverables}
    pending_ids = {item.requirement_id for item in result.pending_verification_deliverables}

    # Direct written positive confirmed items enter confirmed_deliverables
    assert {"REQ-001", "REQ-002", "REQ-003", "REQ-004"}.issubset(confirmed_ids)
    # Unverified call notes (REQ-009) stay out of confirmed_deliverables
    assert "REQ-009" not in confirmed_ids
    assert "REQ-009" in pending_ids
    # Excluded (REQ-007), tentative (REQ-008), missing (REQ-006), unclear (REQ-005),
    # and unrequested (REQ-UNREQ) never enter confirmed_deliverables
    for excluded_id in ("REQ-005", "REQ-006", "REQ-007", "REQ-008", "REQ-UNREQ"):
        assert excluded_id not in confirmed_ids
        assert excluded_id in result.excluded_requirement_ids
