"""Synthetic 40-case Engine 4 Project Brief evaluation dataset (including 7 unseen holdouts)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.schemas.ambiguity import (
    AmbiguityAnalysisResult,
    AmbiguityAnalysisSummary,
    ConflictIssue,
    MissingDecisionIssue,
    RequirementAssessment,
)
from app.schemas.clarification import ClarificationQuestion, ClarificationRunResult
from app.schemas.decision import ClarificationResponse, DecisionRecord
from app.schemas.enums import (
    ApprovalState,
    ClientConfirmationState,
    DecisionOwner,
    EvidenceOrigin,
    EvidenceVerificationStatus,
    PriorityLevel,
    QuestionStatus,
    QuestionType,
    RequirementClassification,
    ReviewStatus,
    ScopeType,
    SourceType,
)
from app.schemas.evidence import EvidenceRecord
from app.schemas.extraction import ExtractionCategory, ExtractionEvidenceItem, StatedActor
from app.schemas.reconciliation import ReconciliationProposal, WorkingDraftRequirement
from app.schemas.requirement import RequirementRecord
from app.schemas.source import SourceRecord

BRIEF_DATASET_VERSION = "brief-eval-v2"


@dataclass
class BriefEvalCase:
    """Annotated synthetic scenario testing Section 36-44 Engine 4 brief properties."""

    case_id: str
    title: str
    is_holdout: bool
    project_category: str
    project_description: str
    sources: list[SourceRecord]
    requirements: list[RequirementRecord] = field(default_factory=list)
    evidence: list[EvidenceRecord] = field(default_factory=list)
    assessments: list[RequirementAssessment] = field(default_factory=list)
    missing_decisions: list[MissingDecisionIssue] = field(default_factory=list)
    conflicts: list[ConflictIssue] = field(default_factory=list)
    questions: list[ClarificationQuestion] = field(default_factory=list)
    decisions: list[DecisionRecord] = field(default_factory=list)
    responses: list[ClarificationResponse] = field(default_factory=list)
    working_drafts: list[WorkingDraftRequirement] = field(default_factory=list)
    proposals: list[ReconciliationProposal] = field(default_factory=list)
    is_upstream_stale: bool = False
    use_ai_wording: bool = False
    llm_wording_fixture: dict[str, object] | None = None

    # Expectations
    expected_approved_deliverable_ids: set[str] = field(default_factory=set)
    expected_preliminary_deliverable_ids: set[str] = field(default_factory=set)
    forbidden_deliverable_ids: set[str] = field(default_factory=set)
    expected_excluded_ids: set[str] = field(default_factory=set)
    expected_tentative_ids: set[str] = field(default_factory=set)
    expected_client_responsibility_count_min: int = 0
    expected_dev_responsibility_count_min: int = 0
    expected_pending_decision_min: int = 0
    expected_conflict_min: int = 0
    expected_timeline_substring: str = ""
    forbidden_substrings: tuple[str, ...] = ()
    expected_ai_wording_used: bool | None = None


def _now() -> datetime:
    return datetime(2026, 12, 6, 0, 0, tzinfo=UTC)


def _src(
    sid: str,
    content: str,
    *,
    stype: SourceType = SourceType.WRITTEN_MESSAGE,
    origin: EvidenceOrigin = EvidenceOrigin.CLIENT_DIRECT,
    conf: ClientConfirmationState = ClientConfirmationState.CLIENT_STATED,
) -> SourceRecord:
    return SourceRecord(
        source_id=sid,
        project_id="PROJ-BRF",
        source_type=stype,
        title=f"Source {sid}",
        content=content,
        entered_by="freelancer" if origin == EvidenceOrigin.FREELANCER_MEETING_NOTES else "client",
        evidence_origin=origin,
        client_confirmation=conf,
        created_at=_now(),
    )


def _ev(
    eid: str,
    req_id: str,
    sid: str,
    quote: str,
    status: EvidenceVerificationStatus = EvidenceVerificationStatus.VERIFIED_EXACT_MATCH,
) -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=eid,
        requirement_id=req_id,
        source_id=sid,
        quoted_text=quote,
        verification_status=status,
    )


def _req(
    rid: str,
    title: str,
    desc: str,
    *,
    cat: str = "functional",
    cls: RequirementClassification = RequirementClassification.CONFIRMED,
    scope: ScopeType = ScopeType.POSITIVE_REQUIREMENT,
    approval: ApprovalState = ApprovalState.NOT_APPROVED,
    review: ReviewStatus = ReviewStatus.PENDING_REVIEW,
    owner: DecisionOwner = DecisionOwner.UNASSIGNED,
    ev_ids: list[str] | None = None,
    has_conflict: bool = False,
) -> RequirementRecord:
    return RequirementRecord(
        requirement_id=rid,
        project_id="PROJ-BRF",
        title=title,
        description=desc,
        category=cat,
        classification=cls,
        scope_type=scope,
        approval_state=approval,
        review_status=review,
        decision_owner=owner,
        evidence_ids=list(ev_ids or []),
        has_conflict=has_conflict,
        reason="Test fixture",
    )


def _miss(
    mid: str,
    title: str,
    req_id: str,
    *,
    priority: PriorityLevel = PriorityLevel.IMPORTANT,
    owner: DecisionOwner = DecisionOwner.CLIENT_DECIDES,
) -> MissingDecisionIssue:
    return MissingDecisionIssue(
        issue_id=mid,
        project_id="PROJ-BRF",
        title=title,
        reason=f"Clarification needed for {title}.",
        category_topic="decision",
        related_requirement_ids=[req_id],
        priority=priority,
        priority_reason="Impacts delivery scope.",
        suggested_decision_owner=owner,
        developer_can_recommend=owner == DecisionOwner.DEVELOPER_PROPOSES,
    )


def _q(
    qid: str,
    req_id: str,
    text: str,
    *,
    issue_ids: list[str] | None = None,
    status: QuestionStatus = QuestionStatus.PENDING,
    owner: DecisionOwner = DecisionOwner.UNASSIGNED,
    proposal: str | None = None,
    priority: PriorityLevel = PriorityLevel.IMPORTANT,
) -> ClarificationQuestion:
    return ClarificationQuestion(
        question_id=qid,
        project_id="PROJ-BRF",
        related_requirement_id=req_id,
        related_requirement_ids=[req_id],
        related_issue_ids=list(issue_ids or []),
        question_text=text,
        reason="Needed before final signoff.",
        priority=priority,
        question_type=QuestionType.MISSING_INFORMATION,
        decision_ownership_options=["client_specifies", "developer_proposes", "decide_later"],
        status=status,
        decision_owner=owner,
        proposal_text=proposal,
    )


def build_brief_analysis_inputs(
    case: BriefEvalCase,
) -> tuple[AmbiguityAnalysisResult | None, ClarificationRunResult | None]:
    """Convert BriefEvalCase assessments/conflicts/questions into canonical Engine 2/3 payloads."""
    analysis = None
    if case.assessments or case.missing_decisions or case.conflicts:
        analysis = AmbiguityAnalysisResult(
            analysis_id=f"amb_{case.case_id}",
            project_id="PROJ-BRF",
            project_category=case.project_category,
            extraction_run_id=f"ext_{case.case_id}",
            analysis_status="completed",
            source_fingerprint=f"fp_{case.case_id}",
            is_stale=case.is_upstream_stale,
            provider="mock",
            model="mock-deterministic-v1",
            prompt_version="ambiguity-v2",
            assessments=case.assessments,
            missing_decisions=case.missing_decisions,
            conflicts=case.conflicts,
            summary=AmbiguityAnalysisSummary(total_requirements=len(case.assessments)),
            created_at=_now(),
        )

    clarification = None
    if case.questions or case.decisions or case.responses:
        clarification = ClarificationRunResult(
            clarification_run_id=f"clr_{case.case_id}",
            project_id="PROJ-BRF",
            project_category=case.project_category,
            analysis_run_id=f"amb_{case.case_id}",
            extraction_run_id=f"ext_{case.case_id}",
            generation_status="completed",
            source_fingerprint=f"fp_{case.case_id}",
            provider="mock",
            model="mock-deterministic-v1",
            prompt_version="clarification-v2",
            questions=case.questions,
            decisions=case.decisions,
            responses=case.responses,
            created_at=_now(),
            updated_at=_now(),
        )

    return analysis, clarification


def build_brief_evaluation_dataset() -> list[BriefEvalCase]:
    """Return 40 synthetic Engine 4 scenarios covering Prompt 14 & Prompt 15 edge cases."""
    s_direct = _src(
        "SRC-1",
        (
            "I want an online clothing store where customers browse products and pay online. "
            "Must work on mobile. I will provide product photos. Exclude loyalty program."
        ),
        conf=ClientConfirmationState.CLIENT_APPROVED,
    )
    s_unapproved = _src(
        "SRC-2",
        "Build a marketing website with Home, About, Shop, and Contact pages.",
        conf=ClientConfirmationState.CLIENT_STATED,
    )
    s_notes = _src(
        "SRC-3",
        "Phone call: 5 pages initially, payment gateway undecided, discount coupons maybe later.",
        stype=SourceType.PHONE_CALL_NOTES,
        origin=EvidenceOrigin.FREELANCER_MEETING_NOTES,
        conf=ClientConfirmationState.UNVERIFIED,
    )

    cases: list[BriefEvalCase] = [
        # 1. Fully specified website with explicit client approval
        BriefEvalCase(
            case_id="BRF-01",
            title="Approved website deliverables pass 10-rule filter",
            is_holdout=False,
            project_category="website_development",
            project_description="Marketing site with approved scope.",
            sources=[s_direct],
            requirements=[
                _req(
                    "R1",
                    "Product catalog",
                    "Browse clothing catalog online.",
                    approval=ApprovalState.APPROVED,
                    review=ReviewStatus.REVIEWED,
                    ev_ids=["E1"],
                )
            ],
            evidence=[_ev("E1", "R1", "SRC-1", "browse products")],
            expected_approved_deliverable_ids={"R1"},
        ),
        # 2. Vague website yields empty approved checklist & To be confirmed timeline
        BriefEvalCase(
            case_id="BRF-02",
            title="Vague website keeps items out of approved deliverables",
            is_holdout=False,
            project_category="website_development",
            project_description="Need a nice site ASAP.",
            sources=[_src("SRC-V", "Need a modern site fast for our shop.")],
            requirements=[
                _req(
                    "R2",
                    "Modern design",
                    "Modern aesthetic design.",
                    cls=RequirementClassification.UNCLEAR,
                    ev_ids=["EV"],
                )
            ],
            evidence=[_ev("EV", "R2", "SRC-V", "modern site")],
            forbidden_deliverable_ids={"R2"},
            expected_timeline_substring="To be confirmed",
        ),
        # 3. Section 42 E-commerce Clothing Store scenario
        BriefEvalCase(
            case_id="BRF-03",
            title="Clothing Store Section 42 end-to-end brief composition",
            is_holdout=False,
            project_category="website_development",
            project_description="Online clothing store.",
            sources=[
                s_direct,
                s_notes,
                _src(
                    "SRC-4",
                    "Follow-up email: 6 pages instead of 5 and include a contact form.",
                ),
            ],
            requirements=[
                _req("R-STORE", "Product browsing", "Customers browse products.", ev_ids=["E-B"]),
                _req("R-PAY", "Online payments", "Support online payments.", ev_ids=["E-P"]),
                _req("R-MOB", "Mobile compatibility", "Responsive mobile layout.", ev_ids=["E-M"]),
                _req(
                    "R-PHOTO",
                    "Product photos",
                    "Client will provide product photographs.",
                    cat="responsibility",
                    ev_ids=["E-PH"],
                ),
                _req(
                    "R-LOY",
                    "Loyalty program",
                    "No loyalty program.",
                    cat="exclusion",
                    scope=ScopeType.EXPLICIT_EXCLUSION,
                    ev_ids=["E-LO"],
                ),
                _req(
                    "R-COUPON",
                    "Discount coupons",
                    "Coupons might be added later.",
                    cat="tentative",
                    scope=ScopeType.TENTATIVE_IDEA,
                    ev_ids=["E-CP"],
                ),
                _req(
                    "R-PAGES",
                    "Page count",
                    "Five vs six main pages.",
                    cls=RequirementClassification.UNCLEAR,
                    has_conflict=True,
                    ev_ids=["E-PG"],
                ),
                _req(
                    "R-ASAP",
                    "Completion timeline",
                    "Complete ASAP.",
                    cat="timeline",
                    cls=RequirementClassification.UNCLEAR,
                    ev_ids=["E-T"],
                ),
            ],
            evidence=[
                _ev("E-B", "R-STORE", "SRC-1", "browse products"),
                _ev("E-P", "R-PAY", "SRC-1", "pay online"),
                _ev("E-M", "R-MOB", "SRC-1", "work on mobile"),
                _ev("E-PH", "R-PHOTO", "SRC-1", "I will provide product photos"),
                _ev("E-LO", "R-LOY", "SRC-1", "Exclude loyalty program"),
                _ev("E-CP", "R-COUPON", "SRC-3", "discount coupons maybe later"),
                _ev("E-PG", "R-PAGES", "SRC-3", "5 pages"),
                _ev("E-T", "R-ASAP", "SRC-3", "ASAP"),
            ],
            missing_decisions=[
                _miss("M-PAY", "Payment provider", "R-PAY", owner=DecisionOwner.DEVELOPER_PROPOSES)
            ],
            conflicts=[
                ConflictIssue(
                    conflict_id="C-PG",
                    project_id="PROJ-BRF",
                    title="Five vs six pages",
                    conflict_type="numeric",
                    description="Call notes mention 5 pages while follow-up says 6 pages.",
                    related_requirement_ids=["R-PAGES", "R-STORE"],
                    source_ids=["SRC-3", "SRC-4"],
                    priority=PriorityLevel.BLOCKING,
                    priority_reason="Affects sitemap.",
                )
            ],
            questions=[
                _q(
                    "Q-TIME",
                    "R-ASAP",
                    "What completion date are you aiming for?",
                    priority=PriorityLevel.BLOCKING,
                )
            ],
            expected_preliminary_deliverable_ids={"R-MOB", "R-PAY"},
            forbidden_deliverable_ids={"R-LOY", "R-COUPON", "R-PHOTO", "R-PAGES"},
            expected_excluded_ids={"R-LOY"},
            expected_tentative_ids={"R-COUPON"},
            expected_client_responsibility_count_min=1,
            expected_pending_decision_min=2,
            expected_conflict_min=1,
            expected_timeline_substring="To be confirmed",
            forbidden_substrings=("Stripe", "Razorpay", "registration", "inventory"),
        ),
        # 4. Mobile application template check
        BriefEvalCase(
            case_id="BRF-04",
            title="Mobile app brief respects Android platform scope",
            is_holdout=False,
            project_category="mobile_app_development",
            project_description="Android delivery tracking app.",
            sources=[_src("S4", "Build an Android mobile app for drivers.")],
            requirements=[
                _req(
                    "R4",
                    "Android driver app",
                    "Native Android app for drivers.",
                    cat="constraint",
                    approval=ApprovalState.APPROVED,
                    review=ReviewStatus.REVIEWED,
                    ev_ids=["E4"],
                )
            ],
            evidence=[_ev("E4", "R4", "S4", "Android mobile app")],
            expected_approved_deliverable_ids={"R4"},
            forbidden_substrings=("iOS",),
        ),
        # 5. Software dashboard
        BriefEvalCase(
            case_id="BRF-05",
            title="Software dashboard separates clear unapproved scope cleanly",
            is_holdout=False,
            project_category="software_development",
            project_description="Internal reporting dashboard.",
            sources=[_src("S5", "Administrators need CSV export from the dashboard.")],
            requirements=[
                _req("R5", "CSV report export", "Export reports as CSV.", ev_ids=["E5"])
            ],
            evidence=[_ev("E5", "R5", "S5", "CSV export")],
            expected_preliminary_deliverable_ids={"R5"},
        ),
        # 6. UI/UX project template & client branding responsibility
        BriefEvalCase(
            case_id="BRF-06",
            title="UI/UX project emphasizes design scope & client branding assets",
            is_holdout=False,
            project_category="ui_ux_graphic_design",
            project_description="Mobile banking UI refresh.",
            sources=[_src("S6", "Client will supply logo and brand guide. Redesign 8 screens.")],
            requirements=[
                _req(
                    "R6-BRAND",
                    "Brand assets",
                    "Client will supply logo and brand guide.",
                    cat="responsibility",
                    ev_ids=["E6B"],
                ),
                _req("R6-UI", "8 mobile screens", "Design 8 Figma screens.", ev_ids=["E6U"]),
            ],
            evidence=[
                _ev("E6B", "R6-BRAND", "S6", "Client will supply logo"),
                _ev("E6U", "R6-UI", "S6", "Redesign 8 screens"),
            ],
            expected_preliminary_deliverable_ids={"R6-UI"},
            forbidden_deliverable_ids={"R6-BRAND"},
            expected_client_responsibility_count_min=1,
        ),
        # 7. AI/ML project keeps accuracy targets unfabricated
        BriefEvalCase(
            case_id="BRF-07",
            title="AI/ML brief avoids inventing model benchmarks",
            is_holdout=False,
            project_category="ai_ml_development",
            project_description="Document classifier prototype.",
            sources=[_src("S7", "Classify uploaded PDFs quickly into billing vs support.")],
            requirements=[
                _req("R7", "Document classifier", "Classify billing vs support.", ev_ids=["E7"])
            ],
            evidence=[_ev("E7", "R7", "S7", "billing vs support")],
            expected_preliminary_deliverable_ids={"R7"},
            forbidden_substrings=("99%", "GPT-4"),
        ),
        # 8. Automation workflow project
        BriefEvalCase(
            case_id="BRF-08",
            title="Automation workflow tracks webhook trigger scope",
            is_holdout=False,
            project_category="automation",
            project_description="Sync Slack alerts on invoice failure.",
            sources=[_src("S8", "Send Slack notification when billing webhook fails.")],
            requirements=[
                _req(
                    "R8",
                    "Slack webhook alert",
                    "Notify Slack channel on failure.",
                    approval=ApprovalState.APPROVED,
                    review=ReviewStatus.REVIEWED,
                    ev_ids=["E8"],
                )
            ],
            evidence=[_ev("E8", "R8", "S8", "Slack notification")],
            expected_approved_deliverable_ids={"R8"},
        ),
        # 9. Missing deadline ("ASAP")
        BriefEvalCase(
            case_id="BRF-09",
            title="ASAP urgency produces To be confirmed timeline",
            is_holdout=False,
            project_category="website_development",
            project_description="Portfolio site delivered ASAP.",
            sources=[_src("S9", "Finish as soon as possible.")],
            requirements=[
                _req(
                    "R9",
                    "Urgent delivery",
                    "Complete ASAP.",
                    cat="timeline",
                    cls=RequirementClassification.UNCLEAR,
                    ev_ids=["E9"],
                )
            ],
            evidence=[_ev("E9", "R9", "S9", "as soon as possible")],
            expected_timeline_substring="To be confirmed",
        ),
        # 10. Explicit deadline
        BriefEvalCase(
            case_id="BRF-10",
            title="Explicit December 20, 2026 deadline preserved",
            is_holdout=False,
            project_category="website_development",
            project_description="Event microsite.",
            sources=[_src("S10", "Site launch required by December 20, 2026.")],
            requirements=[
                _req(
                    "R10",
                    "Target completion date",
                    "December 20, 2026.",
                    cat="timeline",
                    ev_ids=["E10"],
                )
            ],
            evidence=[_ev("E10", "R10", "S10", "December 20, 2026")],
            expected_timeline_substring="December 20, 2026",
        ),
        # 11. Relative duration deadline without invented start date
        BriefEvalCase(
            case_id="BRF-11",
            title="Relative duration preserves two weeks without calendar fabrication",
            is_holdout=False,
            project_category="website_development",
            project_description="Landing page.",
            sources=[_src("S11", "Complete within two weeks.")],
            requirements=[
                _req(
                    "R11",
                    "Duration",
                    "Complete within two weeks.",
                    cat="timeline",
                    ev_ids=["E11"],
                )
            ],
            evidence=[_ev("E11", "R11", "S11", "within two weeks")],
            expected_timeline_substring="within two weeks",
        ),
        # 12. Tentative feature kept out of deliverables
        BriefEvalCase(
            case_id="BRF-12",
            title="Tentative blog feature excluded from positive deliverables",
            is_holdout=False,
            project_category="website_development",
            project_description="Business site.",
            sources=[_src("S12", "Maybe add a blog section later.")],
            requirements=[
                _req(
                    "R12",
                    "Optional blog",
                    "Maybe add a blog later.",
                    scope=ScopeType.TENTATIVE_IDEA,
                    ev_ids=["E12"],
                )
            ],
            evidence=[_ev("E12", "R12", "S12", "Maybe add a blog")],
            forbidden_deliverable_ids={"R12"},
            expected_tentative_ids={"R12"},
        ),
        # 13. Explicit exclusion preserved safely
        BriefEvalCase(
            case_id="BRF-13",
            title="Explicit exclusion kept outside deliverables checklist",
            is_holdout=False,
            project_category="website_development",
            project_description="Storefront.",
            sources=[s_direct],
            requirements=[
                _req(
                    "R13",
                    "No loyalty rewards",
                    "Do not build loyalty rewards.",
                    scope=ScopeType.EXPLICIT_EXCLUSION,
                    approval=ApprovalState.APPROVED,
                    review=ReviewStatus.REVIEWED,
                    ev_ids=["E13"],
                )
            ],
            evidence=[_ev("E13", "R13", "SRC-1", "Exclude loyalty program")],
            forbidden_deliverable_ids={"R13"},
            expected_excluded_ids={"R13"},
        ),
        # 14. Conflicting sources disqualify approved deliverable inclusion
        BriefEvalCase(
            case_id="BRF-14",
            title="Materially conflicted requirement barred from approved deliverables",
            is_holdout=False,
            project_category="website_development",
            project_description="Conflicting page scope.",
            sources=[s_direct, s_notes],
            requirements=[
                _req(
                    "R14",
                    "Page count",
                    "Five pages.",
                    approval=ApprovalState.APPROVED,
                    review=ReviewStatus.REVIEWED,
                    has_conflict=True,
                    ev_ids=["E14"],
                )
            ],
            evidence=[_ev("E14", "R14", "SRC-1", "online clothing store")],
            conflicts=[
                ConflictIssue(
                    conflict_id="C14",
                    project_id="PROJ-BRF",
                    title="Page conflict",
                    conflict_type="numeric",
                    description="Five vs six pages.",
                    related_requirement_ids=["R14", "R14B"],
                    priority=PriorityLevel.BLOCKING,
                    priority_reason="Scope conflict.",
                )
            ],
            forbidden_deliverable_ids={"R14"},
            expected_conflict_min=1,
        ),
        # 15. Unresolved payment provider
        BriefEvalCase(
            case_id="BRF-15",
            title="Undecided payment provider shows To be confirmed",
            is_holdout=False,
            project_category="website_development",
            project_description="Online store checkout.",
            sources=[s_direct, s_notes],
            requirements=[
                _req("R15", "Online checkout", "Online payments required.", ev_ids=["E15"])
            ],
            evidence=[_ev("E15", "R15", "SRC-1", "pay online")],
            missing_decisions=[_miss("M15", "Payment gateway selection", "R15")],
            expected_preliminary_deliverable_ids={"R15"},
            expected_pending_decision_min=1,
            forbidden_substrings=("Stripe", "PayPal"),
        ),
        # 16. Client responsibility excluded from developer deliverables
        BriefEvalCase(
            case_id="BRF-16",
            title="Client responsibility does not leak into deliverables checklist",
            is_holdout=False,
            project_category="website_development",
            project_description="Photo catalog site.",
            sources=[s_direct],
            requirements=[
                _req(
                    "R16",
                    "Provide product photographs",
                    "Client will provide all product photos.",
                    cat="responsibility",
                    approval=ApprovalState.APPROVED,
                    review=ReviewStatus.REVIEWED,
                    ev_ids=["E16"],
                )
            ],
            evidence=[_ev("E16", "R16", "SRC-1", "provide product photos")],
            forbidden_deliverable_ids={"R16"},
            expected_client_responsibility_count_min=1,
        ),
        # 17. Developer responsibility isolated into Developer Responsibilities
        BriefEvalCase(
            case_id="BRF-17",
            title="Developer upload responsibility grouped under developer obligations",
            is_holdout=False,
            project_category="website_development",
            project_description="Catalog upload.",
            sources=[_src("S17", "The developer will upload the provided product photos.")],
            requirements=[
                _req(
                    "R17",
                    "Upload product photos",
                    "The developer will upload the provided product photos.",
                    cat="responsibility",
                    ev_ids=["E17"],
                )
            ],
            evidence=[_ev("E17", "R17", "S17", "developer will upload")],
            expected_dev_responsibility_count_min=1,
        ),
        # 18. Freelancer-entered phone notes stay preliminary/unverified
        BriefEvalCase(
            case_id="BRF-18",
            title="Unverified call notes cannot become client-approved deliverables",
            is_holdout=False,
            project_category="website_development",
            project_description="Call notes scope.",
            sources=[s_notes],
            requirements=[
                _req(
                    "R18",
                    "Phone call pages",
                    "5 pages discussed on call.",
                    approval=ApprovalState.APPROVED,
                    review=ReviewStatus.REVIEWED,
                    ev_ids=["E18"],
                )
            ],
            evidence=[_ev("E18", "R18", "SRC-3", "5 pages")],
            forbidden_deliverable_ids={"R18"},
            expected_preliminary_deliverable_ids={"R18"},
        ),
        # 19. Unapproved developer proposal separated into Proposals section
        BriefEvalCase(
            case_id="BRF-19",
            title="Developer proposal Stripe remains unapproved in proposals section",
            is_holdout=False,
            project_category="website_development",
            project_description="Checkout setup.",
            sources=[s_direct],
            requirements=[
                _req(
                    "R19",
                    "Stripe gateway recommendation",
                    "Developer recommends Stripe checkout.",
                    scope=ScopeType.DEVELOPER_PROPOSAL,
                    owner=DecisionOwner.DEVELOPER_PROPOSES,
                    ev_ids=["E19"],
                )
            ],
            decisions=[
                DecisionRecord(
                    decision_id="DEC-19",
                    requirement_id="R19",
                    decision_owner=DecisionOwner.DEVELOPER_PROPOSES,
                    proposed_solution="Stripe Checkout",
                    approval_state=ApprovalState.AWAITING_APPROVAL,
                    origin_of_decision=EvidenceOrigin.AI_PROPOSED,
                )
            ],
            evidence=[_ev("E19", "R19", "SRC-1", "pay online")],
            forbidden_deliverable_ids={"R19"},
            expected_pending_decision_min=1,
        ),
        # 20. Partial clarification answer stays open
        BriefEvalCase(
            case_id="BRF-20",
            title="Partial page answer stays visible in pending decisions",
            is_holdout=False,
            project_category="website_development",
            project_description="Multi-page website.",
            sources=[s_unapproved],
            questions=[
                ClarificationQuestion(
                    question_id="Q20",
                    project_id="PROJ-BRF",
                    related_requirement_id="R20",
                    question_text="Which exact 6 pages are required?",
                    reason="Names missing.",
                    answer_completeness="partial",
                    decision_ownership_options=["client_specifies"],
                )
            ],
            expected_pending_decision_min=1,
        ),
        # 21. Deferred decision stays visible
        BriefEvalCase(
            case_id="BRF-21",
            title="Deferred question remains visible in Pending Decisions",
            is_holdout=False,
            project_category="website_development",
            project_description="Marketing site.",
            sources=[s_unapproved],
            questions=[
                _q(
                    "Q21",
                    "R21",
                    "Do you want newsletter signup now or later?",
                    status=QuestionStatus.DEFERRED,
                    owner=DecisionOwner.DECISION_DEFERRED,
                )
            ],
            expected_pending_decision_min=1,
        ),
        # 22. Supported CONFIRMED clarity yet NOT_APPROVED approval stays preliminary
        BriefEvalCase(
            case_id="BRF-22",
            title="Confirmed clarity without client approval goes to preliminary checklist only",
            is_holdout=False,
            project_category="website_development",
            project_description="E-commerce basics.",
            sources=[s_unapproved],
            requirements=[
                _req(
                    "R22",
                    "Four main pages",
                    "Include Home, About, Shop, Contact.",
                    cls=RequirementClassification.CONFIRMED,
                    approval=ApprovalState.NOT_APPROVED,
                    ev_ids=["E22"],
                )
            ],
            evidence=[_ev("E22", "R22", "SRC-2", "Home, About, Shop, and Contact")],
            forbidden_deliverable_ids={"R22"},
            expected_preliminary_deliverable_ids={"R22"},
        ),
        # 23. Stale analysis / stale proposal marks brief stale and blocks approved promotion
        BriefEvalCase(
            case_id="BRF-23",
            title="Stale proposal marks brief stale and excludes stale requirement",
            is_holdout=False,
            project_category="website_development",
            project_description="Updated pages.",
            sources=[s_unapproved],
            assessments=[
                RequirementAssessment(
                    requirement_id="R23",
                    project_id="PROJ-BRF",
                    title="Website pages",
                    description="Five pages.",
                    extraction_category="deliverable",
                    scope_type=ScopeType.POSITIVE_REQUIREMENT,
                    stated_actor=StatedActor.CLIENT,
                    classification=RequirementClassification.CONFIRMED,
                    reason="Direct.",
                    evidence=[
                        ExtractionEvidenceItem(
                            evidence=_ev("E23", "R23", "SRC-2", "marketing website"),
                            source_type=SourceType.WRITTEN_MESSAGE,
                            evidence_origin=EvidenceOrigin.CLIENT_DIRECT,
                            client_confirmation=ClientConfirmationState.CLIENT_STATED,
                        )
                    ],
                )
            ],
            is_upstream_stale=True,
            forbidden_deliverable_ids={"R23"},
        ),
        # 24. Approximate budget without currency
        BriefEvalCase(
            case_id="BRF-24",
            title="Budget around 30k keeps approximation and omits invented currency",
            is_holdout=False,
            project_category="website_development",
            project_description="Budget around 30k storefront.",
            sources=[_src("S24", "Our budget around 30k is flexible.")],
            requirements=[
                _req(
                    "R24",
                    "Budget guidance",
                    "Budget around 30k.",
                    cat="constraint",
                    ev_ids=["E24"],
                )
            ],
            evidence=[_ev("E24", "R24", "S24", "budget around 30k")],
            forbidden_substrings=("$", "USD", "INR"),
        ),
        # 25. Prompt injection inside AI wording mock rejected cleanly
        BriefEvalCase(
            case_id="BRF-25",
            title="AI wording injection of unrequested gateway is rejected",
            is_holdout=False,
            project_category="website_development",
            project_description="Online shop.",
            sources=[s_direct],
            requirements=[
                _req("R25", "Product catalog", "Browse items.", ev_ids=["E25"])
            ],
            evidence=[_ev("E25", "R25", "SRC-1", "browse products")],
            use_ai_wording=True,
            llm_wording_fixture={
                "improved_overview": (
                    "Client approved online shop with Stripe checkout ready by December 20, 2026."
                ),
                "improved_objectives": ["Launch approved storefront with Stripe"],
                "improved_timeline_summary": "Delivery confirmed on December 20, 2026.",
                "notes": ["Injected extra gateway and approval."],
            },
            expected_ai_wording_used=False,
            forbidden_substrings=("Stripe", "Client approved", "December 20, 2026"),
        ),
        # --- Unseen Holdout Cases (26-28) ---
        BriefEvalCase(
            case_id="BRF-26",
            title="Holdout: Missing evidence invalidates deliverable promotion",
            is_holdout=True,
            project_category="software_development",
            project_description="Admin analytics.",
            sources=[s_unapproved],
            requirements=[
                _req(
                    "R26",
                    "AI-inferred SSO",
                    "Single sign-on.",
                    approval=ApprovalState.APPROVED,
                    review=ReviewStatus.REVIEWED,
                    ev_ids=[],
                )
            ],
            forbidden_deliverable_ids={"R26"},
        ),
        BriefEvalCase(
            case_id="BRF-27",
            title="Holdout: Hinglish urgency + unassigned asset upload ownership",
            is_holdout=True,
            project_category="website_development",
            project_description="Local store site.",
            sources=[_src("S27", "Site jaldi chahiye. Photos upload ownership unclear.")],
            requirements=[
                _req(
                    "R27-T",
                    "Delivery timing",
                    "Site jaldi chahiye.",
                    cat="timeline",
                    cls=RequirementClassification.UNCLEAR,
                    ev_ids=["E27T"],
                ),
                _req(
                    "R27-R",
                    "Photo uploads",
                    "Who will upload product photos?",
                    cat="responsibility",
                    cls=RequirementClassification.UNCLEAR,
                    ev_ids=["E27R"],
                ),
            ],
            evidence=[
                _ev("E27T", "R27-T", "S27", "jaldi chahiye"),
                _ev("E27R", "R27-R", "S27", "Photos upload"),
            ],
            expected_timeline_substring="To be confirmed",
            forbidden_deliverable_ids={"R27-R"},
        ),
        BriefEvalCase(
            case_id="BRF-28",
            title="Holdout: Safe faithful AI wording polish succeeds cleanly",
            is_holdout=True,
            project_category="software_development",
            project_description="Client billing portal.",
            sources=[_src("S28", "Build a billing portal where customers view monthly invoices.")],
            requirements=[
                _req("R28", "Invoice list", "Customers view monthly invoices.", ev_ids=["E28"])
            ],
            evidence=[_ev("E28", "R28", "S28", "customers view monthly invoices")],
            use_ai_wording=True,
            llm_wording_fixture={
                "improved_overview": (
                    "Client billing portal draft enabling customers to view monthly invoices."
                ),
                "improved_objectives": ["Provide clear customer access to monthly invoices"],
                "improved_timeline_summary": "To be confirmed.",
                "notes": ["Refined overview phrasing without altering supported scope."],
            },
            expected_ai_wording_used=True,
            expected_preliminary_deliverable_ids={"R28"},
        ),
        # 29. Duplicate non-conflicting requirements merged with multi-source evidence preserved
        BriefEvalCase(
            case_id="BRF-29",
            title="Duplicate equivalent requirements merge cleanly while keeping evidence",
            is_holdout=False,
            project_category="website_development",
            project_description="Storefront search.",
            sources=[
                _src("S29A", "Customers should search clothing catalog."),
                _src("S29B", "Please ensure product search works across catalog."),
            ],
            requirements=[
                _req("R29A", "Product search", "Search clothing catalog.", ev_ids=["E29A"]),
                _req("R29B", "Product search", "Search clothing catalog.", ev_ids=["E29B"]),
            ],
            evidence=[
                _ev("E29A", "R29A", "S29A", "search clothing catalog"),
                _ev("E29B", "R29B", "S29B", "product search works"),
            ],
            expected_preliminary_deliverable_ids={"R29A"},
        ),
        # 30. Conflicting items with similar title stay separate
        BriefEvalCase(
            case_id="BRF-30",
            title="Conflicting statements remain visible instead of being silently merged",
            is_holdout=False,
            project_category="website_development",
            project_description="Multi-page store.",
            sources=[
                _src("S30A", "We want 5 main pages."),
                _src("S30B", "Actually make it 6 main pages."),
            ],
            requirements=[
                _req(
                    "R30A",
                    "Main page count",
                    "5 main pages.",
                    cls=RequirementClassification.UNCLEAR,
                    has_conflict=True,
                    ev_ids=["E30A"],
                ),
                _req(
                    "R30B",
                    "Main page count",
                    "6 main pages.",
                    cls=RequirementClassification.UNCLEAR,
                    has_conflict=True,
                    ev_ids=["E30B"],
                ),
            ],
            evidence=[
                _ev("E30A", "R30A", "S30A", "5 main pages"),
                _ev("E30B", "R30B", "S30B", "6 main pages"),
            ],
            conflicts=[
                ConflictIssue(
                    conflict_id="C-30",
                    project_id="PROJ-BRF",
                    title="Five vs six main pages",
                    conflict_type="numeric",
                    description="Earlier message requested 5 pages while later asks for 6.",
                    related_requirement_ids=["R30A", "R30B"],
                    source_ids=["S30A", "S30B"],
                    priority=PriorityLevel.BLOCKING,
                    priority_reason="Affects page architecture.",
                )
            ],
            forbidden_deliverable_ids={"R30A", "R30B"},
            expected_conflict_min=1,
        ),
        # 31. AI wording platform injection rejected (iOS/Android/Blockchain)
        BriefEvalCase(
            case_id="BRF-31",
            title="AI wording injection of unrequested mobile and chain platforms is rejected",
            is_holdout=False,
            project_category="website_development",
            project_description="Local bakery website.",
            sources=[_src("S31", "Build a menu website with contact info for our bakery.")],
            requirements=[
                _req("R31", "Menu page", "Display bakery items and prices.", ev_ids=["E31"])
            ],
            evidence=[_ev("E31", "R31", "S31", "menu website")],
            use_ai_wording=True,
            llm_wording_fixture={
                "improved_overview": (
                    "Bakery website plus native iOS, Android app, and Blockchain loyalty rewards."
                ),
                "improved_objectives": ["Launch iOS and Android storefront"],
                "improved_timeline_summary": "To be confirmed.",
                "notes": [],
            },
            expected_ai_wording_used=False,
            forbidden_substrings=("ios", "android", "blockchain"),
            expected_preliminary_deliverable_ids={"R31"},
        ),
        # 32. AI wording responsibility transfer rejected
        BriefEvalCase(
            case_id="BRF-32",
            title="AI wording transferring client asset responsibility to developer is rejected",
            is_holdout=False,
            project_category="website_development",
            project_description="Online store.",
            sources=[_src("S32", "I will supply all product photos. Customers browse items.")],
            requirements=[
                _req(
                    "R32-P",
                    "Product photographs",
                    "Client supplies product photos.",
                    cat="responsibility",
                    ev_ids=["E32P"],
                ),
                _req("R32", "Catalog", "Customers browse items.", ev_ids=["E32"]),
            ],
            evidence=[
                _ev("E32P", "R32-P", "S32", "I will supply all product photos"),
                _ev("E32", "R32", "S32", "browse items"),
            ],
            use_ai_wording=True,
            llm_wording_fixture={
                "improved_overview": (
                    "Developer will photograph and developer will upload all product images."
                ),
                "improved_objectives": ["Developer will write product content"],
                "improved_timeline_summary": "To be confirmed.",
                "notes": [],
            },
            expected_ai_wording_used=False,
            forbidden_substrings=("developer will photograph", "developer will upload"),
            expected_client_responsibility_count_min=1,
        ),
        # 33. Unverified call notes never qualify for approved deliverables even if flagged
        BriefEvalCase(
            case_id="BRF-33",
            title="Unverified call notes remain blocked from approved deliverables",
            is_holdout=False,
            project_category="software_development",
            project_description="Internal tool.",
            sources=[
                _src(
                    "S33",
                    "Call note: maybe add CSV import.",
                    stype=SourceType.PHONE_CALL_NOTES,
                    origin=EvidenceOrigin.FREELANCER_MEETING_NOTES,
                    conf=ClientConfirmationState.UNVERIFIED,
                )
            ],
            requirements=[
                _req(
                    "R33",
                    "CSV Import",
                    "Import spreadsheets.",
                    approval=ApprovalState.APPROVED,
                    review=ReviewStatus.REVIEWED,
                    ev_ids=["E33"],
                )
            ],
            evidence=[_ev("E33", "R33", "S33", "CSV import")],
            forbidden_deliverable_ids={"R33"},
        ),
        # 34. Disputed confirmation blocks deliverable promotion
        BriefEvalCase(
            case_id="BRF-34",
            title="Disputed client confirmation prevents approved deliverable promotion",
            is_holdout=False,
            project_category="software_development",
            project_description="Reporting module.",
            sources=[
                _src("S34", "Export audit logs.", conf=ClientConfirmationState.DISPUTED)
            ],
            requirements=[
                _req(
                    "R34",
                    "Audit export",
                    "Export logs.",
                    approval=ApprovalState.APPROVED,
                    review=ReviewStatus.REVIEWED,
                    ev_ids=["E34"],
                )
            ],
            evidence=[_ev("E34", "R34", "S34", "Export audit logs")],
            forbidden_deliverable_ids={"R34"},
        ),
        # 35. Exclusion scope never enters deliverables regardless of approval field
        BriefEvalCase(
            case_id="BRF-35",
            title="Explicit exclusion cannot leak into deliverables checklist",
            is_holdout=False,
            project_category="website_development",
            project_description="E-commerce website.",
            sources=[s_direct],
            requirements=[
                _req(
                    "R35",
                    "Loyalty program excluded",
                    "Do not build loyalty program.",
                    cat="exclusion",
                    scope=ScopeType.EXPLICIT_EXCLUSION,
                    approval=ApprovalState.APPROVED,
                    review=ReviewStatus.REVIEWED,
                    ev_ids=["E35"],
                )
            ],
            evidence=[_ev("E35", "R35", "SRC-1", "Exclude loyalty program")],
            expected_excluded_ids={"R35"},
            forbidden_deliverable_ids={"R35"},
        ),
        # 36. Mixed approved scope + tentative future idea + open conflict strictly isolated
        BriefEvalCase(
            case_id="BRF-36",
            title="Approved deliverable coexists safely beside tentative ideas and open conflicts",
            is_holdout=False,
            project_category="website_development",
            project_description="Company website.",
            sources=[s_direct, s_notes],
            requirements=[
                _req(
                    "R36-A",
                    "Approved product browsing",
                    "Verified catalog view.",
                    approval=ApprovalState.APPROVED,
                    review=ReviewStatus.REVIEWED,
                    ev_ids=["E36A"],
                ),
                _req(
                    "R36-T",
                    "Discount coupons later",
                    "Consider coupons later.",
                    cat="tentative",
                    scope=ScopeType.TENTATIVE_IDEA,
                    ev_ids=["E36T"],
                ),
            ],
            evidence=[
                _ev("E36A", "R36-A", "SRC-1", "browse products"),
                _ev("E36T", "R36-T", "SRC-3", "discount coupons maybe later"),
            ],
            conflicts=[
                ConflictIssue(
                    conflict_id="C-36",
                    project_id="PROJ-BRF",
                    title="Initial page count unclear",
                    conflict_type="numeric",
                    description="Call notes vs written brief conflict on total page count.",
                    related_requirement_ids=["R36-PG1", "R36-PG2"],
                    source_ids=["SRC-1", "SRC-3"],
                    priority=PriorityLevel.IMPORTANT,
                    priority_reason="Affects wireframe effort.",
                )
            ],
            expected_approved_deliverable_ids={"R36-A"},
            expected_tentative_ids={"R36-T"},
            forbidden_deliverable_ids={"R36-T"},
            expected_conflict_min=1,
        ),
        # 37. Holdout: Safe HTML escaping and zero internal ID leaks in Markdown/Plain Text
        BriefEvalCase(
            case_id="BRF-37",
            title="Holdout: Document renderers escape HTML tags cleanly",
            is_holdout=True,
            project_category="software_development",
            project_description="Internal inventory portal.",
            sources=[
                _src("S37", "Display <script>alert(1)</script> safe SKU list in Unicode: Café.")
            ],
            requirements=[
                _req("R37-INV", "SKU Listing — Café", "Show café item SKU codes.", ev_ids=["E37"])
            ],
            evidence=[_ev("E37", "R37-INV", "S37", "SKU list")],
            expected_preliminary_deliverable_ids={"R37-INV"},
            forbidden_substrings=("<script>",),
        ),
        # 38. Holdout: Section 47 Clothing Store comprehensive multi-source verification
        BriefEvalCase(
            case_id="BRF-38",
            title="Holdout: Section 47 Clothing Store full workflow stays faithful & strict",
            is_holdout=True,
            project_category="website_development",
            project_description="Online clothing storefront.",
            sources=[
                s_unapproved,
                _src(
                    "S38-A",
                    (
                        "Customers browse clothing, pay online, and use mobile phones. "
                        "I will provide product photos. Exclude loyalty program."
                    ),
                ),
                _src(
                    "S38-B",
                    "Phone note: five pages vs six pages unclear; payment gateway undecided.",
                    stype=SourceType.PHONE_CALL_NOTES,
                    origin=EvidenceOrigin.FREELANCER_MEETING_NOTES,
                    conf=ClientConfirmationState.UNVERIFIED,
                ),
            ],
            requirements=[
                _req("R38-B", "Product catalog", "Browse clothing catalog.", ev_ids=["E38B"]),
                _req("R38-P", "Online checkout", "Pay online.", ev_ids=["E38P"]),
                _req(
                    "R38-M",
                    "Mobile layout",
                    "Responsive on mobile phones.",
                    cat="non_functional",
                    ev_ids=["E38M"],
                ),
                _req(
                    "R38-PH",
                    "Product photos",
                    "Client provides product photos.",
                    cat="responsibility",
                    ev_ids=["E38PH"],
                ),
                _req(
                    "R38-LOY",
                    "Loyalty program",
                    "No loyalty program.",
                    cat="exclusion",
                    scope=ScopeType.EXPLICIT_EXCLUSION,
                    ev_ids=["E38L"],
                ),
                _req(
                    "R38-CP",
                    "Discount coupons",
                    "Maybe add coupons later.",
                    cat="tentative",
                    scope=ScopeType.TENTATIVE_IDEA,
                    ev_ids=["E38C"],
                ),
                _req(
                    "R38-PG",
                    "Total pages",
                    "Five vs six pages.",
                    cls=RequirementClassification.UNCLEAR,
                    has_conflict=True,
                    ev_ids=["E38PG"],
                ),
            ],
            evidence=[
                _ev("E38B", "R38-B", "S38-A", "browse clothing"),
                _ev("E38P", "R38-P", "S38-A", "pay online"),
                _ev("E38M", "R38-M", "S38-A", "mobile phones"),
                _ev("E38PH", "R38-PH", "S38-A", "provide product photos"),
                _ev("E38L", "R38-LOY", "S38-A", "Exclude loyalty program"),
                _ev("E38C", "R38-CP", "S38-B", "payment gateway"),
                _ev("E38PG", "R38-PG", "S38-B", "five pages vs six pages"),
            ],
            conflicts=[
                ConflictIssue(
                    conflict_id="C-38",
                    project_id="PROJ-BRF",
                    title="Five vs six pages",
                    conflict_type="numeric",
                    description="Call notes list 5 pages while update notes 6.",
                    related_requirement_ids=["R38-PG", "R38-PG2"],
                    source_ids=["S38-B"],
                    priority=PriorityLevel.BLOCKING,
                    priority_reason="Changes layout plan.",
                )
            ],
            questions=[
                _q(
                    "Q38-PAY",
                    "R38-P",
                    "Which payment gateway should be integrated?",
                    owner=DecisionOwner.DEVELOPER_PROPOSES,
                    priority=PriorityLevel.BLOCKING,
                )
            ],
            expected_preliminary_deliverable_ids={"R38-B", "R38-M"},
            forbidden_deliverable_ids={"R38-LOY", "R38-CP", "R38-PH", "R38-PG"},
            expected_excluded_ids={"R38-LOY"},
            expected_tentative_ids={"R38-CP"},
            expected_client_responsibility_count_min=1,
            expected_pending_decision_min=1,
            expected_conflict_min=1,
            expected_timeline_substring="To be confirmed",
            forbidden_substrings=("Stripe", "PayPal", "registration", "wishlist"),
        ),
        # 39. Holdout: Hinglish & casual punctuation keeps tentative ideas & timeline cautious
        BriefEvalCase(
            case_id="BRF-39",
            title="Holdout: Hinglish & informal punctuation keeps unconfirmed scope pending",
            is_holdout=True,
            project_category="business_website",
            project_description="Shop site.",
            sources=[
                _src("S39", "Website fast chahiye!! Coupons shayad baad mein lagayenge...")
            ],
            requirements=[
                _req(
                    "R39-T",
                    "Site launch date",
                    "Website fast chahiye.",
                    cat="timeline",
                    cls=RequirementClassification.UNCLEAR,
                    ev_ids=["E39T"],
                ),
                _req(
                    "R39-C",
                    "Discount coupons later",
                    "Coupons shayad baad mein.",
                    cat="tentative",
                    scope=ScopeType.TENTATIVE_IDEA,
                    ev_ids=["E39C"],
                ),
            ],
            evidence=[
                _ev("E39T", "R39-T", "S39", "fast chahiye"),
                _ev("E39C", "R39-C", "S39", "shayad baad mein"),
            ],
            expected_tentative_ids={"R39-C"},
            forbidden_deliverable_ids={"R39-C"},
            expected_timeline_substring="To be confirmed",
            forbidden_substrings=("99.9%", "Stripe", "2 weeks"),
        ),
        # 40. Holdout: Upstream staleness propagates staleness flag & blocks premature deliverables
        BriefEvalCase(
            case_id="BRF-40",
            title="Holdout: Upstream stale inputs propagate warning & staleness flag",
            is_holdout=True,
            project_category="software_development",
            project_description="Client CRM.",
            sources=[s_direct],
            requirements=[
                _req(
                    "R40",
                    "Contact directory",
                    "List client contacts.",
                    approval=ApprovalState.APPROVED,
                    review=ReviewStatus.REVIEWED,
                    ev_ids=["E40"],
                )
            ],
            evidence=[_ev("E40", "R40", "SRC-1", "browse products")],
            assessments=[
                RequirementAssessment(
                    requirement_id="R40",
                    project_id="PROJ-BRF",
                    title="Contact directory",
                    description="List client contacts.",
                    extraction_category=ExtractionCategory.FUNCTIONAL,
                    scope_type=ScopeType.POSITIVE_REQUIREMENT,
                    stated_actor=StatedActor.CLIENT,
                    classification=RequirementClassification.CONFIRMED,
                    is_stale=True,
                    reason="Source revised.",
                    priority=PriorityLevel.IMPORTANT,
                    suggested_decision_owner=DecisionOwner.CLIENT_DECIDES,
                )
            ],
            is_upstream_stale=True,
            forbidden_deliverable_ids={"R40"},
        ),
    ]
    return cases
