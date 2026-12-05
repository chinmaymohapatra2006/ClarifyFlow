"""Independent Engine 4 brief quality validator and statement traceability builder."""

from __future__ import annotations

from datetime import UTC, datetime

from app.schemas.brief import (
    BriefQualityIssue,
    BriefQualityReport,
    BriefQualitySummary,
    BriefTraceabilityEntry,
    BriefTraceabilityReport,
    ProjectBrief,
)
from app.schemas.enums import (
    ApprovalState,
    ClientConfirmationState,
    EvidenceVerificationStatus,
)
from app.schemas.evidence import EvidenceRecord
from app.schemas.source import MEETING_NOTE_SOURCE_TYPES, SourceRecord


def evaluate_brief_quality(
    brief: ProjectBrief,
    *,
    sources_by_id: dict[str, SourceRecord] | None = None,
    evidence_by_id: dict[str, EvidenceRecord] | None = None,
    valid_requirement_ids: set[str] | None = None,
) -> BriefQualityReport:
    """Audit structured ProjectBrief across Blocking, Warning, and Informational rules.

    Separates structural/draft validity cleanly from scope completeness and client approval.
    """
    issues: list[BriefQualityIssue] = []

    if not brief.project_id.strip():
        issues.append(
            BriefQualityIssue(
                code="INVALID_PROJECT_REF",
                severity="blocking",
                message="Brief must belong to a valid project ID.",
                section_key="project_information",
            )
        )

    if brief.approval_state == ApprovalState.APPROVED:
        issues.append(
            BriefQualityIssue(
                code="UNAUTHORIZED_APPROVAL_TRANSITION",
                severity="blocking",
                message=(
                    "Draft brief cannot mark itself client-approved without "
                    "verified client sign-off."
                ),
                section_key="review_and_approval",
            )
        )

    exclusion_ids = {ex.requirement_id for ex in brief.explicit_exclusions}
    tentative_ids = {t.requirement_id for t in brief.tentative_future_scope}
    conflict_req_ids = {
        rid for c in brief.conflicts for rid in c.related_requirement_ids
    }
    client_resp_req_ids = {
        r.related_requirement_id for r in brief.client_responsibilities if r.related_requirement_id
    }
    proposal_req_ids = {
        rid for p in brief.assumptions_and_proposals for rid in p.related_requirement_ids
    }

    ev_links_by_id = {ev.evidence_id: ev for ev in brief.evidence_links}

    for deliv in brief.confirmed_deliverables:
        rid = deliv.requirement_id
        if valid_requirement_ids is not None and rid not in valid_requirement_ids:
            issues.append(
                BriefQualityIssue(
                    code="UNKNOWN_REQUIREMENT_REF",
                    severity="blocking",
                    message=f"Approved deliverable '{deliv.title}' references unknown requirement.",
                    section_key="deliverables_checklist",
                    related_record_ids=[rid],
                )
            )
        if deliv.approval_state != ApprovalState.APPROVED or deliv.requires_client_verification:
            issues.append(
                BriefQualityIssue(
                    code="UNAPPROVED_IN_APPROVED_DELIVERABLES",
                    severity="blocking",
                    message=(
                        f"Deliverable '{deliv.title}' appears in Client-Approved Deliverables "
                        "without verified client approval."
                    ),
                    section_key="deliverables_checklist",
                    related_record_ids=[rid],
                )
            )
        if deliv.client_confirmation != ClientConfirmationState.CLIENT_APPROVED:
            issues.append(
                BriefQualityIssue(
                    code="MISSING_CLIENT_APPROVAL_EVIDENCE",
                    severity="blocking",
                    message=(
                        f"Deliverable '{deliv.title}' lacks verified client confirmation."
                    ),
                    section_key="deliverables_checklist",
                    related_record_ids=[rid],
                )
            )
        if not deliv.evidence_ids:
            issues.append(
                BriefQualityIssue(
                    code="UNSUPPORTED_APPROVED_DELIVERABLE",
                    severity="blocking",
                    message=f"Approved deliverable '{deliv.title}' has no linked evidence.",
                    section_key="deliverables_checklist",
                    related_record_ids=[rid],
                )
            )
        else:
            verified_non_meeting = False
            for eid in deliv.evidence_ids:
                ev_rec = evidence_by_id.get(eid) if evidence_by_id else None
                link = ev_links_by_id.get(eid)
                status = (
                    ev_rec.verification_status
                    if ev_rec
                    else (link.verification_status if link else None)
                )
                if status != EvidenceVerificationStatus.VERIFIED_EXACT_MATCH:
                    issues.append(
                        BriefQualityIssue(
                            code="INVALID_DELIVERABLE_EVIDENCE",
                            severity="blocking",
                            message=(
                                f"Approved deliverable '{deliv.title}' references non-verified "
                                "evidence."
                            ),
                            section_key="deliverables_checklist",
                            related_record_ids=[rid, eid],
                        )
                    )
                src_id = ev_rec.source_id if ev_rec else (link.source_id if link else None)
                src = sources_by_id.get(src_id) if (sources_by_id and src_id) else None
                if sources_by_id is not None and src is None:
                    issues.append(
                        BriefQualityIssue(
                            code="MISSING_SOURCE_REF",
                            severity="blocking",
                            message=(
                                f"Deliverable '{deliv.title}' points to missing source '{src_id}'."
                            ),
                            section_key="deliverables_checklist",
                            related_record_ids=[rid],
                        )
                    )
                elif src is not None:
                    if (
                        src.source_type not in MEETING_NOTE_SOURCE_TYPES
                        or src.client_confirmation == ClientConfirmationState.CLIENT_APPROVED
                    ):
                        verified_non_meeting = True
                elif link is not None and (
                    link.source_type not in MEETING_NOTE_SOURCE_TYPES
                    or link.client_confirmation == ClientConfirmationState.CLIENT_APPROVED
                ):
                    verified_non_meeting = True

            if deliv.evidence_ids and not verified_non_meeting:
                issues.append(
                    BriefQualityIssue(
                        code="FREELANCER_NOTES_PROMOTED",
                        severity="blocking",
                        message=(
                            f"Deliverable '{deliv.title}' relies only on unverified meeting/call "
                            "notes."
                        ),
                        section_key="deliverables_checklist",
                        related_record_ids=[rid],
                    )
                )

        if rid in exclusion_ids:
            issues.append(
                BriefQualityIssue(
                    code="EXCLUSION_IN_DELIVERABLES",
                    severity="blocking",
                    message=f"Excluded scope '{deliv.title}' leaked into approved deliverables.",
                    section_key="explicit_exclusions",
                    related_record_ids=[rid],
                )
            )
        if rid in tentative_ids:
            issues.append(
                BriefQualityIssue(
                    code="TENTATIVE_IN_DELIVERABLES",
                    severity="blocking",
                    message=f"Tentative idea '{deliv.title}' leaked into approved deliverables.",
                    section_key="tentative_future_scope",
                    related_record_ids=[rid],
                )
            )
        if rid in conflict_req_ids:
            issues.append(
                BriefQualityIssue(
                    code="CONFLICT_IN_APPROVED_DELIVERABLES",
                    severity="blocking",
                    message=(
                        f"Materially conflicted item '{deliv.title}' cannot be approved."
                    ),
                    section_key="conflicts",
                    related_record_ids=[rid],
                )
            )
        if rid in client_resp_req_ids:
            issues.append(
                BriefQualityIssue(
                    code="CLIENT_RESPONSIBILITY_IN_DELIVERABLES",
                    severity="blocking",
                    message=(
                        f"Client responsibility '{deliv.title}' cannot appear as developer work."
                    ),
                    section_key="client_responsibilities",
                    related_record_ids=[rid],
                )
            )
        if rid in proposal_req_ids:
            issues.append(
                BriefQualityIssue(
                    code="UNAPPROVED_PROPOSAL_PROMOTED",
                    severity="blocking",
                    message=(
                        f"Unapproved proposal '{deliv.title}' cannot appear in approved checklist."
                    ),
                    section_key="assumptions_and_proposals",
                    related_record_ids=[rid],
                )
            )

    for pdel in brief.preliminary_deliverables:
        if pdel.requirement_id in exclusion_ids:
            issues.append(
                BriefQualityIssue(
                    code="EXCLUSION_IN_PRELIMINARY_SCOPE",
                    severity="blocking",
                    message=f"Excluded item '{pdel.title}' appeared in preliminary deliverables.",
                    section_key="explicit_exclusions",
                    related_record_ids=[pdel.requirement_id],
                )
            )
        if pdel.requirement_id in client_resp_req_ids:
            issues.append(
                BriefQualityIssue(
                    code="CLIENT_RESPONSIBILITY_IN_DELIVERABLES",
                    severity="blocking",
                    message=f"Client responsibility '{pdel.title}' leaked into deliverables list.",
                    section_key="client_responsibilities",
                    related_record_ids=[pdel.requirement_id],
                )
            )

    # Validate source references when source store supplied
    if sources_by_id is not None:
        for sid in brief.source_references:
            if sid not in sources_by_id:
                issues.append(
                    BriefQualityIssue(
                        code="STALE_SOURCE_REFERENCE",
                        severity="warning",
                        message=f"Brief references deleted or missing source '{sid}'.",
                        section_key="source_references",
                        related_record_ids=[sid],
                        action_target="sources",
                        action_label="Inspect Sources",
                    )
                )

    # Warning-level issues (usable draft, needs attention)
    if brief.is_stale:
        issues.append(
            BriefQualityIssue(
                code="STALE_BRIEF",
                severity="warning",
                message=brief.stale_reason
                or "Upstream sources or reviewed changes post-date this brief version.",
                section_key="project_information",
                action_target="regenerate",
                action_label="Regenerate Brief",
            )
        )

    if "to be confirmed" in brief.timeline.lower():
        timeline_q = next(
            (
                d.related_question_id
                for d in brief.unresolved_decisions
                if d.related_question_id
                and ("date" in d.title.lower() or "deadline" in d.title.lower())
            ),
            None,
        )
        issues.append(
            BriefQualityIssue(
                code="TIMELINE_TO_BE_CONFIRMED",
                severity="warning",
                message="Exact project deadline has not been confirmed by the client.",
                section_key="timeline",
                action_target="clarifications",
                action_label="Review Timeline Question",
                related_question_id=timeline_q,
            )
        )

    for pend in brief.unresolved_decisions[:5]:
        issues.append(
            BriefQualityIssue(
                code="PENDING_DECISION_OPEN",
                severity="warning",
                message=f"Unresolved decision: {pend.title} ({pend.decision_status}).",
                section_key="pending_decisions",
                related_record_ids=[pend.issue_id, *pend.related_requirement_ids],
                action_target="clarifications",
                action_label="Answer in Clarifications",
                related_question_id=pend.related_question_id,
            )
        )

    for conf in brief.conflicts:
        issues.append(
            BriefQualityIssue(
                code="UNRESOLVED_CONFLICT",
                severity="warning",
                message=f"Unresolved contradiction: {conf.title}.",
                section_key="conflicts",
                related_record_ids=[conf.conflict_id, *conf.related_requirement_ids],
                action_target="clarifications",
                action_label="Resolve Conflict",
            )
        )

    unverified_prelim = [
        p.requirement_id
        for p in brief.preliminary_deliverables
        if p.client_confirmation == ClientConfirmationState.UNVERIFIED
    ]
    if unverified_prelim:
        issues.append(
            BriefQualityIssue(
                code="UNVERIFIED_MEETING_NOTES",
                severity="warning",
                message=(
                    f"{len(unverified_prelim)} deliverable(s) rely on unverified meeting/call "
                    "notes and require direct client confirmation."
                ),
                section_key="deliverables_checklist",
                related_record_ids=unverified_prelim,
                action_target="deliverables",
                action_label="Inspect Preliminary Scope",
            )
        )
    elif brief.preliminary_deliverables and not brief.confirmed_deliverables:
        issues.append(
            BriefQualityIssue(
                code="APPROVAL_REQUIRED_FOR_DELIVERABLES",
                severity="warning",
                message=(
                    f"{len(brief.preliminary_deliverables)} supported deliverable(s) lack "
                    "verified client approval; approved checklist remains empty."
                ),
                section_key="deliverables_checklist",
                related_record_ids=[p.requirement_id for p in brief.preliminary_deliverables],
                action_target="deliverables",
                action_label="Inspect Preliminary Deliverables",
            )
        )

    if brief.unassigned_responsibilities:
        issues.append(
            BriefQualityIssue(
                code="RESPONSIBILITY_OWNER_UNCONFIRMED",
                severity="warning",
                message=(
                    f"{len(brief.unassigned_responsibilities)} responsibility item(s) lack a "
                    "confirmed owner."
                ),
                section_key="client_responsibilities",
                related_record_ids=[r.item_id for r in brief.unassigned_responsibilities],
                action_target="clarifications",
                action_label="Assign Ownership",
            )
        )

    # Informational presentation quality hints
    seen_titles: set[str] = set()
    dup_titles: list[str] = []
    for item in [*brief.functional_requirements, *brief.non_functional_requirements]:
        norm = item.title.strip().lower()
        if norm in seen_titles:
            dup_titles.append(item.title)
        seen_titles.add(norm)
    if dup_titles:
        issues.append(
            BriefQualityIssue(
                code="REPEATED_WORDING",
                severity="informational",
                message=f"Similar headings detected across sections: {', '.join(dup_titles)}.",
                section_key="functional_requirements",
            )
        )

    if brief.manual_edit_fields and not brief.regeneration_notices:
        issues.append(
            BriefQualityIssue(
                code="MANUAL_NARRATIVE_EDITS_PRESENT",
                severity="informational",
                message=(
                    f"Human narrative edits saved on: {', '.join(brief.manual_edit_fields)} "
                    "(protected scope unchanged)."
                ),
                section_key="project_overview",
                action_target="editor",
                action_label="Inspect Brief Editor",
            )
        )

    if not brief.non_functional_requirements:
        issues.append(
            BriefQualityIssue(
                code="EMPTY_OPTIONAL_SECTION",
                severity="informational",
                message="No explicit non-functional quality thresholds were specified.",
                section_key="non_functional_requirements",
            )
        )

    blocking_count = sum(1 for i in issues if i.severity == "blocking")
    warning_count = sum(1 for i in issues if i.severity == "warning")
    info_count = sum(1 for i in issues if i.severity == "informational")

    supported_count = len(
        {
            r.requirement_id
            for r in [
                *brief.functional_requirements,
                *brief.non_functional_requirements,
            ]
        }
    )

    summary = BriefQualitySummary(
        supported_requirements_count=supported_count,
        approved_deliverables_count=len(brief.confirmed_deliverables),
        preliminary_deliverables_count=len(brief.preliminary_deliverables),
        pending_decisions_count=len(brief.unresolved_decisions),
        conflicts_count=len(brief.conflicts),
        exclusions_count=len(brief.explicit_exclusions),
        blocking_count=blocking_count,
        warning_count=warning_count,
        info_count=info_count,
    )

    return BriefQualityReport(
        brief_id=brief.brief_id,
        project_id=brief.project_id,
        version=brief.version,
        revision=brief.revision,
        is_structurally_valid=(blocking_count == 0),
        is_stale=brief.is_stale,
        approval_state=brief.approval_state,
        review_status=brief.review_status,
        summary=summary,
        issues=issues,
        checked_at=datetime.now(UTC),
    )


