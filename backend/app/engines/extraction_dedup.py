"""Conservative candidate deduplication, duplicate flagging, and contradiction linking."""

from __future__ import annotations

import re

from app.engines.extraction_semantic import NUMBER_WORDS_TO_DIGITS
from app.schemas.enums import ScopeType
from app.schemas.extraction import ExtractionCandidate

_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "be",
        "client",
        "feature",
        "for",
        "functionality",
        "must",
        "need",
        "needs",
        "not",
        "no",
        "or",
        "required",
        "requirement",
        "should",
        "store",
        "support",
        "system",
        "the",
        "to",
        "want",
        "website",
        "app",
    }
)

_UNIT_WORDS = frozenset({"page", "pages", "week", "weeks", "month", "months", "day", "days"})


def _normalize_phrase(text: str) -> str:
    cleaned = _NON_ALNUM_RE.sub(" ", text.lower())
    tokens = [tok for tok in cleaned.split() if tok and tok not in _STOPWORDS]
    return " ".join(tokens)


def _token_set(text: str) -> set[str]:
    return set(_normalize_phrase(text).split())


def _extract_numeric_tokens(text: str) -> set[str]:
    lowered = text.lower()
    digits = set(re.findall(r"\d+", lowered))
    for word, digit in NUMBER_WORDS_TO_DIGITS.items():
        if re.search(rf"\b{re.escape(word)}\b", lowered):
            digits.add(digit)
    return digits


def _unit_tokens(text: str) -> set[str]:
    words = set(_NON_ALNUM_RE.sub(" ", text.lower()).split())
    normalized: set[str] = set()
    for word in words & _UNIT_WORDS:
        normalized.add(word.rstrip("s"))
    return normalized


def _is_conservative_equivalent(a: ExtractionCandidate, b: ExtractionCandidate) -> bool:
    """Return True only when two candidates clearly express the same non-conflicting item."""
    if a.extraction_category != b.extraction_category:
        return False
    if a.scope_type != b.scope_type:
        return False
    if a.stated_actor != b.stated_actor:
        return False
    if a.is_potential_conflict or b.is_potential_conflict:
        return False

    nums_a = _extract_numeric_tokens(f"{a.title} {a.description}")
    nums_b = _extract_numeric_tokens(f"{b.title} {b.description}")
    if nums_a != nums_b:
        return False

    norm_a = _normalize_phrase(a.title)
    norm_b = _normalize_phrase(b.title)
    if norm_a and norm_a == norm_b:
        return True

    combined_a = f"{a.title} {a.description}".lower()
    combined_b = f"{b.title} {b.description}".lower()
    mobile_web_phrases = {
        "mobile friendly",
        "mobile compatible",
        "mobile compatibility",
        "work on smartphones",
        "work on mobile",
        "mobile devices",
    }
    if any(p in combined_a for p in mobile_web_phrases) and any(
        p in combined_b for p in mobile_web_phrases
    ):
        if "native" not in combined_a and "native" not in combined_b:
            return True

    tokens_a = _token_set(a.title)
    tokens_b = _token_set(b.title)
    if tokens_a and tokens_b:
        overlap = len(tokens_a & tokens_b) / max(len(tokens_a), len(tokens_b))
        if overlap >= 0.85:
            return True

    return False


def _renumber_candidates(candidates: list[ExtractionCandidate]) -> list[ExtractionCandidate]:
    renumbered: list[ExtractionCandidate] = []
    for idx, item in enumerate(candidates, start=1):
        new_id = f"REQ-{idx:03d}"
        updated_evidence = [
            ev.model_copy(
                update={
                    "evidence": ev.evidence.model_copy(update={"requirement_id": new_id})
                }
            )
            for ev in item.evidence
        ]
        renumbered.append(
            item.model_copy(update={"candidate_id": new_id, "evidence": updated_evidence})
        )
    return renumbered


def deduplicate_candidates(
    candidates: list[ExtractionCandidate],
) -> list[ExtractionCandidate]:
    """Conservatively merge equivalent non-conflicting candidates while retaining all evidence."""
    merged: list[ExtractionCandidate] = []

    for candidate in candidates:
        match_idx: int | None = None
        for idx, existing in enumerate(merged):
            if _is_conservative_equivalent(existing, candidate):
                match_idx = idx
                break

        if match_idx is None:
            merged.append(candidate)
            continue

        existing = merged[match_idx]
        seen_evidence_keys = {
            (ev.evidence.source_id, ev.evidence.quoted_text) for ev in existing.evidence
        }
        combined_evidence = list(existing.evidence)
        for ev in candidate.evidence:
            key = (ev.evidence.source_id, ev.evidence.quoted_text)
            if key not in seen_evidence_keys:
                seen_evidence_keys.add(key)
                combined_evidence.append(ev)

        combined_warnings = list(
            dict.fromkeys([*existing.validation_warnings, *candidate.validation_warnings])
        )
        needs_review = existing.needs_human_review or candidate.needs_human_review
        merged[match_idx] = existing.model_copy(
            update={
                "evidence": combined_evidence,
                "validation_warnings": combined_warnings,
                "needs_human_review": needs_review,
                "validation_outcome": (
                    "needs_review" if needs_review else existing.validation_outcome
                ),
            }
        )

    return _renumber_candidates(merged)


