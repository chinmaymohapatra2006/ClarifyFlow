"""Layered Engine 2 result validation, missing-decision reconciliation, and dedup."""

from __future__ import annotations

import re

from app.engines.ambiguity_checklists import evaluate_category_checklists
from app.engines.ambiguity_conflicts import detect_conflicts
from app.engines.ambiguity_priority import (
    compute_assessment_priority_with_reason,
    normalize_missing_priority_and_ownership,
)
from app.engines.ambiguity_rules import evaluate_contextual_ambiguity
from app.schemas.ambiguity import (
    AmbiguityAnalysisSummary,
    ConflictIssue,
    LLMAmbiguityAnalysisResponse,
    MissingDecisionIssue,
    MissingIssueType,
    RequirementAssessment,
)
from app.schemas.enums import (
    ApprovalState,
    DecisionOwner,
    PriorityLevel,
    RequirementClassification,
    ReviewStatus,
    ScopeType,
)
from app.schemas.extraction import Engine2HandoffCandidate, Engine2HandoffPayload

_EXCLUSION_OVERLAP_STOPWORDS = frozenset(
    {"the", "and", "for", "with", "selection", "choice", "method", "handling", "scope", "system"}
)
_PAYMENT_SELECTION_TERMS = frozenset({"payment", "payments", "gateway", "provider", "processor"})
_PAYMENT_FEE_DISTINCT_TERMS = frozenset(
    {"fee", "fees", "charge", "charges", "cost", "billing", "refund"}
)
_IRRELEVANT_ECOMMERCE_TOKENS = frozenset(
    {"payment", "gateway", "loyalty", "inventory", "shipping", "tracking", "recommendation"}
)
_PAYMENT_SCOPE_TRIGGER_RE = re.compile(
    r"\b(payment|payments|pay online|checkout|gateway|store|shop)\b", re.I
)


