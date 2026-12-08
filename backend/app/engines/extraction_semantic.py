"""Conservative semantic-support and fabrication checks for Engine 1 candidates (Layer 4/5)."""

from __future__ import annotations

import re
from collections.abc import Mapping

from pydantic import BaseModel, Field

from app.schemas.enums import ScopeType
from app.schemas.extraction import ExtractionCategory, ExtractionEvidenceItem, StatedActor
from app.schemas.source import SourceRecord

_DEFERRAL_PHRASES_RE = re.compile(
    r"\b("
    r"not selected|not chosen|not decided|not yet decided|not yet selected|"
    r"not finalized|undecided|to be decided|decide later|pending selection"
    r")\b",
    re.IGNORECASE,
)

_EXCLUSION_CLAUSE_RE = re.compile(
    r"\b("
    r"do not want|don't want|do not need|don't need|not required|not needed|"
    r"do not include|don't include|must not include|should not include|"
    r"exclude|excluding|without|never add|"
    r"no\s+(?:native|customer|loyalty|login|account|payment|discount|mobile|admin)|"
    r"nahi chahiye|nahin chahiye|mat daalo|mat add karo|band karo|hata do"
    r")\b",
    re.IGNORECASE,
)

_CANDIDATE_NEGATION_RE = re.compile(
    r"\b(not|no|exclude|excluded|exclusion|without|never|do not|don't|"
    r"undecided|not selected|not chosen)\b",
    re.IGNORECASE,
)

_TENTATIVE_PHRASE_RE = re.compile(
    r"\b("
    r"maybe|might|could|possibly|optional|if possible|"
    r"if the budget allows|if budget allows|if budget permits|only if approved|"
    r"subject to confirmation|to be decided|decide later|not yet selected|"
    r"not selected|not chosen|not decided|undecided|added later|(?<!no )later|"
    r"baad mein|baad me|shayad|abhi nahi|abhi nahin|dekh lenge|soch ke"
    r")\b",
    re.IGNORECASE,
)

_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
_CURRENCY_RE = re.compile(r"(?:[₹$€£]|\b(?:INR|USD|EUR|GBP)\b)", re.IGNORECASE)
_NUMBERED_DURATION_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(?:ms|millisecond|milliseconds|sec|second|seconds|hrs?|hours?|days?|weeks?|months?|years?)\b",
    re.IGNORECASE,
)
_AMBIGUOUS_WE_RE = re.compile(r"\bwe\b", re.IGNORECASE)
_EXPLICIT_PARTY_RE = re.compile(r"\b(client|developer|freelancer|i will|vendor)\b", re.IGNORECASE)

NUMBER_WORDS_TO_DIGITS: dict[str, str] = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
    "eleven": "11",
    "twelve": "12",
    "fifteen": "15",
    "twenty": "20",
    "thirty": "30",
    "fifty": "50",
}

DIGITS_TO_WORDS: dict[str, str] = {v: k for k, v in NUMBER_WORDS_TO_DIGITS.items()}


class SemanticAuditResult(BaseModel):
    """Outcome of conservative semantic and fabrication validation for one candidate."""

    rejected: bool = False
    rejection_reason: str | None = None
    needs_human_review: bool = False
    warnings: list[str] = Field(default_factory=list)


def _extract_local_clause(source_text: str, quote: str, start: int | None, end: int | None) -> str:
    """Return the sentence or clause around the quote rather than the full paragraph."""
    if start is None or end is None:
        idx = source_text.find(quote)
        if idx == -1:
            return quote
        start, end = idx, idx + len(quote)

    left = start
    min_left = max(0, start - 140)
    while left > min_left and source_text[left - 1] not in ".!?\n;":
        left -= 1

    right = end
    max_right = min(len(source_text), end + 140)
    # Stop scanning if the quote itself already ends at a sentence boundary so trailing punctuation
    # never causes the local clause window to bleed into the following sentence.
    if right <= start or source_text[right - 1] not in ".!?\n;":
        while right < max_right and source_text[right] not in ".!?\n;":
            right += 1

    return source_text[left:right].strip()


def _source_contains_number(source_text: str, numeric_token: str) -> bool:
    if re.search(rf"(?<!\d){re.escape(numeric_token)}(?!\d)", source_text):
        return True
    word = DIGITS_TO_WORDS.get(numeric_token)
    if word and re.search(rf"\b{re.escape(word)}\b", source_text, re.IGNORECASE):
        return True
    return False


