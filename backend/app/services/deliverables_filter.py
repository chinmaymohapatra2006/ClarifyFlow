"""Deterministic confirmed-only deliverables filter and Engine 4 eligibility policy."""

from collections.abc import Mapping, Sequence

from pydantic import BaseModel, Field

from app.schemas.brief import DeliverableItem
from app.schemas.enums import (
    ApprovalState,
    ClientConfirmationState,
    DecisionOwner,
    EvidenceVerificationStatus,
    RequirementClassification,
    ReviewStatus,
    ScopeType,
)
from app.schemas.evidence import EvidenceRecord
from app.schemas.requirement import RequirementRecord
from app.schemas.source import MEETING_NOTE_SOURCE_TYPES, SourceRecord


class DeliverablesFilterResult(BaseModel):
    """Separates verified confirmed deliverables from excluded or pending items."""

    confirmed_deliverables: list[DeliverableItem] = Field(default_factory=list)
    pending_verification_deliverables: list[DeliverableItem] = Field(default_factory=list)
    excluded_requirement_ids: list[str] = Field(default_factory=list)
    exclusion_reasons: dict[str, str] = Field(default_factory=dict)


def _collect_verified_sources(
    req: RequirementRecord,
    evidence_by_id: Mapping[str, EvidenceRecord],
    sources_by_id: Mapping[str, SourceRecord],
) -> tuple[list[SourceRecord], list[str]]:
    supporting_sources: list[SourceRecord] = []
    verified_evidence_ids: list[str] = []
    for eid in req.evidence_ids:
        ev = evidence_by_id.get(eid)
        if ev is None:
            continue
        if ev.verification_status != EvidenceVerificationStatus.VERIFIED_EXACT_MATCH:
            continue
        src = sources_by_id.get(ev.source_id)
        if src is not None:
            supporting_sources.append(src)
            verified_evidence_ids.append(eid)
    return supporting_sources, verified_evidence_ids


def filter_confirmed_deliverables(
    requirements: Sequence[RequirementRecord],
    evidence_by_id: Mapping[str, EvidenceRecord],
    sources_by_id: Mapping[str, SourceRecord],
    *,
    include_unverified_notes_in_pending: bool = True,
) -> DeliverablesFilterResult:
    """Return only supported, positive, confirmed deliverables.

    Excludes missing, unclear, explicit exclusions, tentative ideas, unapproved
    developer proposals, and unsupported AI assumptions. Requirements backed only
    by unverified meeting notes are never placed in confirmed_deliverables.
    """
    confirmed: list[DeliverableItem] = []
    pending_verification: list[DeliverableItem] = []
    excluded_ids: list[str] = []
    exclusion_reasons: dict[str, str] = {}

    for req in requirements:
        if req.classification != RequirementClassification.CONFIRMED:
            excluded_ids.append(req.requirement_id)
            exclusion_reasons[req.requirement_id] = (
                f"classification_not_confirmed:{req.classification}"
            )
            continue

        if req.scope_type != ScopeType.POSITIVE_REQUIREMENT:
            excluded_ids.append(req.requirement_id)
            exclusion_reasons[req.requirement_id] = f"non_positive_scope:{req.scope_type}"
            continue

        if req.approval_state == ApprovalState.REJECTED:
            excluded_ids.append(req.requirement_id)
            exclusion_reasons[req.requirement_id] = "rejected_by_review"
            continue

        supporting_sources, verified_ev_ids = _collect_verified_sources(
            req, evidence_by_id, sources_by_id
        )

        if not supporting_sources:
            excluded_ids.append(req.requirement_id)
            exclusion_reasons[req.requirement_id] = "missing_verified_evidence"
            continue

        has_direct_verified_source = any(
            src.source_type not in MEETING_NOTE_SOURCE_TYPES
            or src.client_confirmation == ClientConfirmationState.CLIENT_APPROVED
            for src in supporting_sources
        )
        source_ids = list(dict.fromkeys(src.source_id for src in supporting_sources))

        if has_direct_verified_source:
            confirmed.append(
                DeliverableItem(
                    requirement_id=req.requirement_id,
                    title=req.title,
                    description=req.description,
                    provenance_note="Supported by verified client communication.",
                    requires_client_verification=False,
                    evidence_ids=verified_ev_ids,
                    source_ids=source_ids,
                    approval_state=req.approval_state,
                    review_status=req.review_status,
                )
            )
        elif include_unverified_notes_in_pending:
            pending_verification.append(
                DeliverableItem(
                    requirement_id=req.requirement_id,
                    title=req.title,
                    description=req.description,
                    provenance_note=(
                        "Supported only by unverified freelancer meeting/call notes; "
                        "pending client confirmation."
                    ),
                    requires_client_verification=True,
                    evidence_ids=verified_ev_ids,
                    source_ids=source_ids,
                    approval_state=req.approval_state,
                    review_status=req.review_status,
                )
            )
        else:
            excluded_ids.append(req.requirement_id)
            exclusion_reasons[req.requirement_id] = "unverified_meeting_notes_only"

    return DeliverablesFilterResult(
        confirmed_deliverables=confirmed,
        pending_verification_deliverables=pending_verification,
        excluded_requirement_ids=excluded_ids,
        exclusion_reasons=exclusion_reasons,
    )


