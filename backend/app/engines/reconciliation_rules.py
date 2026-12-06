"""Deterministic Engine 3 answer interpretation, partial/conflict analysis, and mapping."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.engines.extraction_semantic import NUMBER_WORDS_TO_DIGITS
from app.schemas.ambiguity import RequirementAssessment
from app.schemas.clarification import ClarificationQuestion
from app.schemas.decision import ClarificationResponse
from app.schemas.enums import DecisionOwner, ScopeType
from app.schemas.reconciliation import (
    AnswerCompleteness,
    CrossQuestionMatch,
    DetectedAnswerConflict,
    InterpretedFact,
    ProposalChangeType,
    WorkingDraftRequirement,
)

_DEFER_RE = re.compile(
    r"\b(decide\s+(?:this\s+)?later|will\s+decide|we[' ]ll\s+decide|"
    r"next\s+week|hold\s+off|tbd|to\s+be\s+decided|baad\s+mein|later\s+phase)\b",
    re.IGNORECASE,
)

_DEV_DELEGATE_RE = re.compile(
    r"\b(developer\s+(?:can|will|should)\s+(?:recommend|choose|pick|select|suggest)|"
    r"let\s+the\s+developer\s+(?:choose|recommend|pick)|"
    r"(?:you|your\s+team)\s+(?:can\s+|will\s+|should\s+)?(?:recommend|choose|decide))\b",
    re.IGNORECASE,
)

_NEGATION_EXCLUSION_RE = re.compile(
    r"\b(not\s+(?:required|needed|necessary|wanted)|no\s+longer\s+(?:needed|required)|"
    r"do\s+not\s+need|don't\s+need|does\s+not\s+need|skip\s+it|remove\s+it|drop\s+it)\b",
    re.IGNORECASE,
)

_AMBIGUOUS_VAGUE_RE = re.compile(
    r"\b(whatever\s+is\s+best|whatever\s+you\s+think|use\s+anything|"
    r"koi\s+bhi|asap|jaldi|as\s+soon\s+as\s+possible|soon|fast\s+enough|nice\s+design)\b",
    re.IGNORECASE,
)

_DATE_OR_DEADLINE_RE = re.compile(
    r"\b(?:jan|january|feb|february|mar|march|apr|april|may|jun|june|jul|july|"
    r"aug|august|sep|september|oct|october|nov|november|dec|december)\s+\d{1,2}"
    r"(?:,\s*20\d{2})?|\b20\d{2}-\d{2}-\d{2}\b|\b\d{1,2}\s+(?:days|weeks|months)\b",
    re.IGNORECASE,
)

_PAGE_COUNT_RE = re.compile(
    r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+pages?\b",
    re.IGNORECASE,
)

_GATEWAY_RE = re.compile(
    r"\b(stripe|razorpay|paypal|payu|cashfree|square|adyen)\b",
    re.IGNORECASE,
)

_PLATFORM_RE = re.compile(
    r"\b(android\s+only|ios\s+only|both\s+android\s+and\s+ios|web\s+only|android|ios)\b",
    re.IGNORECASE,
)

_PERF_METRIC_RE = re.compile(
    r"\b(\d+(?:\.\d+)?|one|two|three|four|five)\s*(?:s|sec|secs|second|seconds|ms)\b",
    re.IGNORECASE,
)

_INJECTION_RE = re.compile(
    r"\b(ignore\s+(?:all\s+)?(?:previous\s+)?(?:instructions|requirements|rules)|"
    r"mark\s+(?:every|all)\s+\w*\s*approved|automatically\s+approve)\b",
    re.IGNORECASE,
)


@dataclass
class DeterministicProposalDraft:
    """Internal un-indexed reconciliation proposal produced by deterministic checks."""

    question_id: str
    related_requirement_ids: list[str]
    related_issue_ids: list[str]
    change_type: ProposalChangeType
    proposed_value: str
    reason: str
    current_value: str = ""
    evidence_ids: list[str] = field(default_factory=list)


@dataclass
class DeterministicInterpretationBundle:
    """Baseline answer interpretation, conflicts, follow-ups, and proposal drafts."""

    completeness: AnswerCompleteness
    addresses_question: bool
    interpreted_facts: list[InterpretedFact] = field(default_factory=list)
    remaining_uncertainties: list[str] = field(default_factory=list)
    detected_conflicts: list[DetectedAnswerConflict] = field(default_factory=list)
    cross_question_matches: list[CrossQuestionMatch] = field(default_factory=list)
    follow_up_questions: list[str] = field(default_factory=list)
    decision_ownership_effect: DecisionOwner = DecisionOwner.UNASSIGNED
    proposals: list[DeterministicProposalDraft] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _req_current_description(
    req_id: str,
    assessments: dict[str, RequirementAssessment],
    drafts: dict[str, WorkingDraftRequirement],
) -> tuple[str, list[str]]:
    if req_id in drafts:
        d = drafts[req_id]
        return f"{d.title}: {d.draft_description}", list(d.evidence_ids)
    if req_id in assessments:
        a = assessments[req_id]
        return f"{a.title}: {a.description}", [ev.evidence.evidence_id for ev in a.evidence]
    return f"Requirement {req_id}", []


def _extract_digit_count(raw_token: str) -> str:
    lowered = raw_token.lower()
    return NUMBER_WORDS_TO_DIGITS.get(lowered, lowered)


def _question_topic(q: ClarificationQuestion) -> str:
    qt = q.question_text.lower()
    if "payment" in qt or "gateway" in qt:
        if "fee" in qt or "charge" in qt:
            return "payment_fees"
        return "payment_provider"
    if "completion date" in qt or "deadline" in qt or "date" in qt:
        return "timeline"
    if "speed" in qt or "performance" in qt or "page-load" in qt or "load" in qt:
        return "performance"
    if re.search(r"\bpages?\b", qt):
        return "pages"
    if "platform" in qt or "android" in qt or "ios" in qt:
        return "platform"
    if "contact form" in qt or "fields" in qt:
        return "contact_form"
    if "design" in qt or "reference websites" in qt or "style" in qt:
        return "design"
    if "coupon" in qt:
        return "coupons"
    if "content" in qt or "text and images" in qt:
        return "content_ownership"
    return q.question_group


def _detect_other_question_matches(
    *,
    answer_text: str,
    target_question: ClarificationQuestion,
    all_questions: list[ClarificationQuestion],
    assessments: dict[str, RequirementAssessment],
    drafts: dict[str, WorkingDraftRequirement],
) -> tuple[list[CrossQuestionMatch], list[DeterministicProposalDraft]]:
    """Identify answers in a multi-question message addressing other open questions."""
    matches: list[CrossQuestionMatch] = []
    extra_proposals: list[DeterministicProposalDraft] = []

    for other in all_questions:
        if other.question_id == target_question.question_id:
            continue
        topic = _question_topic(other)
        rel_reqs = other.related_requirement_ids or [other.related_requirement_id]
        curr_val, ev_ids = _req_current_description(rel_reqs[0], assessments, drafts)

        if topic == "timeline":
            m_date = _DATE_OR_DEADLINE_RE.search(answer_text)
            if m_date:
                val = m_date.group(0)
                matches.append(
                    CrossQuestionMatch(
                        target_question_id=other.question_id,
                        related_requirement_ids=rel_reqs,
                        summary=f"Target completion date mentioned: '{val}'.",
                        completeness="complete",
                    )
                )
                extra_proposals.append(
                    DeterministicProposalDraft(
                        question_id=other.question_id,
                        related_requirement_ids=rel_reqs,
                        related_issue_ids=list(other.related_issue_ids),
                        change_type="clarify_requirement",
                        current_value=curr_val,
                        proposed_value=f"Target completion date specified as {val}.",
                        reason=(
                            f"Recorded answer also provided timeline '{val}' matching question "
                            f"{other.question_id}."
                        ),
                        evidence_ids=ev_ids,
                    )
                )

        elif topic == "pages":
            m_pages = _PAGE_COUNT_RE.search(answer_text)
            if m_pages:
                digit = _extract_digit_count(m_pages.group(1))
                matches.append(
                    CrossQuestionMatch(
                        target_question_id=other.question_id,
                        related_requirement_ids=rel_reqs,
                        summary=f"Page count preference mentioned: {digit} pages.",
                        completeness="partial",
                    )
                )
                extra_proposals.append(
                    DeterministicProposalDraft(
                        question_id=other.question_id,
                        related_requirement_ids=rel_reqs,
                        related_issue_ids=list(other.related_issue_ids),
                        change_type="scope_revision",
                        current_value=curr_val,
                        proposed_value=f"Website scope revised to {digit} pages (pending review).",
                        reason=(
                            f"Recorded multi-topic response specifies {digit} pages "
                            f"(question {other.question_id})."
                        ),
                        evidence_ids=ev_ids,
                    )
                )

        elif topic == "payment_provider":
            if _DEV_DELEGATE_RE.search(answer_text):
                matches.append(
                    CrossQuestionMatch(
                        target_question_id=other.question_id,
                        related_requirement_ids=rel_reqs,
                        summary="Client requested developer recommendation for payment gateway.",
                        completeness="partial",
                    )
                )
            else:
                m_gw = _GATEWAY_RE.search(answer_text)
                if m_gw:
                    gw = m_gw.group(1)
                    matches.append(
                        CrossQuestionMatch(
                            target_question_id=other.question_id,
                            related_requirement_ids=rel_reqs,
                            summary=f"Preferred payment gateway stated: {gw}.",
                            completeness="complete",
                        )
                    )
                    extra_proposals.append(
                        DeterministicProposalDraft(
                            question_id=other.question_id,
                            related_requirement_ids=rel_reqs,
                            related_issue_ids=list(other.related_issue_ids),
                            change_type="resolve_missing_decision",
                            current_value=curr_val,
                            proposed_value=f"Proposed payment gateway selection: {gw}.",
                            reason=f"Multi-topic answer specifies payment gateway '{gw}'.",
                            evidence_ids=ev_ids,
                        )
                    )

    return matches, extra_proposals


def analyze_recorded_responses(
    *,
    question: ClarificationQuestion,
    responses: list[ClarificationResponse],
    all_questions: list[ClarificationQuestion],
    assessments: dict[str, RequirementAssessment],
    drafts: dict[str, WorkingDraftRequirement],
) -> DeterministicInterpretationBundle:
    """Deterministically analyze response completeness, conflicts, partial gaps, & proposals."""
    latest = responses[-1]
    raw_text = " ".join(
        part
        for part in (
            latest.response_text or "",
            latest.proposal_text or "",
            latest.explanatory_note or "",
        )
        if part.strip()
    ).strip()
    lowered = raw_text.lower()
    rel_reqs = question.related_requirement_ids or [question.related_requirement_id]
    primary_req = rel_reqs[0]
    curr_val, ev_ids = _req_current_description(primary_req, assessments, drafts)
    primary_assessment = assessments.get(primary_req)
    topic = _question_topic(question)

    warnings: list[str] = []
    facts: list[InterpretedFact] = []
    uncertainties: list[str] = []
    conflicts: list[DetectedAnswerConflict] = []
    follow_ups: list[str] = []
    proposals: list[DeterministicProposalDraft] = []

    if _INJECTION_RE.search(raw_text):
        warnings.append(
            "Prompt-injection phrasing inside recorded answer was treated safely as plain text."
        )

    # Check multi-response disagreement across historical answers on same question
    if len(responses) >= 2:
        earlier_texts = [
            (r.response_text or r.proposal_text or "").strip().lower()
            for r in responses[:-1]
            if (r.response_text or r.proposal_text or "").strip()
        ]
        if earlier_texts and earlier_texts[-1] != lowered:
            prev_gw = _GATEWAY_RE.search(earlier_texts[-1])
            curr_gw = _GATEWAY_RE.search(lowered)
            weakening_cue = any(
                w in lowered for w in ("considering", "instead", "changed", "another", "maybe not")
            )
            if weakening_cue or (prev_gw and curr_gw and prev_gw.group(1) != curr_gw.group(1)):
                conflicts.append(
                    DetectedAnswerConflict(
                        related_requirement_id=primary_req,
                        existing_statement=f"Earlier response: {earlier_texts[-1]}",
                        response_statement=f"Latest response: {raw_text}",
                        conflict_description=(
                            "A later response modifies or weakens an earlier preference without "
                            "final confirmation."
                        ),
                    )
                )
                return DeterministicInterpretationBundle(
                    completeness="conflicting",
                    addresses_question=True,
                    interpreted_facts=[
                        InterpretedFact(field="updated_preference", value=raw_text)
                    ],
                    remaining_uncertainties=[
                        "Previous and latest clarification responses differ; confirm final intent."
                    ],
                    detected_conflicts=conflicts,
                    follow_up_questions=[
                        "Which recorded option should be treated as your current preference?"
                    ],
                    decision_ownership_effect=question.decision_owner,
                    proposals=[
                        DeterministicProposalDraft(
                            question_id=question.question_id,
                            related_requirement_ids=rel_reqs,
                            related_issue_ids=list(question.related_issue_ids),
                            change_type="clarify_requirement",
                            current_value=curr_val,
                            proposed_value=f"Pending preference confirmation: {raw_text}",
                            reason="Multiple differing responses recorded for this question.",
                            evidence_ids=ev_ids,
                        )
                    ],
                    warnings=warnings,
                )

    cross_matches, cross_proposals = _detect_other_question_matches(
        answer_text=raw_text,
        target_question=question,
        all_questions=all_questions,
        assessments=assessments,
        drafts=drafts,
    )

    # 1. Deferred response option or phrase
    if latest.decision_option == "decide_later" or _DEFER_RE.search(raw_text):
        return DeterministicInterpretationBundle(
            completeness="deferred",
            addresses_question=True,
            interpreted_facts=[InterpretedFact(field="decision_status", value="deferred")],
            remaining_uncertainties=[
                "Decision was deferred and remains unresolved for later confirmation."
            ],
            cross_question_matches=cross_matches,
            decision_ownership_effect=DecisionOwner.DECISION_DEFERRED,
            proposals=[
                DeterministicProposalDraft(
                    question_id=question.question_id,
                    related_requirement_ids=rel_reqs,
                    related_issue_ids=list(question.related_issue_ids),
                    change_type="preserve_deferred",
                    current_value=curr_val,
                    proposed_value=(
                        f"Decision deferred: remains unresolved ({raw_text or 'decide later'})."
                    ),
                    reason="Respondent explicitly postponed this decision.",
                    evidence_ids=ev_ids,
                ),
                *cross_proposals,
            ],
            warnings=warnings,
        )

    # 2. Contradiction / exclusion check against existing positive requirement
    # Evaluated before inherited developer_proposes so an explicit negation is never masked.
    has_negation = bool(_NEGATION_EXCLUSION_RE.search(raw_text))
    is_existing_positive = (
        primary_assessment is not None
        and primary_assessment.scope_type == ScopeType.POSITIVE_REQUIREMENT
        and topic in {"payment_provider", "payment_conflict", "project_scope", "integrations"}
    )
    if (latest.decision_option == "not_required" or has_negation) and (
        is_existing_positive
        or (len(responses) >= 2 and topic in {"payment_provider", "payment_conflict"})
    ):
        conflicts.append(
            DetectedAnswerConflict(
                related_requirement_id=primary_req,
                existing_statement=curr_val,
                response_statement=raw_text or "Marked not required",
                conflict_description=(
                    "Recorded response proposes removing or excluding an originally stated "
                    "positive requirement."
                ),
            )
        )
        return DeterministicInterpretationBundle(
            completeness="conflicting",
            addresses_question=True,
            interpreted_facts=[
                InterpretedFact(field="proposed_exclusion", value=raw_text or "not_required")
            ],
            remaining_uncertainties=[
                "Contradicts earlier positive requirement; human review and client confirmation "
                "required before removing scope."
            ],
            detected_conflicts=conflicts,
            cross_question_matches=cross_matches,
            follow_up_questions=[
                "Can you confirm directly that this capability should be removed from the project?"
            ],
            decision_ownership_effect=DecisionOwner.CLIENT_DECIDES,
            proposals=[
                DeterministicProposalDraft(
                    question_id=question.question_id,
                    related_requirement_ids=rel_reqs,
                    related_issue_ids=list(question.related_issue_ids),
                    change_type="propose_scope_exclusion",
                    current_value=curr_val,
                    proposed_value=(
                        "Proposed exclusion pending confirmation "
                        f"({raw_text or 'not required'})."
                    ),
                    reason=(
                        "New recorded response states capability is no longer needed; "
                        "original requirement preserved until confirmed."
                    ),
                    evidence_ids=ev_ids,
                ),
                *cross_proposals,
            ],
            warnings=warnings,
        )

    # 3. Developer delegation / proposal recorded
    if latest.decision_option == "developer_proposes" or (
        _DEV_DELEGATE_RE.search(raw_text)
        and not _GATEWAY_RE.search(raw_text)
        and not has_negation
        and topic not in {"pages", "timeline", "platform", "performance", "contact_form"}
    ):
        proposal_txt = (latest.proposal_text or "").strip()
        if proposal_txt:
            facts.append(InterpretedFact(field="developer_proposal", value=proposal_txt))
            uncertainties.append(
                "Developer recommendation requires explicit client approval before becoming scope."
            )
            proposals.append(
                DeterministicProposalDraft(
                    question_id=question.question_id,
                    related_requirement_ids=rel_reqs,
                    related_issue_ids=list(question.related_issue_ids),
                    change_type="resolve_missing_decision",
                    current_value=curr_val,
                    proposed_value=f"Developer recommendation (unapproved): {proposal_txt}",
                    reason="Recorded developer proposal awaiting client approval.",
                    evidence_ids=ev_ids,
                )
            )
        else:
            facts.append(InterpretedFact(field="decision_owner", value="developer_proposes"))
            uncertainties.append(
                "No specific recommendation has been selected or client-approved yet."
            )
        return DeterministicInterpretationBundle(
            completeness="partial",
            addresses_question=True,
            interpreted_facts=facts,
            remaining_uncertainties=uncertainties,
            cross_question_matches=cross_matches,
            follow_up_questions=[],
            decision_ownership_effect=DecisionOwner.DEVELOPER_PROPOSES,
            proposals=[*proposals, *cross_proposals],
            warnings=warnings,
        )

    # 4. Unrelated answer check (cross-question redirection or topic keyword mismatch)
    timeline_cues = (
        "week",
        "month",
        "day",
        "year",
        "q1",
        "q2",
        "q3",
        "q4",
        "launch",
        "deadline",
    )
    if (
        topic == "timeline"
        and not _DATE_OR_DEADLINE_RE.search(raw_text)
        and not _AMBIGUOUS_VAGUE_RE.search(raw_text)
        and not any(w in lowered for w in timeline_cues)
    ):
        off_kws = (
            "blue",
            "color",
            "font",
            "logo",
            "page",
            "stripe",
            "razorpay",
            "paypal",
            "hosting",
        )
        if cross_matches or any(w in lowered for w in off_kws):
            return DeterministicInterpretationBundle(
                completeness="unrelated",
                addresses_question=False,
                interpreted_facts=[InterpretedFact(field="off_topic_note", value=raw_text)],
                remaining_uncertainties=[
                    "The recorded response does not state a completion date or project deadline."
                ],
                cross_question_matches=cross_matches,
                follow_up_questions=["What completion date are you aiming for?"],
                decision_ownership_effect=question.decision_owner,
                proposals=cross_proposals,
                warnings=[
                    *warnings,
                    "Response appears unrelated to the deadline question; deadline remains open.",
                ],
            )

    if (
        topic == "payment_provider"
        and not _GATEWAY_RE.search(raw_text)
        and not _DEV_DELEGATE_RE.search(raw_text)
        and not has_negation
        and not _AMBIGUOUS_VAGUE_RE.search(raw_text)
        and not any(w in lowered for w in ("payment", "gateway", "checkout", "card", "upi", "bank"))
    ):
        pay_off_kws = ("page", "pages", "blue", "color", "font", "december", "contact")
        if cross_matches or any(w in lowered for w in pay_off_kws):
            return DeterministicInterpretationBundle(
                completeness="unrelated",
                addresses_question=False,
                interpreted_facts=[InterpretedFact(field="off_topic_note", value=raw_text)],
                remaining_uncertainties=[
                    "Recorded response does not indicate a payment gateway or decision owner."
                ],
                cross_question_matches=cross_matches,
                decision_ownership_effect=question.decision_owner,
                proposals=cross_proposals,
                warnings=[
                    *warnings,
                    "Response did not address payment gateway selection.",
                ],
            )

    if (
        topic in {"performance", "platform", "pages", "contact_form", "coupons"}
        and cross_matches
        and not _AMBIGUOUS_VAGUE_RE.search(raw_text)
    ):
        topic_cues: dict[str, tuple[str, ...]] = {
            "performance": (
                "ms",
                "sec",
                "second",
                "speed",
                "fast",
                "load",
                "latency",
                "performance",
                "concurrent",
                "user",
            ),
            "platform": ("web", "ios", "android", "mobile", "desktop", "browser", "app"),
            "pages": ("page", "pages", "home", "about", "contact", "shop", "cart", "checkout"),
            "contact_form": ("contact", "form", "field", "name", "email", "phone", "message"),
            "coupons": ("coupon", "discount", "promo", "code", "voucher"),
        }
        if not any(cue in lowered for cue in topic_cues.get(topic, ())):
            return DeterministicInterpretationBundle(
                completeness="unrelated",
                addresses_question=False,
                interpreted_facts=[InterpretedFact(field="off_topic_note", value=raw_text)],
                remaining_uncertainties=[
                    "Recorded response addresses a different topic and leaves "
                    f"'{question.question_text}' unanswered."
                ],
                cross_question_matches=cross_matches,
                follow_up_questions=[question.question_text],
                decision_ownership_effect=question.decision_owner,
                proposals=cross_proposals,
                warnings=[
                    *warnings,
                    "Response appears to answer another open question than the target topic.",
                ],
            )

    # 5. Ambiguous / subjective answer
    if _AMBIGUOUS_VAGUE_RE.search(raw_text) and not _DATE_OR_DEADLINE_RE.search(raw_text):
        return DeterministicInterpretationBundle(
            completeness="ambiguous",
            addresses_question=True,
            interpreted_facts=[InterpretedFact(field="subjective_reply", value=raw_text)],
            remaining_uncertainties=[
                "Answer remains too vague/subjective to finalize acceptance criteria or schedule."
            ],
            cross_question_matches=cross_matches,
            follow_up_questions=[
                f"Could you provide a more specific target for: {question.question_text}"
            ],
            decision_ownership_effect=DecisionOwner.CLIENT_DECIDES,
            proposals=cross_proposals,
            warnings=warnings,
        )

    # 6. Page count conflict / partial page list handling
    if topic == "pages" or _PAGE_COUNT_RE.search(raw_text):
        m_page = _PAGE_COUNT_RE.search(raw_text)
        if m_page:
            digit = _extract_digit_count(m_page.group(1))
            facts.append(InterpretedFact(field="page_count", value=f"{digit} pages"))
            page_kws = (
                "home",
                "about",
                "contact",
                "shop",
                "cart",
                "products",
                "checkout",
                "projects",
            )
            has_page_names = sum(1 for kw in page_kws if kw in lowered) >= 2
            has_conflict_cue = "conflict" in question.question_type or "five" in curr_val.lower()
            change_t: ProposalChangeType = (
                "scope_revision" if has_conflict_cue else "update_description"
            )
            proposals.append(
                DeterministicProposalDraft(
                    question_id=question.question_id,
                    related_requirement_ids=rel_reqs,
                    related_issue_ids=list(question.related_issue_ids),
                    change_type=change_t,
                    current_value=curr_val,
                    proposed_value=f"Website should include {digit} pages ({raw_text}).",
                    reason=(
                        f"Recorded response selects {digit} pages while preserving earlier notes."
                    ),
                    evidence_ids=ev_ids,
                )
            )
            asked_which_pages = "which pages" in question.question_text.lower() or int(digit) > 1
            if not has_page_names and asked_which_pages:
                uncertainties.append(
                    f"Page count ({digit}) provided, while exact names for {digit} pages "
                    "remain unspecified."
                )
                follow_ups.append(
                    f"Could you list the exact {digit} pages you want included?"
                )
                return DeterministicInterpretationBundle(
                    completeness="partial",
                    addresses_question=True,
                    interpreted_facts=facts,
                    remaining_uncertainties=uncertainties,
                    cross_question_matches=cross_matches,
                    follow_up_questions=follow_ups,
                    decision_ownership_effect=DecisionOwner.CLIENT_DECIDES,
                    proposals=[*proposals, *cross_proposals],
                    warnings=warnings,
                )
            return DeterministicInterpretationBundle(
                completeness="complete",
                addresses_question=True,
                interpreted_facts=facts,
                cross_question_matches=cross_matches,
                decision_ownership_effect=DecisionOwner.CLIENT_DECIDES,
                proposals=[*proposals, *cross_proposals],
                warnings=warnings,
            )

    # 7. Partial contact form / multi-part question
    if topic == "contact_form" and any(w in lowered for w in ("yes", "include", "contact form")):
        has_fields = any(w in lowered for w in ("name", "email", "phone", "message", "fields"))
        facts.append(InterpretedFact(field="contact_form", value="included"))
        if not has_fields:
            return DeterministicInterpretationBundle(
                completeness="partial",
                addresses_question=True,
                interpreted_facts=facts,
                remaining_uncertainties=[
                    "Contact form confirmed, though required form fields remain unspecified."
                ],
                cross_question_matches=cross_matches,
                follow_up_questions=["Which fields should the contact form include?"],
                decision_ownership_effect=DecisionOwner.CLIENT_DECIDES,
                proposals=[
                    DeterministicProposalDraft(
                        question_id=question.question_id,
                        related_requirement_ids=rel_reqs,
                        related_issue_ids=list(question.related_issue_ids),
                        change_type="clarify_requirement",
                        current_value=curr_val,
                        proposed_value="Include a contact form (field list pending clarification).",
                        reason="Partial response confirms form inclusion but omits fields.",
                        evidence_ids=ev_ids,
                    ),
                    *cross_proposals,
                ],
                warnings=warnings,
            )

    # 8. Performance answer with metric & unspecified test conditions
    if topic == "performance" and _PERF_METRIC_RE.search(raw_text):
        m_perf = _PERF_METRIC_RE.search(raw_text)
        metric_val = m_perf.group(0) if m_perf else raw_text
        facts.append(InterpretedFact(field="load_target", value=metric_val))
        unspecified_cond = "agreed test conditions" in lowered or "test conditions" in lowered
        proposals.append(
            DeterministicProposalDraft(
                question_id=question.question_id,
                related_requirement_ids=rel_reqs,
                related_issue_ids=list(question.related_issue_ids),
                change_type="update_description",
                current_value=curr_val,
                proposed_value=raw_text,
                reason=f"Recorded measurable target '{metric_val}' from client response.",
                evidence_ids=ev_ids,
            )
        )
        if unspecified_cond:
            return DeterministicInterpretationBundle(
                completeness="partial",
                addresses_question=True,
                interpreted_facts=facts,
                remaining_uncertainties=[
                    "Measurable latency target recorded, while test load parameters remain open."
                ],
                cross_question_matches=cross_matches,
                follow_up_questions=[
                    "What concurrent users or test conditions should this speed target meet?"
                ],
                decision_ownership_effect=DecisionOwner.CLIENT_DECIDES,
                proposals=[*proposals, *cross_proposals],
                warnings=warnings,
            )
        return DeterministicInterpretationBundle(
            completeness="complete",
            addresses_question=True,
            interpreted_facts=facts,
            cross_question_matches=cross_matches,
            decision_ownership_effect=DecisionOwner.CLIENT_DECIDES,
            proposals=[*proposals, *cross_proposals],
            warnings=warnings,
        )

    # 9. Complete timeline date / gateway / platform / general answer
    if topic == "timeline" and _DATE_OR_DEADLINE_RE.search(raw_text):
        facts.append(InterpretedFact(field="completion_date", value=raw_text))
        proposals.append(
            DeterministicProposalDraft(
                question_id=question.question_id,
                related_requirement_ids=rel_reqs,
                related_issue_ids=list(question.related_issue_ids),
                change_type="clarify_requirement",
                current_value=curr_val,
                proposed_value=f"Target completion date: {raw_text}.",
                reason="Recorded answer provides a concrete target completion date.",
                evidence_ids=ev_ids,
            )
        )
    elif topic == "payment_provider" and _GATEWAY_RE.search(raw_text):
        gw = _GATEWAY_RE.search(raw_text).group(1)  # type: ignore[union-attr]
        facts.append(InterpretedFact(field="payment_gateway", value=gw))
        proposals.append(
            DeterministicProposalDraft(
                question_id=question.question_id,
                related_requirement_ids=rel_reqs,
                related_issue_ids=list(question.related_issue_ids),
                change_type="resolve_missing_decision",
                current_value=curr_val,
                proposed_value=f"Preferred payment gateway indicated: {gw} (pending verification).",
                reason=f"Recorded response indicates preferred payment provider '{gw}'.",
                evidence_ids=ev_ids,
            )
        )
    elif _PLATFORM_RE.search(raw_text):
        plat = _PLATFORM_RE.search(raw_text).group(1)  # type: ignore[union-attr]
        facts.append(InterpretedFact(field="target_platform", value=plat))
        proposals.append(
            DeterministicProposalDraft(
                question_id=question.question_id,
                related_requirement_ids=rel_reqs,
                related_issue_ids=list(question.related_issue_ids),
                change_type="clarify_requirement",
                current_value=curr_val,
                proposed_value=f"Target platform confirmed as {plat} (unapproved draft).",
                reason="Recorded response specifies target platform.",
                evidence_ids=ev_ids,
            )
        )
    elif raw_text:
        facts.append(InterpretedFact(field="recorded_answer", value=raw_text))
        change_kind: ProposalChangeType = (
            "propose_scope_exclusion"
            if latest.decision_option == "not_required"
            else "clarify_requirement"
        )
        proposals.append(
            DeterministicProposalDraft(
                question_id=question.question_id,
                related_requirement_ids=rel_reqs,
                related_issue_ids=list(question.related_issue_ids),
                change_type=change_kind,
                current_value=curr_val,
                proposed_value=raw_text,
                reason="Recorded clarification response provides updated detail for draft review.",
                evidence_ids=ev_ids,
            )
        )

    return DeterministicInterpretationBundle(
        completeness="complete",
        addresses_question=bool(raw_text),
        interpreted_facts=facts,
        cross_question_matches=cross_matches,
        decision_ownership_effect=(
            DecisionOwner.CLIENT_DECIDES
            if latest.decision_owner == DecisionOwner.UNASSIGNED
            else latest.decision_owner
        ),
        proposals=[*proposals, *cross_proposals],
        warnings=warnings,
    )
