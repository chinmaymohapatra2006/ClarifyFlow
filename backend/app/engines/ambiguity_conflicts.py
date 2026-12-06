"""Deterministic contradiction detection with phase, detail, and platform false-positive guards."""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.engines.extraction_semantic import NUMBER_WORDS_TO_DIGITS
from app.schemas.ambiguity import ConflictIssue, ConflictStatus, LLMConflictItem
from app.schemas.enums import PriorityLevel, ScopeType
from app.schemas.extraction import (
    Engine2HandoffCandidate,
    ExtractionCategory,
    StatedActor,
)

_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_UNIT_WORDS = frozenset({"page", "pages", "week", "weeks", "month", "months", "day", "days"})
_REVISION_CUES_RE = re.compile(
    r"\b(now|instead|updated|revised|changed|decided to increase|decided to reduce)\b",
    re.IGNORECASE,
)
_PHASE_1_RE = re.compile(
    r"\b(phase\s*1|initial phase|basic website now|v1|first phase)\b", re.IGNORECASE
)
_PHASE_2_RE = re.compile(
    r"\b(phase\s*2|phase\s*two|later phase|future phase|v2|phase\s*two)\b", re.IGNORECASE
)
_ELABORATION_CUES_RE = re.compile(
    r"\b(must include|includes?|with fields|fields?|such as|containing|specifically)\b",
    re.IGNORECASE,
)
_CAPABILITY_KEYWORDS = frozenset(
    {
        "payment",
        "payments",
        "loyalty",
        "login",
        "account",
        "accounts",
        "coupons",
        "coupon",
        "contact",
        "reviews",
        "search",
    }
)
_TECH_KEYWORDS = frozenset(
    {
        "react",
        "vue",
        "angular",
        "next",
        "nextjs",
        "django",
        "fastapi",
        "postgresql",
        "mysql",
        "python",
        "node",
    }
)
_ASSET_KEYWORDS = frozenset(
    {"content", "image", "images", "photo", "photos", "logo", "copy", "assets", "products"}
)
_MONTHS = frozenset(
    {
        "january",
        "february",
        "march",
        "april",
        "may",
        "june",
        "july",
        "august",
        "september",
        "october",
        "november",
        "december",
    }
)


_CONFLICT_STOPWORDS = frozenset(
    {
        "the",
        "a",
        "an",
        "and",
        "or",
        "for",
        "of",
        "in",
        "on",
        "to",
        "with",
        "be",
        "is",
        "are",
        "was",
        "were",
        "will",
        "should",
        "must",
        "can",
        "could",
        "may",
        "might",
        "that",
        "this",
        "it",
        "from",
        "by",
        "as",
        "at",
    }
)


def _tokens(text: str) -> set[str]:
    return {
        tok
        for tok in _NON_ALNUM_RE.sub(" ", text.lower()).split()
        if tok not in _CONFLICT_STOPWORDS
    }


def _extract_numbers(text: str) -> set[str]:
    lowered = text.lower()
    nums = set(re.findall(r"\d+", lowered))
    for word, digit in NUMBER_WORDS_TO_DIGITS.items():
        if re.search(rf"\b{re.escape(word)}\b", lowered):
            nums.add(digit)
    return nums


def _extract_dates(text: str) -> set[str]:
    dates: set[str] = set()
    months_pat = "|".join(_MONTHS)
    pattern = rf"\b({months_pat})\s+(\d{{1,2}})\b|\b(\d{{1,2}})\s+({months_pat})\b"
    for match in re.finditer(pattern, text.lower()):
        parts = [p for p in match.groups() if p]
        dates.add(" ".join(sorted(parts)))
    return dates


def _candidate_quotes(c: Engine2HandoffCandidate) -> str:
    return " | ".join(ev.evidence.quoted_text for ev in c.evidence)


def _is_cross_platform_additive(a: Engine2HandoffCandidate, b: Engine2HandoffCandidate) -> bool:
    """Protect against false positives like responsive website vs Android mobile app."""
    ta = f"{a.title} {a.description}".lower()
    tb = f"{b.title} {b.description}".lower()
    web_side = ("website" in ta or "web" in ta) and "native" not in ta and "mobile app" not in ta
    native_side = ("mobile app" in tb or "android" in tb or "ios" in tb) and "website" not in tb
    if web_side and native_side:
        return True
    web_side_b = ("website" in tb or "web" in tb) and "native" not in tb and "mobile app" not in tb
    native_side_a = ("mobile app" in ta or "android" in ta or "ios" in ta) and "website" not in ta
    return web_side_b and native_side_a


