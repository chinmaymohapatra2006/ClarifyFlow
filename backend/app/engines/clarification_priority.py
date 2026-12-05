"""Priority ranking, group ordering, and non-blocking limit enforcement for Engine 3."""

from __future__ import annotations

from app.engines.clarification_dedup import CandidateClarificationDraft
from app.schemas.clarification import QuestionGroup
from app.schemas.enums import PriorityLevel, QuestionType

PRIORITY_WEIGHT: dict[PriorityLevel, int] = {
    PriorityLevel.BLOCKING: 0,
    PriorityLevel.IMPORTANT: 1,
    PriorityLevel.PREFERENCE: 2,
}

QUESTION_TYPE_WEIGHT: dict[QuestionType, int] = {
    QuestionType.CONFLICT_RESOLUTION: 0,
    QuestionType.MISSING_INFORMATION: 1,
    QuestionType.DECISION_OWNERSHIP: 2,
    QuestionType.AMBIGUITY_RESOLUTION: 3,
    QuestionType.CONFIRMATION: 4,
}

GROUP_WEIGHT: dict[QuestionGroup, int] = {
    "conflicting_requirements": 0,
    "project_scope": 1,
    "integrations": 2,
    "timeline": 3,
    "content_and_responsibilities": 4,
    "technical_decisions": 5,
    "design_preferences": 6,
    "other": 7,
}


def sort_clarification_drafts(
    drafts: list[CandidateClarificationDraft],
) -> list[CandidateClarificationDraft]:
    """Order questions stably: Blocking first, then Important, then Preference."""
    return sorted(
        drafts,
        key=lambda item: (
            PRIORITY_WEIGHT[item.priority],
            QUESTION_TYPE_WEIGHT[item.question_type],
            GROUP_WEIGHT[item.question_group],
            item.related_issue_ids[0] if item.related_issue_ids else "",
            item.question_text.lower(),
        ),
    )


def limit_clarification_drafts(
    ordered_drafts: list[CandidateClarificationDraft],
    *,
    max_questions: int = 10,
) -> tuple[list[CandidateClarificationDraft], list[str], list[str]]:
    """Apply configurable question cap without ever silently dropping Blocking questions."""
    selected: list[CandidateClarificationDraft] = []
    overflow_issue_ids: list[str] = []
    warnings: list[str] = []

    blocking_drafts = [d for d in ordered_drafts if d.priority == PriorityLevel.BLOCKING]
    non_blocking_drafts = [d for d in ordered_drafts if d.priority != PriorityLevel.BLOCKING]

    # Never hide blocking questions even when count exceeds max_questions
    if len(blocking_drafts) > max_questions:
        selected.extend(blocking_drafts)
        warnings.append(
            f"Retained all {len(blocking_drafts)} blocking question(s) above limit {max_questions}."
        )
        for d in non_blocking_drafts:
            overflow_issue_ids.extend(d.related_issue_ids)
    else:
        selected.extend(blocking_drafts)
        remaining_slots = max_questions - len(selected)
        selected.extend(non_blocking_drafts[:remaining_slots])
        for d in non_blocking_drafts[remaining_slots:]:
            overflow_issue_ids.extend(d.related_issue_ids)

    deduped_overflow = list(dict.fromkeys(overflow_issue_ids))
    if deduped_overflow and len(blocking_drafts) <= max_questions:
        warnings.append(
            f"Limited active question list to {len(selected)} prioritized question(s); "
            f"{len(deduped_overflow)} additional issue(s) remain tracked separately."
        )

    return selected, deduped_overflow, warnings
