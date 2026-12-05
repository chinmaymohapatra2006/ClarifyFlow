"""Reusable mock domain fixtures covering all 10 Prompt 2 discovery scenarios.

These fixtures are strictly for development and automated testing and must never
be presented as live AI analysis.
"""

from datetime import UTC, datetime

from app.schemas import (
    AnswerType,
    ApprovalState,
    ClarificationQuestion,
    ClientConfirmationState,
    DecisionOwner,
    DecisionRecord,
    DeliverableItem,
    DeveloperProposal,
    EvidenceOrigin,
    EvidenceRecord,
    EvidenceVerificationStatus,
    PriorityLevel,
    Project,
    ProjectBrief,
    QuestionStatus,
    QuestionType,
    RequirementClassification,
    RequirementRecord,
    ReviewStatus,
    ScopeType,
    SourceRecord,
    SourceType,
    WorkflowStatus,
)

FIXTURE_TIMESTAMP = datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC)


def build_clothing_store_project_fixture() -> Project:
    """Build a realistic e-commerce scenario covering all 10 Prompt 2 fixture cases."""
    # 1. Clear written request + 2. Vague deadline ("completed quickly")
    src_written = SourceRecord(
        source_id="SRC-001",
        project_id="PROJ-001",
        source_type=SourceType.WRITTEN_MESSAGE,
        content=(
            "Build an online clothing store with mobile compatibility and payment "
            "functionality. I will supply product photos. I need it completed quickly."
        ),
        entered_by="client",
        evidence_origin=EvidenceOrigin.CLIENT_DIRECT,
        client_confirmation=ClientConfirmationState.CLIENT_STATED,
        created_at=FIXTURE_TIMESTAMP,
    )

    # 6. Conflicting written message + 4. Explicit exclusion + 5. Tentative idea
    src_email = SourceRecord(
        source_id="SRC-002",
        project_id="PROJ-001",
        source_type=SourceType.EMAIL,
        content=(
            "No native mobile app needed, web only. Maybe add a blog later if budget allows. "
            "Actually, we need launch within 10 days for a seasonal sale."
        ),
        entered_by="client",
        evidence_origin=EvidenceOrigin.CLIENT_DIRECT,
        client_confirmation=ClientConfirmationState.CLIENT_STATED,
        created_at=FIXTURE_TIMESTAMP,
    )

    # 7. Freelancer-entered phone-call notes (unverified)
    src_call_notes = SourceRecord(
        source_id="SRC-003",
        project_id="PROJ-001",
        source_type=SourceType.PHONE_CALL_NOTES,
        content="Client said the store needs size and color filters on the catalog page.",
        entered_by="freelancer",
        evidence_origin=EvidenceOrigin.FREELANCER_MEETING_NOTES,
        client_confirmation=ClientConfirmationState.UNVERIFIED,
        created_at=FIXTURE_TIMESTAMP,
    )

    ev_store = EvidenceRecord(
        evidence_id="EVD-001",
        requirement_id="REQ-001",
        source_id="SRC-001",
        quoted_text="online clothing store",
        verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
    )
    ev_mobile = EvidenceRecord(
        evidence_id="EVD-002",
        requirement_id="REQ-002",
        source_id="SRC-001",
        quoted_text="mobile compatibility",
        verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
    )
    ev_payment = EvidenceRecord(
        evidence_id="EVD-003",
        requirement_id="REQ-003",
        source_id="SRC-001",
        quoted_text="payment functionality",
        verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
    )
    ev_photos = EvidenceRecord(
        evidence_id="EVD-004",
        requirement_id="REQ-004",
        source_id="SRC-001",
        quoted_text="I will supply product photos.",
        verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
    )
    ev_deadline = EvidenceRecord(
        evidence_id="EVD-005",
        requirement_id="REQ-005",
        source_id="SRC-001",
        quoted_text="completed quickly",
        verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
    )
    ev_exclusion = EvidenceRecord(
        evidence_id="EVD-006",
        requirement_id="REQ-007",
        source_id="SRC-002",
        quoted_text="No native mobile app needed, web only.",
        verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
    )
    ev_tentative = EvidenceRecord(
        evidence_id="EVD-007",
        requirement_id="REQ-008",
        source_id="SRC-002",
        quoted_text="Maybe add a blog later",
        verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
    )
    ev_call_notes = EvidenceRecord(
        evidence_id="EVD-008",
        requirement_id="REQ-009",
        source_id="SRC-003",
        quoted_text="size and color filters",
        verification_status=EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
    )

    # 1. Clear confirmed requirements
    req_store = RequirementRecord(
        requirement_id="REQ-001",
        project_id="PROJ-001",
        title="Online clothing store",
        description="Build an e-commerce storefront for selling clothing.",
        category="functional",
        classification=RequirementClassification.CONFIRMED,
        scope_type=ScopeType.POSITIVE_REQUIREMENT,
        evidence_ids=[ev_store.evidence_id],
        reason="Explicitly requested in written client message.",
    )
    req_mobile = RequirementRecord(
        requirement_id="REQ-002",
        project_id="PROJ-001",
        title="Mobile compatibility",
        description="Storefront must be responsive and usable on mobile browsers.",
        category="non_functional",
        classification=RequirementClassification.CONFIRMED,
        scope_type=ScopeType.POSITIVE_REQUIREMENT,
        evidence_ids=[ev_mobile.evidence_id],
        reason="Explicitly requested in written client message.",
    )
    req_payment = RequirementRecord(
        requirement_id="REQ-003",
        project_id="PROJ-001",
        title="Payment functionality",
        description="Customers must be able to complete online payments.",
        category="functional",
        classification=RequirementClassification.CONFIRMED,
        scope_type=ScopeType.POSITIVE_REQUIREMENT,
        evidence_ids=[ev_payment.evidence_id],
        reason="Explicitly requested; specific gateway still missing.",
    )
    req_photos = RequirementRecord(
        requirement_id="REQ-004",
        project_id="PROJ-001",
        title="Client-supplied product photos",
        description="Client is responsible for providing product photography.",
        category="responsibility",
        classification=RequirementClassification.CONFIRMED,
        scope_type=ScopeType.POSITIVE_REQUIREMENT,
        evidence_ids=[ev_photos.evidence_id],
        reason="Client stated they will supply product photos.",
    )
    # 2. Vague + 6. Conflicting timeline
    req_deadline = RequirementRecord(
        requirement_id="REQ-005",
        project_id="PROJ-001",
        title="Project delivery timeline",
        description="Client asked for quick completion and later mentioned a 10-day target.",
        category="constraint",
        classification=RequirementClassification.UNCLEAR,
        scope_type=ScopeType.POSITIVE_REQUIREMENT,
        priority=PriorityLevel.BLOCKING,
        has_conflict=True,
        conflict_note="Initial request said 'completed quickly'; follow-up email states 10 days.",
        evidence_ids=[ev_deadline.evidence_id],
    )
    # 3. Missing information (payment provider)
    req_gateway = RequirementRecord(
        requirement_id="REQ-006",
        project_id="PROJ-001",
        title="Payment gateway selection",
        description="Specific payment provider (e.g., Stripe, Razorpay) has not been chosen.",
        category="integration",
        classification=RequirementClassification.MISSING,
        scope_type=ScopeType.POSITIVE_REQUIREMENT,
        decision_owner=DecisionOwner.DEVELOPER_PROPOSES,
        approval_state=ApprovalState.AWAITING_APPROVAL,
        priority=PriorityLevel.BLOCKING,
        evidence_ids=[],
        reason="Payment capability requested without specifying a provider.",
    )
    # 4. Explicit exclusion
    req_no_native = RequirementRecord(
        requirement_id="REQ-007",
        project_id="PROJ-001",
        title="Native mobile app excluded",
        description="Do not build native iOS or Android applications; web only.",
        category="constraint",
        classification=RequirementClassification.CONFIRMED,
        scope_type=ScopeType.EXPLICIT_EXCLUSION,
        evidence_ids=[ev_exclusion.evidence_id],
    )
    # 5. Tentative idea
    req_blog = RequirementRecord(
        requirement_id="REQ-008",
        project_id="PROJ-001",
        title="Optional blog section",
        description="Client mentioned maybe adding a blog later if budget allows.",
        category="functional",
        classification=RequirementClassification.UNCLEAR,
        scope_type=ScopeType.TENTATIVE_IDEA,
        priority=PriorityLevel.PREFERENCE,
        evidence_ids=[ev_tentative.evidence_id],
    )
    # 7. Requirement supported only by unverified call notes
    req_filters = RequirementRecord(
        requirement_id="REQ-009",
        project_id="PROJ-001",
        title="Catalog size and color filters",
        description="Filter clothing catalog by size and color.",
        category="functional",
        classification=RequirementClassification.CONFIRMED,
        scope_type=ScopeType.POSITIVE_REQUIREMENT,
        evidence_ids=[ev_call_notes.evidence_id],
        reason="Recorded in freelancer phone-call notes; pending client verification.",
    )

    # 8. Developer recommendation awaiting approval
    proposal_gateway = DeveloperProposal(
        proposal_id="PROP-001",
        requirement_id="REQ-006",
        proposed_solution="Use Stripe Checkout for card and wallet payments.",
        rationale="Fastest PCI-compliant integration for an MVP clothing store.",
        proposed_by="developer",
        approval_state=ApprovalState.AWAITING_APPROVAL,
    )
    decision_gateway = DecisionRecord(
        decision_id="DEC-001",
        requirement_id="REQ-006",
        decision_owner=DecisionOwner.DEVELOPER_PROPOSES,
        proposed_solution=proposal_gateway.proposed_solution,
        approval_state=ApprovalState.AWAITING_APPROVAL,
        origin_of_decision=EvidenceOrigin.AI_PROPOSED,
        review_status=ReviewStatus.PENDING_REVIEW,
    )

    # 9. Unanswered clarification question
    question_gateway = ClarificationQuestion(
        question_id="Q-001",
        project_id="PROJ-001",
        related_requirement_id="REQ-006",
        question_text=(
            "Do you have a preferred payment gateway, or would you like the developer "
            "to recommend a suitable option for your approval?"
        ),
        reason="Payment functionality was requested, but no payment provider was specified.",
        priority=PriorityLevel.BLOCKING,
        question_type=QuestionType.DECISION_OWNERSHIP,
        answer_type=AnswerType.DEVELOPER_PROPOSES,
        decision_ownership_options=[
            DecisionOwner.CLIENT_DECIDES,
            DecisionOwner.DEVELOPER_PROPOSES,
            DecisionOwner.DECISION_DEFERRED,
        ],
        status=QuestionStatus.PENDING,
    )

    # 10. Valid draft project brief with unresolved decisions still open
    draft_brief = ProjectBrief(
        project_id="PROJ-001",
        title="Online Clothing Store — Draft Project Brief",
        overview="Responsive web-based clothing store with online payments.",
        confirmed_requirements=[req_store, req_mobile, req_payment],
        confirmed_deliverables=[
            DeliverableItem(
                requirement_id="REQ-001",
                title="Online clothing store",
                description="Build an e-commerce storefront for selling clothing.",
                provenance_note="Supported by verified client communication.",
                requires_client_verification=False,
            ),
            DeliverableItem(
                requirement_id="REQ-002",
                title="Mobile compatibility",
                description="Storefront must be responsive and usable on mobile browsers.",
                provenance_note="Supported by verified client communication.",
                requires_client_verification=False,
            ),
            DeliverableItem(
                requirement_id="REQ-003",
                title="Payment functionality",
                description="Customers must be able to complete online payments.",
                provenance_note="Supported by verified client communication.",
                requires_client_verification=False,
            ),
        ],
        constraints=["Web only — native mobile apps explicitly excluded."],
        responsibilities=["Client: Supply product photos."],
        timeline="To be confirmed (clarify 10-day target vs. scope).",
        pending_decisions=[decision_gateway],
        clarification_questions=[question_gateway],
        source_references=["SRC-001", "SRC-002", "SRC-003"],
        review_status=ReviewStatus.PENDING_REVIEW,
        approval_state=ApprovalState.NOT_APPROVED,
    )

    return Project(
        project_id="PROJ-001",
        title="Online Clothing Store",
        description="E-commerce website discovery fixture",
        category="ecommerce",
        created_at=FIXTURE_TIMESTAMP,
        updated_at=FIXTURE_TIMESTAMP,
        workflow_status=WorkflowStatus.DRAFT_BRIEF_AVAILABLE,
        sources=[src_written, src_email, src_call_notes],
        requirements=[
            req_store,
            req_mobile,
            req_payment,
            req_photos,
            req_deadline,
            req_gateway,
            req_no_native,
            req_blog,
            req_filters,
        ],
        questions=[question_gateway],
        brief=draft_brief,
    )