def flag_possible_duplicates_and_conflicts(
    candidates: list[ExtractionCandidate],
) -> tuple[list[ExtractionCandidate], list[str]]:
    """Link contradictory candidates and flag uncertain partial overlaps for human review."""
    items = [cand.model_copy() for cand in candidates]
    generated_warnings: list[str] = []

    def link(idx_a: int, idx_b: int) -> None:
        id_a, id_b = items[idx_a].candidate_id, items[idx_b].candidate_id
        if id_b not in items[idx_a].related_candidate_ids:
            items[idx_a].related_candidate_ids.append(id_b)
        if id_a not in items[idx_b].related_candidate_ids:
            items[idx_b].related_candidate_ids.append(id_a)

    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i], items[j]
            toks_a = _token_set(f"{a.title} {a.description}")
            toks_b = _token_set(f"{b.title} {b.description}")
            shared_toks = toks_a & toks_b
            title_a = _token_set(a.title)
            title_b = _token_set(b.title)

            nums_a = _extract_numeric_tokens(f"{a.title} {a.description}")
            nums_b = _extract_numeric_tokens(f"{b.title} {b.description}")
            units_a = _unit_tokens(f"{a.title} {a.description}")
            units_b = _unit_tokens(f"{b.title} {b.description}")

            # 1. Numeric contradiction on matching unit (e.g. "5 pages" vs "6 pages")
            has_numeric_conflict = bool(
                nums_a
                and nums_b
                and nums_a != nums_b
                and (units_a & units_b or len(title_a & title_b) >= 1)
            )
            # 2. Polarity contradiction (positive vs explicit exclusion on same domain capability)
            polar_pair = {a.scope_type, b.scope_type} == {
                ScopeType.POSITIVE_REQUIREMENT,
                ScopeType.EXPLICIT_EXCLUSION,
            }
            key_capabilities = {"payment", "payments", "loyalty", "login", "coupons", "android"}
            has_polarity_conflict = bool(
                polar_pair and (len(shared_toks) >= 2 or (shared_toks & key_capabilities))
            )

            if has_numeric_conflict or has_polarity_conflict:
                link(i, j)
                note_ab = a.conflict_note or f"Potential conflict with {b.candidate_id}: {b.title}."
                note_ba = b.conflict_note or f"Potential conflict with {a.candidate_id}: {a.title}."
                warn_ab = (
                    f"Potential contradiction between {a.candidate_id} and {b.candidate_id}; "
                    "preserve both for Engine 2."
                )
                items[i].is_potential_conflict = True
                items[j].is_potential_conflict = True
                items[i].conflict_note = note_ab
                items[j].conflict_note = note_ba
                items[i].needs_human_review = True
                items[j].needs_human_review = True
                items[i].validation_outcome = "needs_review"
                items[j].validation_outcome = "needs_review"
                if warn_ab not in items[i].validation_warnings:
                    items[i].validation_warnings.append(warn_ab)
                if warn_ab not in items[j].validation_warnings:
                    items[j].validation_warnings.append(warn_ab)
                generated_warnings.append(warn_ab)
                continue

            # 3. Uncertain partial duplicate (preserve separate cards, flag for review)
            if (
                a.extraction_category == b.extraction_category
                and a.scope_type == b.scope_type
                and nums_a == nums_b
                and title_a
                and title_b
            ):
                overlap = len(title_a & title_b) / max(len(title_a), len(title_b))
                if 0.5 <= overlap < 0.85:
                    link(i, j)
                    dup_note_a = (
                        f"Possible duplicate of {b.candidate_id} ({b.title}); "
                        "review before merging."
                    )
                    dup_note_b = (
                        f"Possible duplicate of {a.candidate_id} ({a.title}); "
                        "review before merging."
                    )
                    items[i].is_possible_duplicate = True
                    items[j].is_possible_duplicate = True
                    items[i].duplicate_note = items[i].duplicate_note or dup_note_a
                    items[j].duplicate_note = items[j].duplicate_note or dup_note_b
                    items[i].needs_human_review = True
                    items[j].needs_human_review = True
                    items[i].validation_outcome = "needs_review"
                    items[j].validation_outcome = "needs_review"
                    items[i].validation_warnings.append(dup_note_a)
                    items[j].validation_warnings.append(dup_note_b)
                    generated_warnings.append(
                        f"Possible duplicate candidates flagged for review: "
                        f"{a.candidate_id} and {b.candidate_id}."
                    )

    for item in items:
        item.validation_warnings = list(dict.fromkeys(item.validation_warnings))

    return items, list(dict.fromkeys(generated_warnings))