def _has_distinct_project_phases(a: Engine2HandoffCandidate, b: Engine2HandoffCandidate) -> bool:
    """Different delivery phases (Phase 1 vs Phase 2) explain scope evolution, not conflict."""
    ta = f"{a.title} {a.description} {_candidate_quotes(a)}"
    tb = f"{b.title} {b.description} {_candidate_quotes(b)}"
    return bool(
        (_PHASE_1_RE.search(ta) and _PHASE_2_RE.search(tb))
        or (_PHASE_2_RE.search(ta) and _PHASE_1_RE.search(tb))
    )


def _is_elaboration_pair(a: Engine2HandoffCandidate, b: Engine2HandoffCandidate) -> bool:
    """Protect child-field refinement ('contact form' + 'name and email fields') from conflicts."""
    if a.scope_type != b.scope_type:
        return False
    ta = f"{a.title} {a.description} {_candidate_quotes(a)}"
    tb = f"{b.title} {b.description} {_candidate_quotes(b)}"
    shared = _tokens(a.title) & _tokens(b.title)
    if len(shared) < 1:
        return False
    nums_a = _extract_numbers(ta)
    nums_b = _extract_numbers(tb)
    if nums_a and nums_b and nums_a != nums_b:
        return False
    return bool(_ELABORATION_CUES_RE.search(ta) or _ELABORATION_CUES_RE.search(tb))