def evaluate_brief_deliverables(
    requirements: Sequence[RequirementRecord],
    evidence_by_id: Mapping[str, EvidenceRecord],
    sources_by_id: Mapping[str, SourceRecord],
    *,
    active_conflict_req_ids: set[str] | None = None,
    stale_req_ids: set[str] | None = None,
    client_responsibility_req_ids: set[str] | None = None,
    requirement_revisions: Mapping[str, int] | None = None,
) -> DeliverablesFilterResult:
    """Enforce Engine 4's strict 10-point policy separating Client-Approved vs Preliminary scope.

    Unlike initial intake/fixture helpers, Confirmed clarity classification alone NEVER promotes an
    unapproved item into Client-Approved Deliverables. Items must additionally satisfy:
    - Not conflicted or stale
    - Not a pure client-side responsibility
    - Reviewed by a human (ReviewStatus.REVIEWED)
    - Explicit client approval (ApprovalState.APPROVED) backed by direct/approved sources
    """
    confirmed: list[DeliverableItem] = []
    preliminary: list[DeliverableItem] = []
    excluded_ids: list[str] = []
    exclusion_reasons: dict[str, str] = {}

    conflicted = active_conflict_req_ids or set()
    stale = stale_req_ids or set()
    client_only = client_responsibility_req_ids or set()
    rev_map = requirement_revisions or {}

    for req in requirements:
        rid = req.requirement_id

        if rid in stale:
            excluded_ids.append(rid)
            exclusion_reasons[rid] = "stale_requirement_record"
            continue

        if req.scope_type != ScopeType.POSITIVE_REQUIREMENT:
            excluded_ids.append(rid)
            exclusion_reasons[rid] = f"non_positive_scope:{req.scope_type}"
            continue

        if req.classification != RequirementClassification.CONFIRMED:
            excluded_ids.append(rid)
            exclusion_reasons[rid] = f"classification_not_confirmed:{req.classification}"
            continue

        if rid in client_only:
            excluded_ids.append(rid)
            exclusion_reasons[rid] = "client_responsibility_not_developer_deliverable"
            continue

        if req.has_conflict or rid in conflicted:
            excluded_ids.append(rid)
            exclusion_reasons[rid] = "unresolved_material_conflict"
            continue

        if req.approval_state == ApprovalState.REJECTED:
            excluded_ids.append(rid)
            exclusion_reasons[rid] = "rejected_scope"
            continue

        if req.decision_owner == DecisionOwner.DEVELOPER_PROPOSES and (
            req.approval_state != ApprovalState.APPROVED
        ):
            excluded_ids.append(rid)
            exclusion_reasons[rid] = "unapproved_developer_proposal"
            continue

        supporting_sources, verified_ev_ids = _collect_verified_sources(
            req, evidence_by_id, sources_by_id
        )
        if not supporting_sources:
            excluded_ids.append(rid)
            exclusion_reasons[rid] = "missing_verified_evidence"
            continue

        if any(
            src.client_confirmation == ClientConfirmationState.DISPUTED
            for src in supporting_sources
        ):
            excluded_ids.append(rid)
            exclusion_reasons[rid] = "disputed_source_confirmation"
            continue

        source_ids = list(dict.fromkeys(src.source_id for src in supporting_sources))
        req_rev = rev_map.get(rid, 1)
        has_client_approved_source = any(
            src.client_confirmation == ClientConfirmationState.CLIENT_APPROVED
            or (
                src.source_type not in MEETING_NOTE_SOURCE_TYPES
                and src.client_confirmation != ClientConfirmationState.UNVERIFIED
            )
            for src in supporting_sources
        )
        has_verified_client_approval = (
            req.approval_state == ApprovalState.APPROVED
            and req.review_status == ReviewStatus.REVIEWED
            and has_client_approved_source
        )

        if has_verified_client_approval:
            confirmed.append(
                DeliverableItem(
                    requirement_id=rid,
                    title=req.title,
                    description=req.description,
                    provenance_note="Client-approved and backed by verified direct evidence.",
                    requires_client_verification=False,
                    evidence_ids=verified_ev_ids,
                    source_ids=source_ids,
                    approval_state=ApprovalState.APPROVED,
                    review_status=req.review_status,
                    client_confirmation=ClientConfirmationState.CLIENT_APPROVED,
                    requirement_revision=req_rev,
                    eligibility_reason="passed_all_10_deliverable_eligibility_rules",
                )
            )
        else:
            only_meeting_notes = all(
                src.source_type in MEETING_NOTE_SOURCE_TYPES
                and src.client_confirmation != ClientConfirmationState.CLIENT_APPROVED
                for src in supporting_sources
            )
            prov = (
                "Supported by unverified freelancer meeting/call notes; awaiting client "
                "confirmation and approval."
                if only_meeting_notes
                else "Clearly specified in client sources, but awaiting formal client approval."
            )
            preliminary.append(
                DeliverableItem(
                    requirement_id=rid,
                    title=req.title,
                    description=req.description,
                    provenance_note=prov,
                    requires_client_verification=True,
                    evidence_ids=verified_ev_ids,
                    source_ids=source_ids,
                    approval_state=req.approval_state,
                    review_status=req.review_status,
                    client_confirmation=(
                        ClientConfirmationState.UNVERIFIED
                        if only_meeting_notes
                        else ClientConfirmationState.CLIENT_STATED
                    ),
                    requirement_revision=req_rev,
                    eligibility_reason="supported_awaiting_explicit_client_approval",
                )
            )

    return DeliverablesFilterResult(
        confirmed_deliverables=confirmed,
        pending_verification_deliverables=preliminary,
        excluded_requirement_ids=excluded_ids,
        exclusion_reasons=exclusion_reasons,
    )
