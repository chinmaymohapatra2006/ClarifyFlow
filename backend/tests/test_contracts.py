"""Tests for ClarifyFlow shared domain data contracts."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.schemas import (
    ApprovalState,
    ClarificationQuestion,
    ClientConfirmationState,
    DecisionOwner,
    DecisionRecord,
    DeliverableItem,
    EvidenceOrigin,
    EvidenceRecord,
    PriorityLevel,
    Project,
    ProjectBrief,
    RequirementClassification,
    RequirementRecord,
    ReviewStatus,
    ScopeType,
    SourceRecord,
    SourceType,
    WorkflowStatus,
)


def test_source_record_preserves_freelancer_note_origin() -> None:
    source = SourceRecord(
        source_id="SRC-001",
        project_id="PROJ-001",
        source_type=SourceType.PHONE_CALL_NOTES,
        content="Client mentioned wanting an invoice export.",
        entered_by="freelancer",
        evidence_origin=EvidenceOrigin.FREELANCER_MEETING_NOTES,
        client_confirmation=ClientConfirmationState.UNVERIFIED,
        created_at=datetime.now(UTC),
    )

    assert source.evidence_origin == EvidenceOrigin.FREELANCER_MEETING_NOTES
    assert source.client_confirmation == ClientConfirmationState.UNVERIFIED


def test_requirement_record_separates_classification_from_approval() -> None:
    req = RequirementRecord(
        requirement_id="REQ-001",
        project_id="PROJ-001",
        title="Invoice PDF export",
        description="Export monthly invoices as PDF.",
        category="functional",
        classification=RequirementClassification.UNCLEAR,
        scope_type=ScopeType.POSITIVE_REQUIREMENT,
        evidence_ids=["EVD-001"],
        decision_owner=DecisionOwner.DEVELOPER_PROPOSES,
        approval_state=ApprovalState.AWAITING_APPROVAL,
        review_status=ReviewStatus.PENDING_REVIEW,
        priority=PriorityLevel.IMPORTANT,
        reason="Paper size and branding requirements were not specified.",
    )

    assert req.classification == RequirementClassification.UNCLEAR
    assert req.approval_state == ApprovalState.AWAITING_APPROVAL
    assert req.review_status == ReviewStatus.PENDING_REVIEW


def test_project_and_draft_brief_permit_unresolved_decisions() -> None:
    now = datetime.now(UTC)
    question = ClarificationQuestion(
        question_id="Q-001",
        project_id="PROJ-001",
        related_requirement_id="REQ-001",
        question_text="Should we use A4 or US Letter for exported PDFs?",
        decision_ownership_options=["client_decides", "developer_proposes"],
    )
    decision = DecisionRecord(
        decision_id="DEC-001",
        requirement_id="REQ-001",
        decision_owner=DecisionOwner.DEVELOPER_PROPOSES,
        proposed_solution="A4 default with configurable template",
        origin_of_decision=EvidenceOrigin.AI_PROPOSED,
    )
    brief = ProjectBrief(
        project_id="PROJ-001",
        title="Client Portal MVP",
        overview="Client portal MVP",
        confirmed_deliverables=[
            DeliverableItem(
                requirement_id="REQ-000",
                title="User login",
                description="Email and password login",
            )
        ],
        pending_decisions=[decision],
        clarification_questions=[question],
        source_references=["SRC-001"],
    )
    project = Project(
        project_id="PROJ-001",
        title="Client Portal",
        created_at=now,
        updated_at=now,
        workflow_status=WorkflowStatus.DRAFT_BRIEF_AVAILABLE,
        questions=[question],
        decisions=[decision],
        brief=brief,
    )

    assert brief.approval_state == ApprovalState.NOT_APPROVED
    assert len(brief.pending_decisions) == 1
    assert project.brief is not None


def test_source_record_rejects_blank_content() -> None:
    with pytest.raises(ValidationError):
        SourceRecord(
            source_id="SRC-002",
            project_id="PROJ-001",
            source_type=SourceType.EMAIL,
            content="   ",
            entered_by="freelancer",
            created_at=datetime.now(UTC),
        )


def test_evidence_record_validates_offset_pairs() -> None:
    with pytest.raises(ValidationError):
        EvidenceRecord(
            evidence_id="EVD-BAD",
            requirement_id="REQ-001",
            source_id="SRC-001",
            quoted_text="hello",
            start_offset=5,
            end_offset=None,
        )

    with pytest.raises(ValidationError):
        EvidenceRecord(
            evidence_id="EVD-BAD-2",
            requirement_id="REQ-001",
            source_id="SRC-001",
            quoted_text="hello",
            start_offset=10,
            end_offset=5,
        )


def test_deferred_decision_cannot_be_marked_approved() -> None:
    with pytest.raises(ValidationError):
        DecisionRecord(
            decision_id="DEC-BAD",
            requirement_id="REQ-001",
            decision_owner=DecisionOwner.DECISION_DEFERRED,
            approval_state=ApprovalState.APPROVED,
        )


def test_source_record_optional_title_and_canonical_categories() -> None:
    from app.core.categories import DEFAULT_CATEGORIES

    source = SourceRecord(
        source_id="SRC-TITLE",
        project_id="PROJ-001",
        source_type=SourceType.VIRTUAL_MEETING_NOTES,
        title="Initial Client Discussion",
        content="Discussed homepage layout.",
        entered_by="freelancer",
        evidence_origin=EvidenceOrigin.FREELANCER_MEETING_NOTES,
        created_at=datetime.now(UTC),
    )

    assert source.title == "Initial Client Discussion"
    assert "website_development" in DEFAULT_CATEGORIES
    assert "other" in DEFAULT_CATEGORIES
