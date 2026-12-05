"""Deterministic priority calibration and Decision Ownership boundary enforcement."""

from __future__ import annotations

import re

from app.schemas.ambiguity import ClarificationApproach
from app.schemas.enums import DecisionOwner, PriorityLevel, RequirementClassification, ScopeType
from app.schemas.extraction import Engine2HandoffCandidate, ExtractionCategory

_NON_DELEGATABLE_RE = re.compile(
    r"\b(budget|cost|price|pricing|fee|fees|charges|deadline|timeline|delivery date|"
    r"launch date|legal|compliance|privacy policy|terms of service|business objective)\b",
    re.IGNORECASE,
)


def compute_assessment_priority_with_reason(
    cand: Engine2HandoffCandidate,
    *,
    classification: RequirementClassification,
    has_conflict: bool,
) -> tuple[PriorityLevel, str]:
    """Deterministically calibrate priority + explanation without inflating style preferences."""
    if has_conflict:
        return (
            PriorityLevel.BLOCKING,
            "Direct conflict affects core project scope and must be resolved first.",
        )

    if cand.scope_type == ScopeType.TENTATIVE_IDEA:
        return (
            PriorityLevel.PREFERENCE,
            "Tentative enhancement that can be confirmed or deferred without blocking base scope.",
        )

    if cand.scope_type == ScopeType.EXPLICIT_EXCLUSION:
        return (
            PriorityLevel.PREFERENCE,
            "Explicit exclusion defines a clear non-deliverable boundary.",
        )

    lowered = f"{cand.title} {cand.description}".lower()
    if any(
        w in lowered
        for w in ("modern", "premium", "simple", "minimal", "aesthetic", "clean look")
    ) and cand.extraction_category != ExtractionCategory.PROJECT_OBJECTIVE:
        return (
            PriorityLevel.PREFERENCE,
            "Subjective visual preference does not block preliminary scope planning.",
        )

    if classification == RequirementClassification.UNCLEAR:
        if any(w in lowered for w in ("modern", "premium", "simple", "minimal")):
            return (
                PriorityLevel.PREFERENCE,
                "Broad design style preference can be refined during visual clarification.",
            )
        if cand.extraction_category in {
            ExtractionCategory.PLATFORM,
            ExtractionCategory.TECHNICAL_CONSTRAINT,
        }:
            return (
                PriorityLevel.BLOCKING,
                "Unclear platform or technical constraint directly shapes architecture.",
            )
        return (
            PriorityLevel.IMPORTANT,
            "Detail affects implementation planning and needs clarification before finalizing.",
        )

    if cand.extraction_category in {
        ExtractionCategory.PROJECT_OBJECTIVE,
        ExtractionCategory.PLATFORM,
        ExtractionCategory.FUNCTIONAL,
        ExtractionCategory.INTEGRATION,
        ExtractionCategory.RESPONSIBILITY,
    }:
        return (
            PriorityLevel.IMPORTANT,
            "Core requested capability or ownership recorded in project scope.",
        )
    return (
        PriorityLevel.PREFERENCE,
        "Supporting detail or preference with lower planning impact.",
    )


def compute_assessment_priority(
    cand: Engine2HandoffCandidate,
    *,
    classification: RequirementClassification,
    has_conflict: bool,
) -> PriorityLevel:
    """Backward-compatible wrapper returning calibrated PriorityLevel."""
    pri, _ = compute_assessment_priority_with_reason(
        cand, classification=classification, has_conflict=has_conflict
    )
    return pri


def normalize_missing_priority_and_ownership(
    *,
    title: str,
    reason: str,
    requested_priority: PriorityLevel,
    requested_owner: DecisionOwner,
    developer_can_recommend: bool,
    has_conflict_dependency: bool = False,
    is_conditional: bool = False,
) -> tuple[PriorityLevel, str, DecisionOwner, bool, ClarificationApproach]:
    """Enforce calibrated issue priority, non-delegatable ownership, and clarification approach."""
    combined = f"{title} {reason}"

    if is_conditional:
        return (
            PriorityLevel.PREFERENCE,
            "Conditional decision only required if the associated optional feature enters scope.",
            DecisionOwner.DECISION_DEFERRED,
            developer_can_recommend,
            "defer_until_confirmed",
        )

    if _NON_DELEGATABLE_RE.search(combined):
        final_owner = (
            DecisionOwner.DECISION_DEFERRED
            if requested_owner == DecisionOwner.DECISION_DEFERRED
            else DecisionOwner.CLIENT_DECIDES
        )
        final_dev_recommend = False
        approach: ClarificationApproach = "client_must_choose"
    else:
        final_owner = requested_owner
        final_dev_recommend = developer_can_recommend
        approach = (
            "developer_recommendation_possible"
            if final_dev_recommend
            else "client_must_choose"
        )

    if has_conflict_dependency:
        return (
            PriorityLevel.BLOCKING,
            "Contradictory scope dependency prevents proceeding until reconciled.",
            final_owner,
            final_dev_recommend,
            "confirm_exclusion_or_revision",
        )

    if requested_priority == PriorityLevel.BLOCKING:
        p_reason = (
            "Critical platform, data, or dependency choice required before scoping."
        )
    elif requested_priority == PriorityLevel.IMPORTANT:
        p_reason = (
            "Needed before final implementation planning, though preliminary scoping can note it."
        )
    else:
        p_reason = (
            "Optional preference that does not block initial requirements discovery."
        )

    return requested_priority, p_reason, final_owner, final_dev_recommend, approach