def audit_candidate_semantics(
    *,
    title: str,
    description: str,
    category: ExtractionCategory,
    scope_type: ScopeType,
    stated_actor: StatedActor,
    evidence_items: list[ExtractionEvidenceItem],
    sources_by_id: Mapping[str, SourceRecord],
) -> SemanticAuditResult:
    """Run conservative Layer 4 checks against candidate claims and local source context."""
    warnings: list[str] = []
    needs_review = any(ev.requires_human_review for ev in evidence_items)

    cand_text = f"{title} {description}"
    cand_lower = cand_text.lower()
    supporting_source_ids = list(dict.fromkeys(ev.evidence.source_id for ev in evidence_items))
    combined_sources = "\n".join(
        sources_by_id[sid].content for sid in supporting_source_ids if sid in sources_by_id
    )

    local_clauses: list[str] = []
    for ev in evidence_items:
        src = sources_by_id.get(ev.evidence.source_id)
        if src is None:
            continue
        clause = _extract_local_clause(
            src.content,
            ev.evidence.quoted_text,
            ev.evidence.start_offset,
            ev.evidence.end_offset,
        )
        local_clauses.append(clause)

    # 1. Local clause negation / exclusion polarity check (sentence-scoped, not paragraph-wide)
    if local_clauses and scope_type == ScopeType.POSITIVE_REQUIREMENT:
        cleaned_clauses = [_DEFERRAL_PHRASES_RE.sub(" ", cl) for cl in local_clauses]
        all_excluded = all(bool(_EXCLUSION_CLAUSE_RE.search(cl)) for cl in cleaned_clauses)
        if all_excluded and not _CANDIDATE_NEGATION_RE.search(cand_lower):
            return SemanticAuditResult(
                rejected=True,
                rejection_reason=(
                    f"Semantic contradiction for '{title}': supporting source sentence "
                    "expresses an exclusion/negation rather than a positive requirement."
                ),
            )

        if any(_TENTATIVE_PHRASE_RE.search(cl) for cl in local_clauses):
            needs_review = True
            warnings.append(
                "Supporting source clause contains tentative, conditional, or undecided wording; "
                "verify scope_type."
            )

    # 2. Invented year / currency / numeric duration guard
    for year in _YEAR_RE.findall(cand_text):
        if year not in combined_sources:
            return SemanticAuditResult(
                rejected=True,
                rejection_reason=(
                    f"Unsupported calendar year '{year}' in '{title}' does not appear "
                    "in supporting sources."
                ),
            )

    combined_sources_lower = combined_sources.lower()
    for curr in _CURRENCY_RE.findall(cand_text):
        if curr.lower() not in combined_sources_lower:
            return SemanticAuditResult(
                rejected=True,
                rejection_reason=(
                    f"Unsupported currency specifier '{curr}' in '{title}' does not appear "
                    "in supporting sources."
                ),
            )

    for num_tok in _NUMBERED_DURATION_RE.findall(cand_text):
        normalized_num = num_tok.rstrip("0").rstrip(".") if "." in num_tok else num_tok
        if not _source_contains_number(combined_sources, normalized_num):
            return SemanticAuditResult(
                rejected=True,
                rejection_reason=(
                    f"Unsupported numeric duration/threshold '{num_tok}' in '{title}' is not "
                    "stated in supporting sources."
                ),
            )

    # 3. Responsibility attribution check for ambiguous "we"
    if category == ExtractionCategory.RESPONSIBILITY:
        if stated_actor == StatedActor.UNSPECIFIED:
            needs_review = True
            warnings.append(
                "Responsibility actor is unspecified; confirm client vs developer owner."
            )
        elif any(
            _AMBIGUOUS_WE_RE.search(cl) and not _EXPLICIT_PARTY_RE.search(cl)
            for cl in local_clauses
        ):
            needs_review = True
            warnings.append(
                "Responsibility wording uses ambiguous 'we'; verify whether client or "
                "developer owns it."
            )

    # 3b. Non-Latin / mixed-script source guard for human review
    if any(
        ch.isalpha() and ord(ch) > 127
        for ch in (" ".join(local_clauses) or combined_sources)
    ):
        needs_review = True
        warnings.append(
            "Supporting source contains non-Latin or mixed-script text; verify "
            "English requirement wording and scope manually."
        )

    # 4. Overly broad multi-feature bundling hint
    if category == ExtractionCategory.FUNCTIONAL and (
        title.count(",") >= 2 or (title.count(",") >= 1 and " and " in title.lower())
    ):
        needs_review = True
        warnings.append("Candidate may bundle multiple independent features; review atomicity.")

    return SemanticAuditResult(
        rejected=False,
        needs_human_review=needs_review,
        warnings=list(dict.fromkeys(warnings)),
    )
