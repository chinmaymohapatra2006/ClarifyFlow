"""Deterministic contextual vague-language, exclusion, and tentative-scope rules."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from app.schemas.enums import RequirementClassification, ScopeType
from app.schemas.extraction import Engine2HandoffCandidate, ExtractionCategory, StatedActor

SUBJECTIVE_DESIGN_TERMS = (
    "modern",
    "premium",
    "simple",
    "minimal",
    "clean look",
    "professional",
    "aesthetic",
    "high quality",
    "user-friendly",
    "easy to use",
    "intuitive",
)

# Mild structural adjectives that should not downgrade concrete multi-page specs on their own
MILD_MODIFIERS = frozenset({"simple", "minimal", "clean look", "high quality"})

CONCRETE_SCOPE_ANCHOR_RE = re.compile(
    r"(\b(?:two|three|four|five|six|seven|eight|ten|\d+)\s*-?\s*pages?\b"
    r"|\bportfolio\b|\breact\b|\bpostgresql\b|\boauth2?\b|\bresponsive on mobile\b)",
    re.IGNORECASE,
)

DESIGN_MEASURABLE_ANCHORS_RE = re.compile(
    r"(#[0-9a-f]{3,8}\b|\bfigma\b|\bsketch\b|\bbrand guidelines?\b|\btailwind\b|\bwcag\b)",
    re.IGNORECASE,
)

PERFORMANCE_VAGUE_TERMS = ("fast", "quickly", "high performance", "performant")
SECURITY_SCALABILITY_TERMS = ("secure", "scalable", "robust", "reliable")
VAGUE_TIMELINE_TERMS = ("asap", "soon", "as soon as possible", "quickly", "shortly", "jaldi")

MEASURABLE_NUMERIC_TARGET_RE = re.compile(
    r"(\b(?:\d+(?:\.\d+)?|one|two|three|four|five|six|ten)\s*"
    r"(?:ms|millisecond|milliseconds|sec|second|seconds|minute|minutes|%|fps|mb|users?|rps)\b"
    r"|\boauth2?\b|\btls\b|\baes-?\d+\b|\bsso\b|\bgdpr\b|\bhipaa\b)",
    re.IGNORECASE,
)

TEST_LOAD_QUALIFIER_RE = re.compile(r"\b(specified test load|test load)\b", re.IGNORECASE)

_MONTH_NAMES_PAT = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
INCOMPLETE_DATE_RE = re.compile(
    rf"\b(?:by the \d{{1,2}}(?:st|nd|rd|th)|in \d+ weeks?|in two weeks?|"
    rf"{_MONTH_NAMES_PAT}\s+\d{{1,2}}(?:st|nd|rd|th)?|"
    rf"\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH_NAMES_PAT})\b",
    re.IGNORECASE,
)
CALENDAR_YEAR_RE = re.compile(r"\b20\d{2}\b")
CURRENCY_RE = re.compile(r"(?:[₹$€£]|\b(?:INR|USD|EUR|GBP)\b)", re.IGNORECASE)
APPROXIMATE_BUDGET_RE = re.compile(
    r"\b(?:around|approx(?:imately)?|about)\s+\d+k?\b", re.IGNORECASE
)
UNDECIDED_PHRASE_RE = re.compile(
    r"\b(not selected|not chosen|not decided|undecided|to be decided|decide later)\b",
    re.IGNORECASE,
)
CONDITIONAL_PHRASE_RE = re.compile(
    r"\b(if we include|if the budget allows|only if approved|phase 2|maybe|might|could|optional)\b",
    re.IGNORECASE,
)


class ContextualAmbiguitySignal(BaseModel):
    """Deterministic assessment guidance derived from context rather than naive keywords."""

    force_classification: RequirementClassification | None = None
    vague_terms: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    is_vague_language: bool = False
    is_incomplete_detail: bool = False
    requires_human_review: bool = False


def evaluate_contextual_ambiguity(
    cand: Engine2HandoffCandidate,
) -> ContextualAmbiguitySignal:
    """Inspect requirement wording + evidence quotes to flag contextual ambiguity safely."""
    quote_text = " ".join(ev.evidence.quoted_text for ev in cand.evidence)
    combined = f"{cand.title} {cand.description} {quote_text}"
    lowered = combined.lower()

    vague_terms: list[str] = []
    notes: list[str] = []
    is_vague = False
    is_incomplete = False
    force_cls: RequirementClassification | None = None
    requires_review = cand.needs_human_review or any(
        ev.requires_human_review for ev in cand.evidence
    )

    # 1. Explicit exclusions remain clear out-of-scope boundary rules
    if cand.scope_type == ScopeType.EXPLICIT_EXCLUSION:
        return ContextualAmbiguitySignal(
            force_classification=RequirementClassification.CONFIRMED,
            notes=[
                "Explicitly excluded from project scope; keep out of required deliverables."
            ],
            requires_human_review=requires_review,
        )

    # 2. Tentative / conditional / deferred statements remain Unclear
    if cand.scope_type == ScopeType.TENTATIVE_IDEA or UNDECIDED_PHRASE_RE.search(combined):
        force_cls = RequirementClassification.UNCLEAR
        is_incomplete = True
        requires_review = True
        if CONDITIONAL_PHRASE_RE.search(combined):
            notes.append(
                "Conditional or tentative feature; confirm whether it belongs in current "
                "scope or Phase 2."
            )
        else:
            notes.append(
                "Undecided or deferred statement; requires confirmation before finalizing scope."
            )

    # 3. Developer proposals require explicit client decision
    if cand.scope_type == ScopeType.DEVELOPER_PROPOSAL:
        requires_review = True
        notes.append("Developer-proposed option awaiting client confirmation.")

    # 4. Subjective visual / UX wording with context check against concrete structural scope
    if not DESIGN_MEASURABLE_ANCHORS_RE.search(combined):
        hits = [
            term
            for term in SUBJECTIVE_DESIGN_TERMS
            if re.search(rf"\b{re.escape(term)}\b", lowered)
        ]
        if hits:
            vague_terms.extend(hits)
            has_concrete_structure = bool(CONCRETE_SCOPE_ANCHOR_RE.search(combined))
            only_mild_modifiers = all(h in MILD_MODIFIERS for h in hits)
            if has_concrete_structure and only_mild_modifiers:
                # Preserve Confirmed structural scope while noting broad adjective preference
                notes.append(
                    f"Core scope is clear; adjective ({', '.join(hits)}) reflects a style "
                    "preference."
                )
            else:
                is_vague = True
                force_cls = RequirementClassification.UNCLEAR
                notes.append(
                    f"Client used subjective wording ({', '.join(hits)}) without defining "
                    "measurable examples or criteria."
                )

    # 5. Performance / security / scalability only flagged if measurable targets are absent
    has_measurable_target = bool(MEASURABLE_NUMERIC_TARGET_RE.search(combined))
    if has_measurable_target and TEST_LOAD_QUALIFIER_RE.search(combined):
        notes.append(
            "Measurable response-time target is provided; verify test-load volume assumptions "
            "if unspecified."
        )
    elif not has_measurable_target:
        perf_hits = [
            t
            for t in PERFORMANCE_VAGUE_TERMS + SECURITY_SCALABILITY_TERMS
            if re.search(rf"\b{re.escape(t)}\b", lowered)
        ]
        if cand.extraction_category == ExtractionCategory.TIMELINE:
            perf_hits = [t for t in perf_hits if t != "quickly"]
        if perf_hits:
            vague_terms.extend(perf_hits)
            is_vague = True
            force_cls = RequirementClassification.UNCLEAR
            notes.append(
                f"Quality expectation ({', '.join(perf_hits)}) has no measurable target."
            )

    # 6. Timeline / budget / incomplete date ambiguity
    if cand.extraction_category == ExtractionCategory.TIMELINE:
        time_hits = [
            t for t in VAGUE_TIMELINE_TERMS if re.search(rf"\b{re.escape(t)}\b", lowered)
        ]
        if time_hits:
            vague_terms.extend(time_hits)
            is_vague = True
            is_incomplete = True
            force_cls = RequirementClassification.UNCLEAR
            notes.append("Timeline uses urgent/vague phrasing without an agreed calendar date.")
        elif INCOMPLETE_DATE_RE.search(combined) and not CALENDAR_YEAR_RE.search(combined):
            is_incomplete = True
            force_cls = RequirementClassification.UNCLEAR
            notes.append("Deadline omits calendar year, month, or baseline start date.")

    if cand.extraction_category == ExtractionCategory.BUDGET:
        if APPROXIMATE_BUDGET_RE.search(combined) or not CURRENCY_RE.search(combined):
            is_incomplete = True
            force_cls = RequirementClassification.UNCLEAR
            notes.append("Budget figure is approximate or omits explicit currency.")

    # 7. Ambiguous responsibility pronoun ("we" or unspecified speaker)
    if cand.extraction_category == ExtractionCategory.RESPONSIBILITY and (
        cand.stated_actor == StatedActor.UNSPECIFIED
        or re.search(r"\bwe\b", quote_text, re.IGNORECASE)
    ):
        force_cls = RequirementClassification.UNCLEAR
        requires_review = True
        notes.append(
            "Responsibility uses ambiguous 'we' or lacks confirmed client/developer ownership."
        )

    return ContextualAmbiguitySignal(
        force_classification=force_cls,
        vague_terms=list(dict.fromkeys(vague_terms)),
        notes=list(dict.fromkeys(notes)),
        is_vague_language=is_vague,
        is_incomplete_detail=is_incomplete,
        requires_human_review=requires_review,
    )