def build_traceability_report(
    brief: ProjectBrief,
    *,
    sources_by_id: dict[str, SourceRecord] | None = None,
    stale_req_ids: set[str] | None = None,
) -> BriefTraceabilityReport:
    """Build statement-to-requirement-to-evidence-to-source traceability metadata."""
    entries: list[BriefTraceabilityEntry] = []
    ev_map = {e.evidence_id: e for e in brief.evidence_links}
    stale_set = stale_req_ids or set()
    idx = 0

    def add_entry(
        *,
        section_key: str,
        summary: str,
        req_id: str | None,
        ev_ids: list[str],
        src_ids: list[str],
        conf: ClientConfirmationState,
        approval: ApprovalState,
    ) -> None:
        nonlocal idx
        idx += 1
        revs: dict[str, int] = {}
        ver_status = EvidenceVerificationStatus.UNVERIFIED
        entry_warnings: list[str] = []

        for sid in src_ids:
            src = sources_by_id.get(sid) if sources_by_id else None
            revs[sid] = getattr(src, "revision", 1) if src else 1

        if ev_ids:
            for eid in ev_ids:
                link = ev_map.get(eid)
                if (
                    link
                    and link.verification_status == EvidenceVerificationStatus.VERIFIED_EXACT_MATCH
                ):
                    ver_status = EvidenceVerificationStatus.VERIFIED_EXACT_MATCH
                    break
        if not ev_ids:
            entry_warnings.append("No verified source evidence linked.")
        if conf == ClientConfirmationState.UNVERIFIED:
            entry_warnings.append("Source origin lacks direct client confirmation.")

        is_item_stale = brief.is_stale or (req_id in stale_set if req_id else False)
        if is_item_stale:
            entry_warnings.append("Upstream source or draft requirement changed after generation.")

        entries.append(
            BriefTraceabilityEntry(
                statement_id=f"STMT-{idx:03d}",
                section_key=section_key,
                statement_summary=summary,
                requirement_ids=[req_id] if req_id else [],
                evidence_ids=list(ev_ids),
                source_ids=list(src_ids),
                source_revisions=revs,
                evidence_verification_status=ver_status,
                client_confirmation=conf,
                approval_state=approval,
                is_stale=is_item_stale,
                warnings=entry_warnings,
            )
        )

    for deliv in brief.confirmed_deliverables:
        add_entry(
            section_key="confirmed_deliverables",
            summary=f"{deliv.title}: {deliv.description}",
            req_id=deliv.requirement_id,
            ev_ids=deliv.evidence_ids,
            src_ids=deliv.source_ids,
            conf=deliv.client_confirmation,
            approval=deliv.approval_state,
        )

    for pdel in brief.preliminary_deliverables:
        add_entry(
            section_key="preliminary_deliverables",
            summary=f"{pdel.title}: {pdel.description}",
            req_id=pdel.requirement_id,
            ev_ids=pdel.evidence_ids,
            src_ids=pdel.source_ids,
            conf=pdel.client_confirmation,
            approval=pdel.approval_state,
        )

    for item in [*brief.functional_requirements, *brief.non_functional_requirements]:
        add_entry(
            section_key=(
                "non_functional_requirements"
                if item in brief.non_functional_requirements
                else "functional_requirements"
            ),
            summary=f"{item.title}: {item.description}",
            req_id=item.requirement_id,
            ev_ids=item.evidence_ids,
            src_ids=item.source_ids,
            conf=item.client_confirmation,
            approval=item.approval_state,
        )

    for ex in brief.explicit_exclusions:
        add_entry(
            section_key="explicit_exclusions",
            summary=f"{ex.title}: {ex.description}",
            req_id=ex.requirement_id,
            ev_ids=ex.evidence_ids,
            src_ids=ex.source_ids,
            conf=ClientConfirmationState.CLIENT_STATED,
            approval=ApprovalState.NOT_APPROVED,
        )

    for resp in [*brief.client_responsibilities, *brief.developer_responsibilities]:
        add_entry(
            section_key=(
                "client_responsibilities"
                if resp.owner == "client"
                else "developer_responsibilities"
            ),
            summary=resp.statement,
            req_id=resp.related_requirement_id,
            ev_ids=resp.evidence_ids,
            src_ids=resp.source_ids,
            conf=(
                ClientConfirmationState.UNVERIFIED
                if resp.requires_confirmation
                else ClientConfirmationState.CLIENT_STATED
            ),
            approval=ApprovalState.NOT_APPROVED,
        )

    supported = sum(
        1
        for e in entries
        if e.evidence_verification_status == EvidenceVerificationStatus.VERIFIED_EXACT_MATCH
    )
    pending = sum(1 for e in entries if e.approval_state != ApprovalState.APPROVED)
    stale_count = sum(1 for e in entries if e.is_stale)

    return BriefTraceabilityReport(
        brief_id=brief.brief_id,
        version=brief.version,
        total_claims=len(entries),
        supported_claims=supported,
        pending_review_claims=pending,
        stale_claims=stale_count,
        entries=entries,
    )