def _normalize_topic(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _matches_excluded_scope(issue_title: str, excluded_texts: list[str]) -> bool:
    """Block missing issues for capabilities the client explicitly excluded."""
    issue_words = {
        w
        for w in _normalize_topic(issue_title).split()
        if len(w) >= 4 and w not in _EXCLUSION_OVERLAP_STOPWORDS
    }
    if not issue_words:
        return False

    auth_issue = bool(
        issue_words & {"login", "password", "authentication", "registration", "signup"}
    )
    for ex in excluded_texts:
        ex_words = set(_normalize_topic(ex).split())
        if len(issue_words & ex_words) >= 1:
            return True
        if auth_issue and (ex_words & {"account", "accounts", "login", "registration"}):
            return True
    return False


def _infer_missing_issue_type(title: str, reason: str, is_conditional: bool) -> MissingIssueType:
    if is_conditional:
        return "optional_preference"
    lowered = f"{title} {reason}".lower()
    if any(w in lowered for w in ("provider", "gateway", "authentication", "library", "stack")):
        return "implementation_choice"
    if any(
        w in lowered
        for w in ("content", "photos", "images", "client responsibility", "who pays")
    ):
        return "client_responsibility"
    if any(w in lowered for w in ("deadline", "date", "timeline", "schedule")):
        return "timeline_clarification"
    if any(w in lowered for w in ("accuracy", "criteria", "format", "handoff", "deliverables")):
        return "acceptance_criteria"
    if any(w in lowered for w in ("constraint", "trigger", "error handling", "platform")):
        return "technical_constraint"
    return "scope_decision"


def _find_duplicate_issue(
    candidate_title: str,
    existing_issues: list[MissingDecisionIssue],
) -> MissingDecisionIssue | None:
    """Consolidate semantically equivalent missing issues while keeping distinct sub-topics."""
    cand_norm = _normalize_topic(candidate_title)
    cand_words = set(cand_norm.split())
    cand_is_fee = bool(cand_words & _PAYMENT_FEE_DISTINCT_TERMS)
    cand_is_payment_provider = bool(cand_words & _PAYMENT_SELECTION_TERMS) and not cand_is_fee

    for iss in existing_issues:
        ex_norm = _normalize_topic(iss.title)
        ex_words = set(ex_norm.split())
        ex_is_fee = bool(ex_words & _PAYMENT_FEE_DISTINCT_TERMS)
        ex_is_payment_provider = bool(ex_words & _PAYMENT_SELECTION_TERMS) and not ex_is_fee

        # Keep payment-provider selection strictly separate from payment-processing fee ownership
        if cand_is_fee != ex_is_fee:
            continue
        if cand_norm == ex_norm:
            return iss
        if cand_is_payment_provider and ex_is_payment_provider:
            return iss
        overlap = len((cand_words & ex_words) - _EXCLUSION_OVERLAP_STOPWORDS)
        if overlap >= 3:
            return iss

    return None


def _is_irrelevant_to_scope(
    issue_title: str,
    linked_cands: list[Engine2HandoffCandidate],
    all_active_cands: list[Engine2HandoffCandidate],
) -> bool:
    """Reject checklist/AI missing issues unrelated to established domain scope."""
    issue_words = set(_normalize_topic(issue_title).split())
    active_text = " ".join(f"{c.title} {c.description}" for c in all_active_cands).lower()

    # Payment/order/inventory/shipping questions must stay suppressed outside commerce scope
    if (issue_words & _IRRELEVANT_ECOMMERCE_TOKENS) and not _PAYMENT_SCOPE_TRIGGER_RE.search(
        active_text
    ):
        return True

    return False


def validate_and_finalize_ambiguity_result(
    *,
    project_id: str,
    project_category: str,
    handoff: Engine2HandoffPayload,
    llm_output: LLMAmbiguityAnalysisResponse,
) -> tuple[
    list[RequirementAssessment],
    list[MissingDecisionIssue],
    list[ConflictIssue],
    AmbiguityAnalysisSummary,
    list[str],
    list[str],
]:
    """Apply all 10 Engine 2 safety & referential layers over AI + deterministic results."""
    candidates_by_id = {c.candidate_id: c for c in handoff.candidates}
    active_non_excluded = [
        c for c in handoff.candidates if c.scope_type != ScopeType.EXPLICIT_EXCLUSION
    ]
    warnings: list[str] = list(llm_output.warnings)
    rejected: list[str] = []

    # 1. Contradiction detection (deterministic + validated AI with anti-false-positive guards)
    conflicts, conflict_rejections = detect_conflicts(
        project_id, handoff.candidates, llm_output.conflicts
    )
    rejected.extend(conflict_rejections)
    conflict_ids_by_req: dict[str, list[str]] = {}
    for conf in conflicts:
        for rid in conf.related_requirement_ids:
            conflict_ids_by_req.setdefault(rid, []).append(conf.conflict_id)

    # 2. Assessments keyed strictly to validated Engine 1 candidates (Layers 1, 2, 3, 7, 8, 10)
    ai_assessments_by_id = {}
    for item in llm_output.assessments:
        if item.requirement_id not in candidates_by_id:
            rejected.append(
                f"Rejected AI assessment for non-existent requirement '{item.requirement_id}'."
            )
            continue
        ai_assessments_by_id[item.requirement_id] = item

    assessments: list[RequirementAssessment] = []
    for cand in handoff.candidates:
        ai_item = ai_assessments_by_id.get(cand.candidate_id)
        rule_signal = evaluate_contextual_ambiguity(cand)

        if rule_signal.force_classification is not None:
            final_cls = rule_signal.force_classification
        elif ai_item is not None:
            final_cls = RequirementClassification(ai_item.classification)
        else:
            final_cls = RequirementClassification.CONFIRMED

        ambiguity_notes = list(
            dict.fromkeys([*(ai_item.ambiguity_notes if ai_item else []), *rule_signal.notes])
        )
        vague_terms = list(
            dict.fromkeys([*(ai_item.vague_terms if ai_item else []), *rule_signal.vague_terms])
        )
        rel_conflicts = conflict_ids_by_req.get(cand.candidate_id, [])
        has_conflict = bool(rel_conflicts)

        if ai_item and ai_item.reason.strip():
            reason = ai_item.reason.strip()
        elif ambiguity_notes:
            reason = ambiguity_notes[0]
        else:
            reason = (
                f"Requirement '{cand.title}' is clearly stated and backed by source evidence."
            )

        priority, priority_reason = compute_assessment_priority_with_reason(
            cand, classification=final_cls, has_conflict=has_conflict
        )

        assessments.append(
            RequirementAssessment(
                requirement_id=cand.candidate_id,
                project_id=project_id,
                title=cand.title,
                description=cand.description,
                extraction_category=cand.extraction_category,
                scope_type=cand.scope_type,
                stated_actor=cand.stated_actor,
                classification=final_cls,
                reason=reason,
                ambiguity_notes=ambiguity_notes,
                vague_terms=vague_terms,
                priority=priority,
                priority_reason=priority_reason,
                review_required=True,
                review_status=ReviewStatus.PENDING_REVIEW,
                approval_state=ApprovalState.NOT_APPROVED,
                decision_owner=DecisionOwner.UNASSIGNED,
                is_tentative=cand.is_tentative,
                is_explicit_exclusion=cand.is_explicit_exclusion,
                has_conflict=has_conflict,
                related_conflict_ids=rel_conflicts,
                source_ids=list(cand.source_ids),
                evidence=list(cand.evidence),
                has_valid_evidence=cand.has_valid_evidence,
                requires_human_review=(
                    cand.needs_human_review
                    or rule_signal.requires_human_review
                    or has_conflict
                    or final_cls == RequirementClassification.UNCLEAR
                ),
            )
        )

    # 3. Missing-decision discovery, relevance filtering & duplicate consolidation (Layers 4 & 5)
    inclusion_conflict_req_ids = {
        rid
        for conf in conflicts
        if conf.conflict_type in {"inclusion_exclusion", "technical_constraint"}
        for rid in conf.related_requirement_ids
    }
    checklist_matches = evaluate_category_checklists(
        project_category,
        handoff.candidates,
        blocked_requirement_ids=inclusion_conflict_req_ids,
    )
    missing_issues: list[MissingDecisionIssue] = []

    conflicting_excluded_ids = {
        rid for rid, cids in conflict_ids_by_req.items() if cids
    }
    non_conflicting_exclusions = [
        f"{c.title} {c.description}"
        for c in handoff.candidates
        if c.scope_type == ScopeType.EXPLICIT_EXCLUSION
        and c.candidate_id not in conflicting_excluded_ids
    ]

    for cm in checklist_matches:
        priority, p_reason, owner, dev_rec, approach = normalize_missing_priority_and_ownership(
            title=cm.title,
            reason=cm.reason,
            requested_priority=cm.priority,
            requested_owner=cm.suggested_decision_owner,
            developer_can_recommend=cm.developer_can_recommend,
            is_conditional=cm.is_conditional,
        )
        missing_issues.append(
            MissingDecisionIssue(
                issue_id=f"ISS-{len(missing_issues) + 1:03d}",
                project_id=project_id,
                title=cm.title,
                reason=cm.reason,
                missing_issue_type=cm.missing_issue_type,
                category_topic=cm.topic_id,
                checklist_source="category_checklist",
                related_requirement_ids=cm.related_requirement_ids,
                evidence_ids=[],
                priority=priority,
                priority_reason=p_reason,
                is_conditional=cm.is_conditional,
                suggested_decision_owner=owner,
                developer_can_recommend=dev_rec,
                recommended_clarification_approach=approach,
            )
        )

    for ai_miss in llm_output.missing_decisions:
        valid_rel = [
            rid for rid in dict.fromkeys(ai_miss.related_requirement_ids) if rid in candidates_by_id
        ]
        if not valid_rel:
            rejected.append(
                f"Rejected missing decision '{ai_miss.title}': no valid linked requirement IDs."
            )
            continue

        linked_cands = [candidates_by_id[rid] for rid in valid_rel]
        if _matches_excluded_scope(ai_miss.title, non_conflicting_exclusions):
            rejected.append(
                f"Filtered missing decision '{ai_miss.title}': blocked by explicit scope exclusion."
            )
            continue

        if _is_irrelevant_to_scope(ai_miss.title, linked_cands, active_non_excluded):
            rejected.append(
                f"Filtered irrelevant missing decision '{ai_miss.title}': outside active scope."
            )
            continue

        all_tentative_unselected = all(c.is_tentative for c in linked_cands) and (
            "not selected" not in " ".join(c.description.lower() for c in linked_cands)
        )
        # Do not create downstream account sub-tasks for tentative future ideas
        if all_tentative_unselected and any(
            kw in ai_miss.title.lower()
            for kw in ("password", "login", "account verification", "profile", "registration")
        ):
            rejected.append(
                f"Filtered premature sub-decision '{ai_miss.title}': "
                "parent feature is only tentative."
            )
            continue

        duplicate = _find_duplicate_issue(ai_miss.title, missing_issues)
        if duplicate is not None:
            duplicate.related_requirement_ids = list(
                dict.fromkeys([*duplicate.related_requirement_ids, *valid_rel])
            )
            if duplicate.checklist_source == "category_checklist":
                duplicate.checklist_source = "hybrid"
            continue

        priority, p_reason, owner, dev_rec, approach = normalize_missing_priority_and_ownership(
            title=ai_miss.title.strip(),
            reason=ai_miss.reason.strip(),
            requested_priority=(
                PriorityLevel.PREFERENCE if all_tentative_unselected else ai_miss.priority
            ),
            requested_owner=ai_miss.suggested_decision_owner,
            developer_can_recommend=ai_miss.developer_can_recommend,
            is_conditional=all_tentative_unselected,
        )
        missing_type = _infer_missing_issue_type(
            ai_miss.title, ai_miss.reason, all_tentative_unselected
        )
        missing_issues.append(
            MissingDecisionIssue(
                issue_id=f"ISS-{len(missing_issues) + 1:03d}",
                project_id=project_id,
                title=ai_miss.title.strip(),
                reason=ai_miss.reason.strip(),
                missing_issue_type=missing_type,
                category_topic=_normalize_topic(ai_miss.category_topic).replace(" ", "_"),
                checklist_source="ai_discovered",
                related_requirement_ids=valid_rel,
                evidence_ids=[],
                priority=priority,
                priority_reason=p_reason,
                is_conditional=all_tentative_unselected,
                suggested_decision_owner=owner,
                developer_can_recommend=dev_rec,
                recommended_clarification_approach=approach,
            )
        )

    if rejected:
        warnings.append(
            f"Filtered {len(rejected)} unsupported, excluded, or irrelevant AI analysis issue(s)."
        )

    all_priorities = (
        [a.priority for a in assessments]
        + [m.priority for m in missing_issues]
        + [c.priority for c in conflicts]
    )
    summary = AmbiguityAnalysisSummary(
        total_requirements=len(assessments),
        confirmed_count=sum(
            1 for a in assessments if a.classification == RequirementClassification.CONFIRMED
        ),
        unclear_count=sum(
            1 for a in assessments if a.classification == RequirementClassification.UNCLEAR
        ),
        missing_count=len(missing_issues),
        conflict_count=len(conflicts),
        blocking_count=sum(1 for p in all_priorities if p == PriorityLevel.BLOCKING),
        important_count=sum(1 for p in all_priorities if p == PriorityLevel.IMPORTANT),
        preference_count=sum(1 for p in all_priorities if p == PriorityLevel.PREFERENCE),
    )

    return (
        assessments,
        missing_issues,
        conflicts,
        summary,
        list(dict.fromkeys(warnings)),
        rejected,
    )
