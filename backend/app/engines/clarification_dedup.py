"""Deterministic deduplication and grouping for Engine 3 clarification questions."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.schemas.clarification import DecisionDispositionOption, QuestionGroup
from app.schemas.enums import PriorityLevel, QuestionType

_PRIORITY_RANK: dict[PriorityLevel, int] = {
    PriorityLevel.BLOCKING: 0,
    PriorityLevel.IMPORTANT: 1,
    PriorityLevel.PREFERENCE: 2,
}

_STOP_WORDS = frozenset(
    {
        "the",
        "a",
        "an",
        "or",
        "and",
        "for",
        "to",
        "of",
        "in",
        "on",
        "is",
        "are",
        "be",
        "do",
        "you",
        "have",
        "which",
        "what",
        "should",
        "would",
        "we",
        "use",
        "used",
        "like",
        "us",
        "your",
        "this",
        "current",
        "project",
        "client",
        "has",
        "selected",
        "preferred",
    }
)


@dataclass
class CandidateClarificationDraft:
    """Intermediate un-indexed clarification item before final ranking & ID assignment."""

    topic_key: str
    question_text: str
    reason: str
    priority: PriorityLevel
    priority_reason: str
    question_type: QuestionType
    question_group: QuestionGroup
    related_issue_ids: list[str]
    related_requirement_ids: list[str]
    source_ids: list[str]
    evidence_ids: list[str]
    developer_can_recommend: bool
    decision_ownership_options: list[DecisionDispositionOption]


def canonical_topic_signature(topic_key: str, question_text: str) -> str:
    """Compute a normalized dedup signature keeping distinct financial/scope questions apart."""
    lowered = question_text.lower()

    # Keep fee/cost responsibility distinct from gateway provider selection
    if any(w in lowered for w in ("fee", "fees", "charges", "commission", "who will cover")):
        return "topic:payment_fees"
    if any(
        w in lowered
        for w in ("payment gateway", "payment provider", "payment service", "gateway")
    ):
        return "topic:payment_provider"

    if topic_key:
        return f"topic:{topic_key}"

    tokens = [
        tok
        for tok in re.sub(r"[^a-z0-9\s]", " ", lowered).split()
        if tok not in _STOP_WORDS
    ]
    return "tokens:" + "_".join(sorted(tokens)[:6])


def _merge_unique(left: list[str], right: list[str]) -> list[str]:
    return list(dict.fromkeys([*left, *right]))


def _merge_options(
    left: list[DecisionDispositionOption],
    right: list[DecisionDispositionOption],
    *,
    allow_dev: bool,
) -> list[DecisionDispositionOption]:
    merged: list[DecisionDispositionOption] = []
    for opt in [*left, *right]:
        if opt == "developer_proposes" and not allow_dev:
            continue
        if opt not in merged:
            merged.append(opt)
    return merged


def deduplicate_question_drafts(
    drafts: list[CandidateClarificationDraft],
) -> tuple[list[CandidateClarificationDraft], list[str]]:
    """Merge semantically duplicate questions while retaining all issue/requirement links."""
    merged_by_sig: dict[str, CandidateClarificationDraft] = {}
    notes: list[str] = []

    for draft in drafts:
        sig = canonical_topic_signature(draft.topic_key, draft.question_text)
        existing = merged_by_sig.get(sig)
        if existing is None:
            merged_by_sig[sig] = draft
            continue

        # Merge duplicate: retain higher priority, cleaner question wording, united links
        keep_new_wording = len(draft.question_text) < len(existing.question_text)
        best_priority = (
            draft.priority
            if _PRIORITY_RANK[draft.priority] < _PRIORITY_RANK[existing.priority]
            else existing.priority
        )
        best_pri_reason = (
            draft.priority_reason
            if _PRIORITY_RANK[draft.priority] < _PRIORITY_RANK[existing.priority]
            else existing.priority_reason
        )
        allow_dev = existing.developer_can_recommend and draft.developer_can_recommend
        merged_by_sig[sig] = CandidateClarificationDraft(
            topic_key=existing.topic_key,
            question_text=draft.question_text if keep_new_wording else existing.question_text,
            reason=existing.reason,
            priority=best_priority,
            priority_reason=best_pri_reason,
            question_type=existing.question_type,
            question_group=existing.question_group,
            related_issue_ids=_merge_unique(existing.related_issue_ids, draft.related_issue_ids),
            related_requirement_ids=_merge_unique(
                existing.related_requirement_ids, draft.related_requirement_ids
            ),
            source_ids=_merge_unique(existing.source_ids, draft.source_ids),
            evidence_ids=_merge_unique(existing.evidence_ids, draft.evidence_ids),
            developer_can_recommend=allow_dev,
            decision_ownership_options=_merge_options(
                existing.decision_ownership_options,
                draft.decision_ownership_options,
                allow_dev=allow_dev,
            ),
        )
        notes.append(f"Consolidated duplicate clarification topic '{sig}'.")

    return list(merged_by_sig.values()), notes
