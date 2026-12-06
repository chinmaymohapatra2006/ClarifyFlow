"""Deterministic Engine 4 aggregation, filtering, responsibility, and timeline logic."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

from app.engines.brief_document import BriefDocumentBuilder
from app.engines.brief_quality import build_traceability_report, evaluate_brief_quality
from app.engines.brief_templates import build_template_sections
from app.schemas.ambiguity import (
    AmbiguityAnalysisResult,
    ConflictIssue,
    MissingDecisionIssue,
    RequirementAssessment,
)
from app.schemas.brief import (
    BriefAssumptionProposalItem,
    BriefConflictItem,
    BriefConstraintItem,
    BriefEvidenceLink,
    BriefExclusionItem,
    BriefPendingDecisionItem,
    BriefResponsibilityItem,
    BriefRevisionSummary,
    BriefScopeItem,
    BriefTentativeItem,
    DeliverableItem,
    ProjectBrief,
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
    RequirementClassification,
    ReviewStatus,
    ScopeType,
    SourceType,
)
from app.schemas.evidence import EvidenceRecord
from app.schemas.extraction import StatedActor
from app.schemas.reconciliation import ReconciliationProposal, WorkingDraftRequirement
from app.schemas.requirement import RequirementRecord
from app.schemas.source import MEETING_NOTE_SOURCE_TYPES, SourceRecord
from app.services.deliverables_filter import evaluate_brief_deliverables

_DEV_OBLIGATION_RE = re.compile(
    r"\b(?:(?:the\s+)?developer|team|agency)\s+(?:will|shall|must|can|should)?\s*"
    r"(?:upload|deploy|configure|host|build|handle|manage|migrate|maintain|integrate|provide)\b",
    re.IGNORECASE,
)

_CLIENT_OBLIGATION_RE = re.compile(
    r"\b(?:(?:the\s+)?client|store\s+owner|merchant|\bi)\s+"
    r"(?:will|shall|must|can|is\s+going\s+to)?\s*"
    r"(?:provides?|suppl(?:y|ies)|furnish(?:es)?|sends?|shares?|prepares?|pays?|"
    r"covers?|absorbs?|delivers?|manages?|uploads?)\b|"
    r"\bclient[- ](?:provided|supplied)\b",
    re.IGNORECASE,
)

_UNASSIGNED_RESP_RE = re.compile(
    r"\b(?:needs\s+to\s+upload|to\s+be\s+provided|who\s+will\s+(?:upload|provide|pay|handle|manage)|"
    r"ownership\s+unclear|responsibility\s+(?:unclear|unspecified))\b",
    re.IGNORECASE,
)

_BUDGET_RE = re.compile(
    r"(?:\bbudget\b[^.!?\n]*|[$₹€£]\s*\d[\d,]*(?:k|m)?|\b\d[\d,]*\s*(?:k|usd|inr|eur)\b)",
    re.IGNORECASE,
)

_APPROX_RE = re.compile(r"\b(?:around|approx(?:imately)?|about|roughly|estimate[sd]?)\b|~", re.I)

_CURRENCY_RE = re.compile(r"(?:[$₹€£]|\b(?:usd|inr|eur|gbp|dollars?|rupees?|euros?)\b)", re.I)

_FULL_DATE_RE = re.compile(
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2},\s*20\d{2}\b|"
    r"\b20\d{2}-\d{2}-\d{2}\b",
    re.IGNORECASE,
)

_PARTIAL_DATE_RE = re.compile(
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}\b",
    re.IGNORECASE,
)

_RELATIVE_DURATION_RE = re.compile(
    r"\b(?:within\s+)?(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve)\s+"
    r"(?:days?|weeks?|months?)\b",
    re.IGNORECASE,
)

_VAGUE_TIME_RE = re.compile(
    r"\b(?:asap|as\s+soon\s+as\s+possible|soon|urgent|urgently|jaldi|quickly)\b",
    re.IGNORECASE,
)

_EXPLICIT_USER_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bcustomers?\b|\bshoppers?\b|\bbuyers?\b", re.I), "customers"),
    (re.compile(r"\bstore\s+owners?\b|\bmerchants?\b", re.I), "store owners"),
    (re.compile(r"\badmins?\b|\badministrators?\b", re.I), "administrators"),
    (re.compile(r"\bpatients?\b", re.I), "patients"),
    (re.compile(r"\bdoctors?\b|\bclinicians?\b", re.I), "clinicians"),
    (re.compile(r"\bstudents?\b|\blearners?\b", re.I), "students"),
    (re.compile(r"\bteachers?\b|\binstructors?\b", re.I), "instructors"),
    (re.compile(r"\bstaff\b|\bemployees?\b|\boperators?\b", re.I), "staff/operators"),
)

_NON_FUNCTIONAL_CATS = frozenset({"non_functional", "constraint"})


@dataclass
class AggregatedBriefInputs:
    """Normalized Engine 1-3 + Reconciliation facts validated for single-project assembly."""

    project_id: str
    title: str
    project_category: str
    project_description: str
    sources_by_id: dict[str, SourceRecord] = field(default_factory=dict)
    evidence_by_id: dict[str, EvidenceRecord] = field(default_factory=dict)
    requirements: list[RequirementRecord] = field(default_factory=list)
    drafts_by_req_id: dict[str, WorkingDraftRequirement] = field(default_factory=dict)
    assessments_by_req_id: dict[str, RequirementAssessment] = field(default_factory=dict)
    missing_decisions: list[MissingDecisionIssue] = field(default_factory=list)
    conflicts: list[ConflictIssue] = field(default_factory=list)
    decisions: list[DecisionRecord] = field(default_factory=list)
    questions: list[ClarificationQuestion] = field(default_factory=list)
    responses: list[ClarificationResponse] = field(default_factory=list)
    reconciliation_proposals: list[ReconciliationProposal] = field(default_factory=list)
    stale_req_ids: set[str] = field(default_factory=set)
    source_fingerprint: str = "unlinked"
    extraction_run_id: str | None = None
    analysis_run_id: str | None = None
    clarification_run_id: str | None = None
    version: int = 1


def _build_evidence_record_from_assessment(
    req_id: str,
    assessment: RequirementAssessment,
    sources_by_id: dict[str, SourceRecord],
) -> list[EvidenceRecord]:
    """Convert Assessment ExtractionEvidenceItem entries into canonical EvidenceRecord."""
    records: list[EvidenceRecord] = []
    for item in assessment.evidence:
        ev = item.evidence
        # Preserve stored status; downgrade to missing_source if source was deleted.
        status = ev.verification_status
        if ev.source_id not in sources_by_id:
            status = EvidenceVerificationStatus.MISSING_SOURCE
        records.append(
            ev.model_copy(
                update={
                    "requirement_id": ev.requirement_id or req_id,
                    "verification_status": status,
                }
            )
        )
    return records


def normalize_brief_inputs(
    *,
    project_id: str,
    title: str,
    project_category: str,
    project_description: str,
    sources: list[SourceRecord],
    requirements: list[RequirementRecord],
    evidence: list[EvidenceRecord],
    decisions: list[DecisionRecord],
    questions: list[ClarificationQuestion],
    analysis_result: AmbiguityAnalysisResult | None = None,
    clarification_run: ClarificationRunResult | None = None,
    working_draft_requirements: list[WorkingDraftRequirement] | None = None,
    reconciliation_proposals: list[ReconciliationProposal] | None = None,
    source_fingerprint: str = "unlinked",
    extraction_run_id: str | None = None,
    analysis_run_id: str | None = None,
    clarification_run_id: str | None = None,
    version: int = 1,
) -> AggregatedBriefInputs:
    """Aggregate Engine 1-3 + Reconciliation inputs while enforcing project isolation."""
    sources_by_id = {s.source_id: s for s in sources}
    evidence_by_id = {e.evidence_id: e for e in evidence}
    drafts_by_id = {d.requirement_id: d for d in (working_draft_requirements or [])}

    assessments_by_id: dict[str, RequirementAssessment] = {}
    missing_decisions: list[MissingDecisionIssue] = []
    conflicts: list[ConflictIssue] = []

    if analysis_result is not None:
        assessments_by_id = {a.requirement_id: a for a in analysis_result.assessments}
        missing_decisions = list(analysis_result.missing_decisions)
        conflicts = list(analysis_result.conflicts)
        analysis_run_id = analysis_run_id or analysis_result.analysis_id
        extraction_run_id = extraction_run_id or analysis_result.extraction_run_id
        if source_fingerprint == "unlinked":
            source_fingerprint = analysis_result.source_fingerprint

    # Merge clarification run state without duplicating inputs
    merged_questions = list(questions)
    merged_decisions = list(decisions)
    merged_responses: list[ClarificationResponse] = []
    if clarification_run is not None:
        clarification_run_id = clarification_run_id or clarification_run.clarification_run_id
        if not merged_questions:
            merged_questions = list(clarification_run.questions)
        if not merged_decisions:
            merged_decisions = list(clarification_run.decisions)
        merged_responses = list(clarification_run.responses)

    # Convert Engine 2 assessments into normalized RequirementRecord entries when explicit records
    # were not already provided (preserve explicit RequirementRecord items if supplied directly).
    normalized_reqs: list[RequirementRecord] = list(requirements)
    seen_req_ids = {r.requirement_id for r in normalized_reqs}
    stale_req_ids: set[str] = set()

    if analysis_result is not None and analysis_result.is_stale:
        stale_req_ids.update(assessments_by_id.keys())

    for a in assessments_by_id.values():
        ev_recs = _build_evidence_record_from_assessment(a.requirement_id, a, sources_by_id)
        for ev in ev_recs:
            if ev.evidence_id not in evidence_by_id:
                evidence_by_id[ev.evidence_id] = ev

        if a.requirement_id in seen_req_ids:
            continue

        draft = drafts_by_id.get(a.requirement_id)
        desc = draft.draft_description if draft is not None else a.description
        req_cls = draft.classification if draft is not None else a.classification
        req_scope = draft.scope_type if draft is not None else a.scope_type
        req_owner = draft.decision_owner if draft is not None else a.decision_owner
        # Human working-draft acceptance improves wording/clarity, never fabricates approval
        req_review = draft.review_status if draft is not None else a.review_status
        req_approval = (
            draft.approval_state
            if (
                draft is not None
                and draft.approval_state
                in {ApprovalState.AWAITING_APPROVAL, ApprovalState.REJECTED}
            )
            else ApprovalState.NOT_APPROVED
        )

        rec = RequirementRecord(
            requirement_id=a.requirement_id,
            project_id=a.project_id,
            title=a.title,
            description=desc,
            category=a.extraction_category,
            classification=req_cls,
            scope_type=req_scope,
            decision_owner=req_owner,
            approval_state=req_approval,
            review_status=req_review,
            priority=a.priority,
            evidence_ids=[ev.evidence.evidence_id for ev in a.evidence],
            reason=a.reason,
            has_conflict=a.has_conflict,
            conflict_note=a.ambiguity_notes[0] if (a.has_conflict and a.ambiguity_notes) else None,
        )
        normalized_reqs.append(rec)
        seen_req_ids.add(rec.requirement_id)

    # Mark requirements linked to stale reconciliation proposals cleanly
    for prop in reconciliation_proposals or []:
        if prop.is_stale:
            stale_req_ids.update(prop.related_requirement_ids)

    return AggregatedBriefInputs(
        project_id=project_id,
        title=title,
        project_category=project_category,
        project_description=project_description,
        sources_by_id=sources_by_id,
        evidence_by_id=evidence_by_id,
        requirements=normalized_reqs,
        drafts_by_req_id=drafts_by_id,
        assessments_by_req_id=assessments_by_id,
        missing_decisions=missing_decisions,
        conflicts=conflicts,
        decisions=merged_decisions,
        questions=merged_questions,
        responses=merged_responses,
        reconciliation_proposals=list(reconciliation_proposals or []),
        stale_req_ids=stale_req_ids,
        source_fingerprint=source_fingerprint,
        extraction_run_id=extraction_run_id,
        analysis_run_id=analysis_run_id,
        clarification_run_id=clarification_run_id,
        version=version,
    )


def _provenance_for_req(
    req: RequirementRecord,
    evidence_by_id: dict[str, EvidenceRecord],
    sources_by_id: dict[str, SourceRecord],
) -> tuple[list[str], list[str], ClientConfirmationState, str]:
    ev_ids: list[str] = []
    src_ids: list[str] = []
    supporting_sources: list[SourceRecord] = []

    for eid in req.evidence_ids:
        ev = evidence_by_id.get(eid)
        if ev is None:
            continue
        ev_ids.append(eid)
        src = sources_by_id.get(ev.source_id)
        if src is not None:
            supporting_sources.append(src)
            if src.source_id not in src_ids:
                src_ids.append(src.source_id)

    if not supporting_sources:
        return (
            ev_ids,
            src_ids,
            ClientConfirmationState.UNVERIFIED,
            "No verified source evidence linked.",
        )

    has_approved_src = any(
        src.client_confirmation == ClientConfirmationState.CLIENT_APPROVED
        for src in supporting_sources
    )
    only_meeting = all(
        src.source_type in MEETING_NOTE_SOURCE_TYPES for src in supporting_sources
    )

    if req.approval_state == ApprovalState.APPROVED and has_approved_src:
        conf = ClientConfirmationState.CLIENT_APPROVED
        note = "Verified client-approved requirement backed by direct source evidence."
    elif only_meeting:
        conf = ClientConfirmationState.UNVERIFIED
        note = "Recorded in freelancer meeting/call notes (unverified client confirmation)."
    else:
        conf = ClientConfirmationState.CLIENT_STATED
        note = "Supported by direct client communication (client approval pending)."

    return ev_ids, src_ids, conf, note


def _classify_responsibility_owner(
    req: RequirementRecord,
    assessment: RequirementAssessment | None,
) -> Literal["client", "developer", "unassigned"] | None:
    """Identify whether a requirement describes a responsibility obligation vs product feature."""
    text = f"{req.title} {req.description}".strip()
    is_resp_cat = req.category == "responsibility"

    if _DEV_OBLIGATION_RE.search(text):
        return "developer"
    if _CLIENT_OBLIGATION_RE.search(text):
        return "client"
    if assessment is not None and assessment.stated_actor == StatedActor.CLIENT and is_resp_cat:
        return "client"
    if assessment is not None and assessment.stated_actor == StatedActor.DEVELOPER and is_resp_cat:
        return "developer"
    if is_resp_cat or _UNASSIGNED_RESP_RE.search(text):
        return "unassigned"
    return None


def _compose_timeline_summary(
    *,
    requirements: list[RequirementRecord],
    questions: list[ClarificationQuestion],
    responses: list[ClarificationResponse],
    drafts_by_req_id: dict[str, WorkingDraftRequirement],
    sources: list[SourceRecord],
) -> tuple[str, list[BriefConstraintItem]]:
    """Safely format supported timeline & deadline text without inventing dates."""
    timeline_candidates: list[str] = []
    constraints: list[BriefConstraintItem] = []

    # 1. Check accepted working draft wording or verified requirements in timeline category
    for req in requirements:
        if req.category == "timeline" and req.scope_type == ScopeType.POSITIVE_REQUIREMENT:
            draft = drafts_by_req_id.get(req.requirement_id)
            text = (draft.draft_description if draft else req.description).strip()
            timeline_candidates.append(text)

    # 2. Check verified direct client clarification answers for timeline questions
    q_by_id = {q.question_id: q for q in questions}
    for resp in responses:
        q = q_by_id.get(resp.question_id)
        if q is not None and (
            "date" in q.question_text.lower()
            or "deadline" in q.question_text.lower()
            or q.question_group == "timeline"
        ):
            if resp.response_text and resp.client_confirmation in {
                ClientConfirmationState.CLIENT_APPROVED,
                ClientConfirmationState.CLIENT_STATED,
            }:
                timeline_candidates.append(resp.response_text.strip())

    # 3. Also inspect raw timeline statements in direct sources only as non-binding context
    if not timeline_candidates:
        for src in sources:
            if _RELATIVE_DURATION_RE.search(src.content) or _FULL_DATE_RE.search(src.content):
                timeline_candidates.append(src.content.strip())

    combined = " ".join(timeline_candidates)
    full_m = _FULL_DATE_RE.search(combined)
    partial_m = _PARTIAL_DATE_RE.search(combined) if not full_m else None
    rel_m = _RELATIVE_DURATION_RE.search(combined)
    vague_m = _VAGUE_TIME_RE.search(combined)

    if full_m:
        date_val = full_m.group(0)
        summary = (
            f"Target completion date indicated as {date_val} "
            "(subject to formal schedule sign-off)."
        )
        constraints.append(
            BriefConstraintItem(
                constraint_id="CST-TIMELINE",
                constraint_type="timeline",
                statement=summary,
                is_approximate=False,
                requires_confirmation=True,
            )
        )
        return summary, constraints

    if rel_m:
        dur = rel_m.group(0)
        summary = (
            f"Relative duration stated: '{dur}' "
            "(start date not specified; formal delivery date to be confirmed)."
        )
        constraints.append(
            BriefConstraintItem(
                constraint_id="CST-TIMELINE-REL",
                constraint_type="timeline",
                statement=summary,
                is_approximate=True,
                requires_confirmation=True,
            )
        )
        return summary, constraints

    if partial_m:
        part = partial_m.group(0)
        summary = (
            f"Partial date stated: '{part}' "
            "(year and final milestone commitment to be confirmed)."
        )
        constraints.append(
            BriefConstraintItem(
                constraint_id="CST-TIMELINE-PARTIAL",
                constraint_type="timeline",
                statement=summary,
                is_approximate=True,
                requires_confirmation=True,
            )
        )
        return summary, constraints

    if vague_m or timeline_candidates:
        return "To be confirmed (only urgency/unconfirmed wording such as ASAP was stated).", []

    return "To be confirmed.", []


def _extract_target_users(
    sources: list[SourceRecord], requirements: list[RequirementRecord]
) -> str:
    corpus = " ".join(
        [*(s.content for s in sources), *(f"{r.title} {r.description}" for r in requirements)]
    )
    found: list[str] = []
    for pattern, label in _EXPLICIT_USER_PATTERNS:
        if pattern.search(corpus) and label not in found:
            found.append(label)
    if not found:
        return "To be confirmed."
    return f"Explicitly stated user groups: {', '.join(found)}."


_DEDUP_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "for",
        "of",
        "to",
        "in",
        "on",
        "and",
        "or",
        "with",
        "should",
        "must",
        "can",
        "will",
        "need",
        "needs",
        "website",
        "online",
        "store",
        "feature",
        "functionality",
        "system",
        "support",
        "users",
        "customers",
        "client",
        "provide",
        "include",
    }
)


def _norm_tokens(text: str) -> set[str]:
    raw_words = re.findall(r"[a-z0-9]+", text.lower())
    out: set[str] = set()
    for word in raw_words:
        if word in _DEDUP_STOPWORDS or len(word) <= 2:
            continue
        stem = word[:-1] if len(word) > 4 and word.endswith("s") else word
        out.add(stem)
    return out


def _deduplicate_equivalent_requirements(
    requirements: list[RequirementRecord],
    active_conflict_req_ids: set[str],
) -> list[RequirementRecord]:
    """Consolidate semantically equivalent non-conflicting records while keeping all evidence."""
    deduped: list[RequirementRecord] = []
    deduped_tokens: list[set[str]] = []

    for req in requirements:
        if (
            req.has_conflict
            or req.requirement_id in active_conflict_req_ids
            or req.scope_type != ScopeType.POSITIVE_REQUIREMENT
        ):
            deduped.append(req)
            deduped_tokens.append(set())
            continue

        tokens = _norm_tokens(f"{req.title} {req.description}")
        matched_idx: int | None = None
        if len(tokens) >= 2:
            for idx, existing in enumerate(deduped):
                if (
                    existing.has_conflict
                    or existing.requirement_id in active_conflict_req_ids
                    or existing.category != req.category
                    or existing.classification != req.classification
                    or existing.scope_type != req.scope_type
                    or existing.approval_state != req.approval_state
                ):
                    continue
                other_tokens = deduped_tokens[idx]
                if len(other_tokens) < 2:
                    continue
                inter = tokens & other_tokens
                union = tokens | other_tokens
                if len(inter) >= 2 and (
                    len(inter) / min(len(tokens), len(other_tokens)) >= 0.9
                    or (union and len(inter) / len(union) >= 0.72)
                ):
                    matched_idx = idx
                    break

        if matched_idx is None:
            deduped.append(req)
            deduped_tokens.append(tokens)
            continue

        existing = deduped[matched_idx]
        merged_ev = list(dict.fromkeys([*existing.evidence_ids, *req.evidence_ids]))
        deduped[matched_idx] = existing.model_copy(update={"evidence_ids": merged_ev})

    return deduped


def _compose_deterministic_overview(
    *,
    title: str,
    description: str,
    supported_titles: list[str],
    target_users: str,
    exclusions: list[BriefExclusionItem],
    pending_count: int,
) -> str:
    base = (description or "").strip().rstrip(".")
    core_titles = list(dict.fromkeys(t.strip() for t in supported_titles if t.strip()))[:6]

    parts: list[str] = []
    if base and base.lower() != title.strip().lower():
        parts.append(f"This project involves {title}: {base}.")
    else:
        parts.append(f"This project involves developing {title}.")

    if core_titles:
        parts.append(f"Supported scope covers: {', '.join(core_titles)}.")
    if target_users and "to be confirmed" not in target_users.lower():
        parts.append(target_users)
    if exclusions:
        parts.append(
            f"Excluded from current scope: {', '.join(e.title for e in exclusions)}."
        )
    if pending_count > 0:
        parts.append(
            f"This draft remains pending review with {pending_count} open decision(s) "
            "marked to be confirmed."
        )
    return " ".join(parts)


def compose_deterministic_brief(
    inputs: AggregatedBriefInputs,
    *,
    existing_section_notes: dict[str, str] | None = None,
    previous_revisions: list[BriefRevisionSummary] | None = None,
) -> ProjectBrief:
    """Compose a strictly verified, evidence-linked draft ProjectBrief without AI calls."""
    now = datetime.now(UTC)

    # Identify active conflict requirement IDs cleanly across Engine 2 conflicts & req flags
    active_conflict_req_ids: set[str] = {
        rid for c in inputs.conflicts for rid in c.related_requirement_ids
    }
    for req in inputs.requirements:
        if req.has_conflict:
            active_conflict_req_ids.add(req.requirement_id)

    client_resps: list[BriefResponsibilityItem] = []
    dev_resps: list[BriefResponsibilityItem] = []
    unassigned_resps: list[BriefResponsibilityItem] = []
    client_only_req_ids: set[str] = set()

    functional_items: list[BriefScopeItem] = []
    non_functional_items: list[BriefScopeItem] = []
    pending_scope_items: list[BriefScopeItem] = []
    confirmed_positive_reqs: list[RequirementRecord] = []

    exclusion_items: list[BriefExclusionItem] = []
    tentative_items: list[BriefTentativeItem] = []
    constraint_items: list[BriefConstraintItem] = []
    budget_statements_seen: set[str] = set()

    # Build response index per requirement
    resp_by_req: dict[str, list[str]] = {}
    for resp in inputs.responses:
        resp_by_req.setdefault(resp.related_requirement_id, []).append(resp.response_id)

    deduped_requirements = _deduplicate_equivalent_requirements(
        inputs.requirements, active_conflict_req_ids
    )

    for req in deduped_requirements:
        rid = req.requirement_id
        assessment = inputs.assessments_by_req_id.get(rid)
        draft = inputs.drafts_by_req_id.get(rid)
        ev_ids, src_ids, client_conf, prov_note = _provenance_for_req(
            req, inputs.evidence_by_id, inputs.sources_by_id
        )
        has_valid_ev = bool(
            ev_ids
            and any(
                inputs.evidence_by_id[eid].verification_status
                == EvidenceVerificationStatus.VERIFIED_EXACT_MATCH
                and inputs.evidence_by_id[eid].source_id in inputs.sources_by_id
                for eid in ev_ids
                if eid in inputs.evidence_by_id
            )
        )

        if req.scope_type == ScopeType.EXPLICIT_EXCLUSION:
            exclusion_items.append(
                BriefExclusionItem(
                    requirement_id=rid,
                    title=req.title,
                    description=req.description,
                    evidence_ids=ev_ids,
                    source_ids=src_ids,
                    provenance_note=prov_note,
                    has_conflict=rid in active_conflict_req_ids,
                )
            )
            continue

        if req.scope_type == ScopeType.TENTATIVE_IDEA:
            tentative_items.append(
                BriefTentativeItem(
                    requirement_id=rid,
                    title=req.title,
                    description=req.description,
                    evidence_ids=ev_ids,
                    source_ids=src_ids,
                    decision_status="tentative_not_approved",
                    provenance_note=prov_note,
                )
            )
            continue

        resp_owner = _classify_responsibility_owner(req, assessment)
        if resp_owner == "client":
            client_only_req_ids.add(rid)
            client_resps.append(
                BriefResponsibilityItem(
                    item_id=f"RESP-{rid}",
                    owner="client",
                    statement=req.description or req.title,
                    related_requirement_id=rid,
                    evidence_ids=ev_ids,
                    source_ids=src_ids,
                    provenance_note=prov_note,
                    requires_confirmation=client_conf != ClientConfirmationState.CLIENT_APPROVED,
                )
            )
            continue
        if resp_owner == "developer":
            dev_resps.append(
                BriefResponsibilityItem(
                    item_id=f"RESP-{rid}",
                    owner="developer",
                    statement=req.description or req.title,
                    related_requirement_id=rid,
                    evidence_ids=ev_ids,
                    source_ids=src_ids,
                    provenance_note=prov_note,
                    requires_confirmation=client_conf != ClientConfirmationState.CLIENT_APPROVED,
                )
            )
            # Developer operational obligations (uploading client photos, configuring) stay in
            # developer_responsibilities cleanly without double-counting as missing info.
            if req.category == "responsibility":
                continue
        elif resp_owner == "unassigned":
            unassigned_resps.append(
                BriefResponsibilityItem(
                    item_id=f"RESP-{rid}",
                    owner="unassigned",
                    statement=(
                        f"{req.description or req.title} (Responsible party: To be confirmed.)"
                    ),
                    related_requirement_id=rid,
                    evidence_ids=ev_ids,
                    source_ids=src_ids,
                    provenance_note=prov_note,
                    requires_confirmation=True,
                )
            )
            continue

        # Budget constraints check preserving approximate value & missing currency
        if _BUDGET_RE.search(f"{req.title} {req.description}"):
            stmt = req.description.strip()
            has_currency = bool(_CURRENCY_RE.search(stmt))
            is_approx = bool(_APPROX_RE.search(stmt))
            caveat = "" if has_currency else " (currency not specified — to be confirmed)"
            full_stmt = f"{stmt}{caveat}".strip()
            if full_stmt not in budget_statements_seen:
                budget_statements_seen.add(full_stmt)
                constraint_items.append(
                    BriefConstraintItem(
                        constraint_id=f"CST-{rid}",
                        constraint_type="budget",
                        statement=full_stmt,
                        related_requirement_id=rid,
                        evidence_ids=ev_ids,
                        source_ids=src_ids,
                        is_approximate=is_approx or not has_currency,
                        requires_confirmation=True,
                    )
                )

        if (
            req.scope_type == ScopeType.DEVELOPER_PROPOSAL
            or req.decision_owner == DecisionOwner.DEVELOPER_PROPOSES
        ):
            pass  # Proposal items handled cleanly in assumptions_and_proposals below

        scope_item = BriefScopeItem(
            requirement_id=rid,
            title=req.title,
            description=draft.draft_description if draft is not None else req.description,
            category=req.category,
            classification=req.classification,
            scope_type=req.scope_type,
            approval_state=req.approval_state,
            review_status=draft.review_status if draft is not None else req.review_status,
            client_confirmation=client_conf,
            decision_owner=req.decision_owner,
            priority=req.priority,
            evidence_ids=ev_ids,
            source_ids=src_ids,
            response_ids=resp_by_req.get(rid, []),
            revision=draft.revision if draft is not None else 1,
            provenance_note=prov_note,
            has_conflict=rid in active_conflict_req_ids,
            requires_human_review=(req.approval_state != ApprovalState.APPROVED),
        )

        is_clear_positive = (
            req.scope_type == ScopeType.POSITIVE_REQUIREMENT
            and req.classification == RequirementClassification.CONFIRMED
            and has_valid_ev
            and rid not in active_conflict_req_ids
        )

        if req.category in _NON_FUNCTIONAL_CATS:
            if is_clear_positive:
                non_functional_items.append(scope_item)
                constraint_items.append(
                    BriefConstraintItem(
                        constraint_id=f"CST-{rid}",
                        constraint_type="non_functional",
                        statement=scope_item.description,
                        related_requirement_id=rid,
                        evidence_ids=ev_ids,
                        source_ids=src_ids,
                        is_approximate=False,
                        requires_confirmation=req.approval_state != ApprovalState.APPROVED,
                    )
                )
            else:
                pending_scope_items.append(scope_item)
        elif req.category == "timeline":
            if is_clear_positive:
                confirmed_positive_reqs.append(req)
            else:
                pending_scope_items.append(scope_item)
        elif is_clear_positive:
            functional_items.append(scope_item)
            confirmed_positive_reqs.append(req)
        else:
            pending_scope_items.append(scope_item)

    # Scan raw sources for uncaptured budget phrases without inventing currency
    for src in inputs.sources_by_id.values():
        m_bud = _BUDGET_RE.search(src.content)
        if m_bud:
            raw_b = m_bud.group(0).strip()
            has_curr = bool(_CURRENCY_RE.search(raw_b))
            stmt = raw_b if has_curr else f"{raw_b} (currency missing — to be confirmed)"
            if not any(raw_b.lower() in s.lower() for s in budget_statements_seen):
                budget_statements_seen.add(stmt)
                constraint_items.append(
                    BriefConstraintItem(
                        constraint_id=f"CST-SRC-{src.source_id}",
                        constraint_type="budget",
                        statement=stmt,
                        source_ids=[src.source_id],
                        is_approximate=True,
                        requires_confirmation=True,
                    )
                )

    # Strict 10-rule Deliverable Eligibility Filter
    req_revisions = {rid: d.revision for rid, d in inputs.drafts_by_req_id.items()}
    eval_res = evaluate_brief_deliverables(
        deduped_requirements,
        inputs.evidence_by_id,
        inputs.sources_by_id,
        active_conflict_req_ids=active_conflict_req_ids,
        stale_req_ids=inputs.stale_req_ids,
        client_responsibility_req_ids=client_only_req_ids,
        requirement_revisions=req_revisions,
    )

    approved_deliverables: list[DeliverableItem] = list(eval_res.confirmed_deliverables)
    preliminary_deliverables: list[DeliverableItem] = list(
        eval_res.pending_verification_deliverables
    )

    # Conflicts section
    brief_conflicts: list[BriefConflictItem] = [
        BriefConflictItem(
            conflict_id=c.conflict_id,
            title=c.title,
            conflict_type=c.conflict_type,
            description=c.description,
            statements=list(c.statements),
            related_requirement_ids=list(c.related_requirement_ids),
            source_ids=list(c.source_ids),
            evidence_ids=list(c.evidence_ids),
            priority=c.priority,
            review_status=c.review_status,
        )
        for c in inputs.conflicts
    ]

    # Pending Decisions & Question linkages
    q_by_issue: dict[str, ClarificationQuestion] = {}
    q_by_req: dict[str, ClarificationQuestion] = {}
    for q in inputs.questions:
        for iid in q.related_issue_ids:
            q_by_issue.setdefault(iid, q)
        for rid in q.related_requirement_ids or [q.related_requirement_id]:
            q_by_req.setdefault(rid, q)

    dec_by_req: dict[str, DecisionRecord] = {d.requirement_id: d for d in inputs.decisions}
    unresolved_items: list[BriefPendingDecisionItem] = []
    seen_issue_ids: set[str] = set()

    for miss in inputs.missing_decisions:
        linked_q = q_by_issue.get(miss.issue_id) or (
            q_by_req.get(miss.related_requirement_ids[0]) if miss.related_requirement_ids else None
        )
        linked_dec = (
            dec_by_req.get(miss.related_requirement_ids[0])
            if miss.related_requirement_ids
            else None
        )
        owner = (
            linked_q.decision_owner
            if linked_q and linked_q.decision_owner != DecisionOwner.UNASSIGNED
            else miss.suggested_decision_owner
        )
        status_label = (
            "Deferred — to be decided later"
            if (linked_q and linked_q.status == QuestionStatus.DEFERRED)
            or owner == DecisionOwner.DECISION_DEFERRED
            else (
                "Developer recommendation pending client approval"
                if owner == DecisionOwner.DEVELOPER_PROPOSES
                else "To be confirmed"
            )
        )
        unresolved_items.append(
            BriefPendingDecisionItem(
                issue_id=miss.issue_id,
                title=miss.title,
                reason=miss.reason,
                priority=miss.priority,
                decision_status=status_label,
                decision_owner=owner,
                related_requirement_ids=list(miss.related_requirement_ids),
                related_question_id=linked_q.question_id if linked_q else None,
                question_text=linked_q.question_text if linked_q else None,
                proposed_solution=(
                    linked_q.proposal_text
                    if linked_q and linked_q.proposal_text
                    else (linked_dec.proposed_solution if linked_dec else None)
                ),
                approval_state=ApprovalState.NOT_APPROVED,
            )
        )
        seen_issue_ids.add(miss.issue_id)

    for q in inputs.questions:
        if q.status == QuestionStatus.NOT_REQUIRED:
            continue
        if q.approval_state == ApprovalState.APPROVED:
            continue
        if any(iid in seen_issue_ids for iid in q.related_issue_ids):
            continue
        # Only omit if explicitly verified client-approved; unanswered/partial/deferred stay visible
        status_label = (
            "Deferred"
            if q.status == QuestionStatus.DEFERRED
            or q.decision_owner == DecisionOwner.DECISION_DEFERRED
            else (
                "Partial response recorded — verification pending"
                if q.answer_completeness == "partial"
                else (
                    "Conflicting answer — human review required"
                    if q.answer_completeness == "conflicting"
                    else (
                        "Developer proposes — awaiting client approval"
                        if q.decision_owner == DecisionOwner.DEVELOPER_PROPOSES
                        else "To be confirmed"
                    )
                )
            )
        )
        unresolved_items.append(
            BriefPendingDecisionItem(
                issue_id=q.related_issue_ids[0] if q.related_issue_ids else q.question_id,
                title=q.question_text,
                reason=q.reason,
                priority=q.priority,
                decision_status=status_label,
                decision_owner=q.decision_owner,
                related_requirement_ids=q.related_requirement_ids or [q.related_requirement_id],
                related_question_id=q.question_id,
                question_text=q.question_text,
                proposed_solution=q.proposal_text,
                approval_state=(
                    ApprovalState.AWAITING_APPROVAL
                    if q.proposal_text
                    else ApprovalState.NOT_APPROVED
                ),
            )
        )

    for d in inputs.decisions:
        if d.approval_state != ApprovalState.APPROVED and not any(
            d.requirement_id in item.related_requirement_ids for item in unresolved_items
        ):
            unresolved_items.append(
                BriefPendingDecisionItem(
                    issue_id=d.decision_id,
                    title=f"Decision for {d.requirement_id}",
                    reason="Clarification decision remains unapproved.",
                    priority=PriorityLevel.IMPORTANT,
                    decision_status="To be confirmed",
                    decision_owner=d.decision_owner,
                    related_requirement_ids=[d.requirement_id],
                    related_question_id=d.related_question_id,
                    proposed_solution=d.proposed_solution,
                    approval_state=ApprovalState.NOT_APPROVED,
                )
            )

    # Separate Developer Proposals & Unapproved Assumptions
    proposals_and_assumptions: list[BriefAssumptionProposalItem] = []
    seen_prop_keys: set[str] = set()

    for d in inputs.decisions:
        if (
            d.decision_owner == DecisionOwner.DEVELOPER_PROPOSES
            or d.proposed_solution
        ) and d.approval_state != ApprovalState.APPROVED:
            key = f"DEC:{d.decision_id}"
            seen_prop_keys.add(key)
            proposals_and_assumptions.append(
                BriefAssumptionProposalItem(
                    proposal_id=d.decision_id,
                    title=f"Developer recommendation ({d.requirement_id})",
                    proposed_value=(
                        d.proposed_solution
                        or "Developer recommendation requested; provider/option pending."
                    ),
                    reason="Awaiting explicit client approval before entering committed scope.",
                    related_requirement_ids=[d.requirement_id],
                    question_id=d.related_question_id,
                    decision_owner=DecisionOwner.DEVELOPER_PROPOSES,
                    review_status=str(d.review_status),
                    approval_state=ApprovalState.AWAITING_APPROVAL
                    if d.proposed_solution
                    else ApprovalState.NOT_APPROVED,
                    proposed_by="developer",
                )
            )

    for prop in inputs.reconciliation_proposals:
        if prop.review_status == "rejected":
            continue
        proposals_and_assumptions.append(
            BriefAssumptionProposalItem(
                proposal_id=prop.proposal_id,
                title=f"Reconciliation proposal ({prop.change_type})",
                proposed_value=prop.proposed_value,
                reason=prop.reason,
                related_requirement_ids=list(prop.related_requirement_ids),
                question_id=prop.question_id,
                decision_owner=DecisionOwner.CLIENT_DECIDES,
                review_status=prop.review_status,
                approval_state=prop.approval_state,
                proposed_by="reconciliation",
            )
        )

    for req in deduped_requirements:
        if (
            req.scope_type == ScopeType.DEVELOPER_PROPOSAL
            and req.approval_state != ApprovalState.APPROVED
        ):
            proposals_and_assumptions.append(
                BriefAssumptionProposalItem(
                    proposal_id=f"PROP-{req.requirement_id}",
                    title=req.title,
                    proposed_value=req.description,
                    reason="Developer proposal tracked outside confirmed scope.",
                    related_requirement_ids=[req.requirement_id],
                    decision_owner=DecisionOwner.DEVELOPER_PROPOSES,
                    review_status=str(req.review_status),
                    approval_state=req.approval_state,
                    proposed_by="developer",
                )
            )

    timeline_summary, timeline_constraints = _compose_timeline_summary(
        requirements=inputs.requirements,
        questions=inputs.questions,
        responses=inputs.responses,
        drafts_by_req_id=inputs.drafts_by_req_id,
        sources=list(inputs.sources_by_id.values()),
    )
    constraint_items.extend(timeline_constraints)

    # Evidence links index for inspectability
    evidence_links: list[BriefEvidenceLink] = []
    seen_ev_ids: set[str] = set()
    for req in deduped_requirements:
        for eid in req.evidence_ids:
            if eid in seen_ev_ids:
                continue
            ev = inputs.evidence_by_id.get(eid)
            if ev is None:
                continue
            src = inputs.sources_by_id.get(ev.source_id)
            seen_ev_ids.add(eid)
            evidence_links.append(
                BriefEvidenceLink(
                    evidence_id=eid,
                    source_id=ev.source_id,
                    source_title=(src.title or src.source_type) if src else ev.source_id,
                    source_type=src.source_type if src else SourceType.WRITTEN_MESSAGE,
                    evidence_origin=(
                        src.evidence_origin if src else EvidenceOrigin.FREELANCER_MEETING_NOTES
                    ),
                    client_confirmation=(
                        src.client_confirmation if src else ClientConfirmationState.UNVERIFIED
                    ),
                    requirement_id=req.requirement_id,
                    quoted_text=ev.quoted_text,
                    verification_status=ev.verification_status,
                )
            )

    # Supported objectives without inventing business metrics
    objectives = [
        item.title
        for item in functional_items[:6]
        if item.client_confirmation != ClientConfirmationState.UNVERIFIED or item.evidence_ids
    ]
    if not objectives and inputs.project_description:
        objectives = [inputs.project_description.strip()]

    target_users = _extract_target_users(
        list(inputs.sources_by_id.values()), deduped_requirements
    )
    overview = _compose_deterministic_overview(
        title=inputs.title,
        description=inputs.project_description,
        supported_titles=[
            *[r.title for r in functional_items],
            *[r.title for r in non_functional_items],
        ],
        target_users=target_users,
        exclusions=exclusion_items,
        pending_count=len(unresolved_items),
    )

    flat_responsibilities = [
        *[f"Client: {r.statement}" for r in client_resps],
        *[f"Developer: {r.statement}" for r in dev_resps],
        *[f"Unassigned (To be confirmed): {r.statement}" for r in unassigned_resps],
    ]
    flat_constraints = [c.statement for c in constraint_items]
    source_refs = list(dict.fromkeys(inputs.sources_by_id.keys()))

    # Determine conservative draft approval & status (never approved!)
    brief_approval = ApprovalState.NOT_APPROVED
    is_stale_brief = bool(inputs.stale_req_ids)

    draft_brief = ProjectBrief(
        project_id=inputs.project_id,
        project_category=inputs.project_category,
        version=inputs.version,
        revision=1,
        title=inputs.title,
        overview=overview,
        project_objectives=objectives,
        target_users=target_users,
        confirmed_requirements=confirmed_positive_reqs,
        confirmed_deliverables=approved_deliverables,
        preliminary_deliverables=preliminary_deliverables,
        functional_requirements=functional_items,
        non_functional_requirements=non_functional_items,
        pending_scope=pending_scope_items,
        constraints=flat_constraints,
        technical_constraints=constraint_items,
        responsibilities=flat_responsibilities,
        client_responsibilities=client_resps,
        developer_responsibilities=dev_resps,
        unassigned_responsibilities=unassigned_resps,
        timeline=timeline_summary,
        explicit_exclusions=exclusion_items,
        tentative_future_scope=tentative_items,
        pending_decisions=[
            d for d in inputs.decisions if d.approval_state != ApprovalState.APPROVED
        ],
        unresolved_decisions=unresolved_items,
        clarification_questions=inputs.questions,
        conflicts=brief_conflicts,
        assumptions_and_proposals=proposals_and_assumptions,
        source_references=source_refs,
        evidence_links=evidence_links,
        section_notes=dict(existing_section_notes or {}),
        source_fingerprint=inputs.source_fingerprint,
        extraction_run_id=inputs.extraction_run_id,
        analysis_run_id=inputs.analysis_run_id,
        clarification_run_id=inputs.clarification_run_id,
        is_stale=is_stale_brief,
        stale_reason=(
            "Upstream extraction, analysis, or reconciliation items are marked stale."
            if is_stale_brief
            else None
        ),
        status="stale" if is_stale_brief else "draft_pending_review",
        review_status=ReviewStatus.PENDING_REVIEW,
        approval_state=brief_approval,
        revision_history=list(previous_revisions or []),
        generated_at=now,
        updated_at=now,
    )

    template_id, template_version, section_blocks = build_template_sections(draft_brief)
    assembled = draft_brief.model_copy(
        update={
            "template_id": template_id,
            "template_version": template_version,
            "section_blocks": section_blocks,
        }
    )
    quality = evaluate_brief_quality(
        assembled,
        sources_by_id=inputs.sources_by_id,
        evidence_by_id=inputs.evidence_by_id,
        valid_requirement_ids={r.requirement_id for r in deduped_requirements},
    )
    traceability = build_traceability_report(
        assembled,
        sources_by_id=inputs.sources_by_id,
        stale_req_ids=inputs.stale_req_ids,
    )
    doc = BriefDocumentBuilder.build(assembled, sources_by_id=inputs.sources_by_id)
    return assembled.model_copy(
        update={
            "quality_report": quality,
            "traceability_report": traceability,
            "document": doc,
        }
    )