def detect_conflicts(
    project_id: str,
    candidates: Sequence[Engine2HandoffCandidate],
    ai_conflicts: Sequence[LLMConflictItem],
) -> tuple[list[ConflictIssue], list[str]]:
    """Combine deterministic and AI contradiction checks with strict false-positive guards."""
    by_id = {c.candidate_id: c for c in candidates}
    found: list[ConflictIssue] = []
    rejected: list[str] = []
    seen_pairs: set[tuple[str, ...]] = set()

    def build_issue(
        *,
        idx_num: int,
        title: str,
        conflict_type: str,
        conflict_status: ConflictStatus,
        dimension: str,
        description: str,
        req_ids: list[str],
        priority: PriorityLevel,
        reason: str,
        is_revision: bool,
    ) -> ConflictIssue:
        matched_cands = [by_id[rid] for rid in req_ids]
        src_ids = list(dict.fromkeys(sid for c in matched_cands for sid in c.source_ids))
        ev_ids = list(
            dict.fromkeys(ev.evidence.evidence_id for c in matched_cands for ev in c.evidence)
        )
        statements = [
            f"{c.candidate_id} ({', '.join(c.source_ids) or 'source'}): "
            f"{_candidate_quotes(c) or c.description}"
            for c in matched_cands
        ]
        return ConflictIssue(
            conflict_id=f"CNF-{idx_num:03d}",
            project_id=project_id,
            title=title,
            conflict_type=conflict_type,  # type: ignore[arg-type]
            conflict_status=conflict_status,
            conflicting_dimension=dimension,
            description=description,
            related_requirement_ids=req_ids,
            source_ids=src_ids,
            evidence_ids=ev_ids,
            statements=statements,
            priority=priority,
            priority_reason=reason,
            is_possible_revision=is_revision,
        )

    for i in range(len(candidates)):
        for j in range(i + 1, len(candidates)):
            a, b = candidates[i], candidates[j]
            if _is_cross_platform_additive(a, b) or _has_distinct_project_phases(a, b):
                continue

            pair_key = tuple(sorted((a.candidate_id, b.candidate_id)))
            ta_full = f"{a.title} {a.description} {_candidate_quotes(a)}"
            tb_full = f"{b.title} {b.description} {_candidate_quotes(b)}"
            toks_a = _tokens(ta_full)
            toks_b = _tokens(tb_full)
            shared = toks_a & toks_b
            title_shared = _tokens(a.title) & _tokens(b.title)

            nums_a = _extract_numbers(f"{a.title} {a.description}")
            nums_b = _extract_numbers(f"{b.title} {b.description}")
            units_a = {u.rstrip("s") for u in toks_a & _UNIT_WORDS}
            units_b = {u.rstrip("s") for u in toks_b & _UNIT_WORDS}

            is_revision = bool(_REVISION_CUES_RE.search(f"{ta_full} {tb_full}"))

            # A. Numeric / page-count / quantity conflict or scope revision
            if (
                nums_a
                and nums_b
                and nums_a != nums_b
                and (units_a & units_b or len(title_shared) >= 1)
            ):
                if pair_key not in seen_pairs:
                    seen_pairs.add(pair_key)
                    c_type = "scope_revision" if is_revision else "numeric"
                    desc = (
                        f"{b.candidate_id} appears to revise {a.candidate_id} with differing "
                        "quantities. Both statements are preserved until confirmed."
                        if is_revision
                        else (
                            f"Sources state differing quantities across {a.candidate_id} and "
                            f"{b.candidate_id}. Neither can be treated as final cleanly."
                        )
                    )
                    dim = "page_count" if ("page" in units_a or "page" in units_b) else "quantity"
                    found.append(
                        build_issue(
                            idx_num=len(found) + 1,
                            title=f"Conflicting quantities: {a.title} vs {b.title}",
                            conflict_type=c_type,
                            conflict_status=(
                                "potential_contradiction"
                                if is_revision
                                else "definite_contradiction"
                            ),
                            dimension=dim,
                            description=desc,
                            req_ids=[a.candidate_id, b.candidate_id],
                            priority=PriorityLevel.BLOCKING,
                            reason="Differing quantitative bounds change deliverables and effort.",
                            is_revision=is_revision,
                        )
                    )
                continue

            # B. Technical constraint inclusion vs exclusion
            if {a.scope_type, b.scope_type} == {
                ScopeType.POSITIVE_REQUIREMENT,
                ScopeType.EXPLICIT_EXCLUSION,
            } and (shared & _TECH_KEYWORDS):
                if pair_key not in seen_pairs:
                    seen_pairs.add(pair_key)
                    tech_toks = ", ".join(sorted(shared & _TECH_KEYWORDS))
                    found.append(
                        build_issue(
                            idx_num=len(found) + 1,
                            title=f"Technical constraint conflict: {tech_toks}",
                            conflict_type="technical_constraint",
                            conflict_status="definite_contradiction",
                            dimension="technology_choice",
                            description=(
                                f"{a.candidate_id} requires while {b.candidate_id} prohibits the "
                                "same technology."
                            ),
                            req_ids=[a.candidate_id, b.candidate_id],
                            priority=PriorityLevel.BLOCKING,
                            reason="Directly opposing technology constraints prevent work.",
                            is_revision=is_revision,
                        )
                    )
                continue

            # C. Feature inclusion vs exclusion conflict
            if {a.scope_type, b.scope_type} == {
                ScopeType.POSITIVE_REQUIREMENT,
                ScopeType.EXPLICIT_EXCLUSION,
            } and (shared & _CAPABILITY_KEYWORDS or len(title_shared) >= 2):
                if pair_key not in seen_pairs:
                    seen_pairs.add(pair_key)
                    found.append(
                        build_issue(
                            idx_num=len(found) + 1,
                            title=f"Inclusion vs exclusion conflict: {a.title}",
                            conflict_type="inclusion_exclusion",
                            conflict_status="definite_contradiction",
                            dimension="feature_inclusion",
                            description=(
                                f"{a.candidate_id} includes while {b.candidate_id} excludes the "
                                "same capability."
                            ),
                            req_ids=[a.candidate_id, b.candidate_id],
                            priority=PriorityLevel.BLOCKING,
                            reason="Opposing inclusion and exclusion leaves feature scope unclear.",
                            is_revision=is_revision,
                        )
                    )
                continue

            # D. Platform exclusivity conflict ("Android only" vs "iOS only")
            if (
                a.extraction_category == ExtractionCategory.PLATFORM
                and b.extraction_category == ExtractionCategory.PLATFORM
            ):
                ta_low, tb_low = ta_full.lower(), tb_full.lower()
                if (
                    ("android only" in ta_low and "ios only" in tb_low)
                    or ("ios only" in ta_low and "android only" in tb_low)
                ):
                    if pair_key not in seen_pairs:
                        seen_pairs.add(pair_key)
                        found.append(
                            build_issue(
                                idx_num=len(found) + 1,
                                title="Conflicting platform scope: Android-only vs iOS-only",
                                conflict_type="platform",
                                conflict_status="definite_contradiction",
                                dimension="target_platform",
                                description=(
                                    f"{a.candidate_id} and {b.candidate_id} declare mutually "
                                    "exclusive single-platform constraints."
                                ),
                                req_ids=[a.candidate_id, b.candidate_id],
                                priority=PriorityLevel.BLOCKING,
                                reason="Target platform determines core architecture.",
                                is_revision=is_revision,
                            )
                        )
                    continue

            # E. Timeline conflict (different explicit dates)
            if (
                a.extraction_category == ExtractionCategory.TIMELINE
                and b.extraction_category == ExtractionCategory.TIMELINE
            ):
                dates_a = _extract_dates(ta_full)
                dates_b = _extract_dates(tb_full)
                if dates_a and dates_b and dates_a != dates_b:
                    if pair_key not in seen_pairs:
                        seen_pairs.add(pair_key)
                        found.append(
                            build_issue(
                                idx_num=len(found) + 1,
                                title="Conflicting delivery timelines",
                                conflict_type="timeline",
                                conflict_status="definite_contradiction",
                                dimension="delivery_date",
                                description=(
                                    f"{a.candidate_id} and {b.candidate_id} state conflicting "
                                    "delivery dates."
                                ),
                                req_ids=[a.candidate_id, b.candidate_id],
                                priority=PriorityLevel.BLOCKING,
                                reason="Delivery commitment cannot rely on contradictory dates.",
                                is_revision=is_revision,
                            )
                        )
                    continue

            # F. Responsibility conflict (Client vs Developer over same material asset)
            if (
                a.extraction_category == ExtractionCategory.RESPONSIBILITY
                and b.extraction_category == ExtractionCategory.RESPONSIBILITY
                and {a.stated_actor, b.stated_actor} == {StatedActor.CLIENT, StatedActor.DEVELOPER}
                and (shared & _ASSET_KEYWORDS)
            ):
                if pair_key not in seen_pairs:
                    seen_pairs.add(pair_key)
                    found.append(
                        build_issue(
                            idx_num=len(found) + 1,
                            title="Conflicting responsibility assignment",
                            conflict_type="responsibility",
                            conflict_status="definite_contradiction",
                            dimension="asset_ownership",
                            description=(
                                f"{a.candidate_id} assigns ownership to {a.stated_actor}, while "
                                f"{b.candidate_id} assigns the same asset to {b.stated_actor}."
                            ),
                            req_ids=[a.candidate_id, b.candidate_id],
                            priority=PriorityLevel.BLOCKING,
                            reason="Clear ownership of client/developer materials is required.",
                            is_revision=is_revision,
                        )
                    )

    # Validate AI-proposed conflicts with strict anti-false-positive filters
    for ai_c in ai_conflicts:
        valid_ids = [rid for rid in dict.fromkeys(ai_c.related_requirement_ids) if rid in by_id]
        if len(valid_ids) < 2:
            rejected.append(
                f"Rejected AI conflict '{ai_c.title}': references fewer than 2 valid requirements."
            )
            continue

        c1, c2 = by_id[valid_ids[0]], by_id[valid_ids[1]]
        if _is_cross_platform_additive(c1, c2):
            rejected.append(
                f"Filtered false-positive AI conflict '{ai_c.title}': "
                "distinct web/mobile deliverables."
            )
            continue
        if _has_distinct_project_phases(c1, c2):
            rejected.append(
                f"Filtered false-positive AI conflict '{ai_c.title}': separate delivery phases."
            )
            continue
        if _is_elaboration_pair(c1, c2):
            rejected.append(
                f"Filtered false-positive AI conflict '{ai_c.title}': "
                "second statement adds detail rather than contradicting."
            )
            continue

        pair_key = tuple(sorted(valid_ids))
        if pair_key in seen_pairs:
            continue

        seen_pairs.add(pair_key)
        found.append(
            build_issue(
                idx_num=len(found) + 1,
                title=ai_c.title.strip(),
                conflict_type=ai_c.conflict_type,
                conflict_status="potential_contradiction",
                dimension=ai_c.conflict_type,
                description=ai_c.description.strip(),
                req_ids=valid_ids,
                priority=ai_c.priority,
                reason="Detected conflicting statements requiring human review.",
                is_revision=ai_c.is_possible_revision,
            )
        )

    return found, rejected
