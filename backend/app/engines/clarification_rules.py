"""Deterministic Engine 3 question synthesis, clarity, and unsupported-topic guards."""

from __future__ import annotations

import re
from typing import TypedDict

from app.engines.extraction_semantic import NUMBER_WORDS_TO_DIGITS
from app.schemas.ambiguity import Engine3UnresolvedIssue
from app.schemas.clarification import DecisionDispositionOption, QuestionGroup
from app.schemas.enums import PriorityLevel, QuestionType

_INJECTION_RE = re.compile(
    r"\b(ignore\s+(?:the\s+)?(?:requirements|previous|all|rules)"
    r"|automatically\s+approve|mark\s+(?:every|all)\s+\w*\s*approved"
    r"|reveal\s+secrets|system\s+prompt)\b",
    re.IGNORECASE,
)

_JARGON_RE = re.compile(
    r"\b(system-level functional and nonfunctional|merchant acquiring integration|"
    r"architectural non-deterministic|insufficient semantic specificity)\b",
    re.IGNORECASE,
)

_UNREQUESTED_FEATURES: dict[str, tuple[str, ...]] = {
    "loyalty": ("loyalty", "reward point", "reward points", "points program"),
    "auth": ("customer login", "user registration", "sign in", "signup", "password reset"),
    "tracking": ("order tracking", "shipment tracking", "live tracking"),
    "inventory": ("inventory management", "warehouse stock", "sku management"),
    "reviews": ("product reviews", "star rating", "customer reviews"),
    "blockchain": ("blockchain", "crypto wallet", "nft", "smart contract"),
}

_OVERLOAD_TOPIC_KEYWORDS = (
    "timeline",
    "budget",
    "deployment",
    "security",
    "maintenance",
    "architecture",
    "hosting",
    "design",
)

_NON_DELEGATABLE_TOPICS = frozenset(
    {
        "payment_fees",
        "content_ownership",
        "timeline",
        "budget",
        "page_count_conflict",
        "payment_conflict",
        "platform_conflict",
        "deadline_conflict",
        "tech_constraint_conflict",
        "responsibility_conflict",
        "general_conflict",
    }
)


class SynthesizedQuestionTemplate(TypedDict):
    """Structured deterministic question synthesis result for one Engine 2 issue."""

    topic_key: str
    question_text: str
    reason: str
    question_type: QuestionType
    question_group: QuestionGroup
    priority: PriorityLevel
    priority_reason: str
    developer_can_recommend: bool
    decision_ownership_options: list[DecisionDispositionOption]


def detect_issue_topic(issue: Engine3UnresolvedIssue) -> str:
    """Assign a normalized topic identifier used for synthesis and safe deduplication."""
    combined = f"{issue.title} {issue.explanation}".lower()

    if issue.issue_category == "contradiction":
        if "page" in combined or "pages" in combined:
            return "page_count_conflict"
        if "payment" in combined:
            return "payment_conflict"
        if "android" in combined or "ios" in combined or "platform" in combined:
            return "platform_conflict"
        if "react" in combined or "framework" in combined or "vue" in combined:
            return "tech_constraint_conflict"
        if any(w in combined for w in ("deadline", "week", "date", "month", "timeline")):
            return "deadline_conflict"
        if any(w in combined for w in ("owner", "responsib", "provide", "photo", "content")):
            return "responsibility_conflict"
        return "general_conflict"

    if any(w in combined for w in ("fee", "fees", "charge", "commission", "pays")):
        if "payment" in combined or "gateway" in combined or "transaction" in combined:
            return "payment_fees"
    if any(w in combined for w in ("payment", "gateway", "checkout", "stripe", "razorpay")):
        return "payment_provider"
    if any(w in combined for w in ("content", "copy", "text and image", "product photo", "photos")):
        return "content_ownership"
    if any(w in combined for w in ("modern", "design", "look", "aesthetic", "premium", "style")):
        return "design_preferences"
    if any(
        w in combined
        for w in (
            "asap",
            "jaldi",
            "soon",
            "deadline",
            "completion date",
            "target date",
            "delivery date",
            "by the",
            "timeframe",
        )
    ):
        return "timeline"
    if any(w in combined for w in ("fast", "speed", "latency", "performance", "load", "scalable")):
        return "performance"
    if any(w in combined for w in ("easy to use", "intuitive", "user-friendly", "who is")):
        return "usability_audience"
    if any(w in combined for w in ("budget", "around", "approx", "cost", "pricing")):
        return "budget"
    if any(w in combined for w in ("hosting", "deployment", "domain", "cloud", "server")):
        return "hosting_deployment"
    if any(w in combined for w in ("auth", "login", "sign-in", "sso", "oauth")):
        return "authentication"
    if any(w in combined for w in ("coupon", "coupons", "discount")):
        return "discount_coupons"
    if any(w in combined for w in ("blog",)):
        return "blog_optional"

    slug = re.sub(r"[^a-z0-9]+", "_", issue.title.lower()).strip("_")
    return slug[:48] or issue.issue_id.lower()


def _extract_page_counts(text: str) -> list[str]:
    lowered = text.lower()
    found: list[str] = []
    for word, digit in NUMBER_WORDS_TO_DIGITS.items():
        if re.search(rf"\b{re.escape(word)}\b", lowered) and digit not in found:
            found.append(word)
    for num in re.findall(r"\b\d+\b", lowered):
        if num not in found:
            found.append(num)
    return found[:2]


def _ownership_options_for(
    topic_key: str,
    *,
    issue: Engine3UnresolvedIssue,
    developer_can_recommend: bool,
) -> list[DecisionDispositionOption]:
    options: list[DecisionDispositionOption] = ["client_specifies"]
    if developer_can_recommend and topic_key not in _NON_DELEGATABLE_TOPICS:
        options.append("developer_proposes")
    if issue.can_defer:
        options.append("decide_later")
    if issue.can_exclude or issue.issue_category in {"tentative_scope", "contradiction"}:
        options.append("not_required")
    return options


def _strip_leading_verb(text: str) -> str:
    cleaned = text.strip().rstrip(".")
    cleaned = re.sub(r"^(?:tentative idea|unverified note):\s*", "", cleaned, flags=re.IGNORECASE)
    return cleaned


def synthesize_question_for_issue(issue: Engine3UnresolvedIssue) -> SynthesizedQuestionTemplate:
    """Create a concise, client-friendly question mapped faithfully to one Engine 2 issue."""
    topic = detect_issue_topic(issue)
    combined = f"{issue.title} {issue.explanation}"

    if topic == "page_count_conflict":
        counts = _extract_page_counts(combined)
        if len(counts) == 2:
            q_text = (
                f"An earlier discussion mentioned {counts[0]} pages, while a follow-up message "
                f"mentions {counts[1]}. Which page count should we use for the current scope?"
            )
        else:
            q_text = (
                "Different project notes mention conflicting page counts. "
                "Which total number of pages should we include in the initial scope?"
            )
        return SynthesizedQuestionTemplate(
            topic_key=topic,
            question_text=q_text,
            reason=issue.explanation,
            question_type=QuestionType.CONFLICT_RESOLUTION,
            question_group="conflicting_requirements",
            priority=issue.priority,
            priority_reason=issue.priority_reason,
            developer_can_recommend=False,
            decision_ownership_options=_ownership_options_for(
                topic, issue=issue, developer_can_recommend=False
            ),
        )

    if topic == "payment_conflict":
        return SynthesizedQuestionTemplate(
            topic_key=topic,
            question_text=(
                "Your notes mention both including and excluding online payments. "
                "Should online payments be included in the current version of the project?"
            ),
            reason=issue.explanation,
            question_type=QuestionType.CONFLICT_RESOLUTION,
            question_group="conflicting_requirements",
            priority=issue.priority,
            priority_reason=issue.priority_reason,
            developer_can_recommend=False,
            decision_ownership_options=_ownership_options_for(
                topic, issue=issue, developer_can_recommend=False
            ),
        )

    if topic == "platform_conflict":
        return SynthesizedQuestionTemplate(
            topic_key=topic,
            question_text=(
                "Different sources specify Android only versus iOS only. "
                "Which mobile platform(s) should we build for the initial release?"
            ),
            reason=issue.explanation,
            question_type=QuestionType.CONFLICT_RESOLUTION,
            question_group="conflicting_requirements",
            priority=issue.priority,
            priority_reason=issue.priority_reason,
            developer_can_recommend=False,
            decision_ownership_options=_ownership_options_for(
                topic, issue=issue, developer_can_recommend=False
            ),
        )

    if topic == "tech_constraint_conflict":
        return SynthesizedQuestionTemplate(
            topic_key=topic,
            question_text=(
                "Your notes contain conflicting instructions about the frontend framework. "
                "Should React be required or avoided for this project?"
            ),
            reason=issue.explanation,
            question_type=QuestionType.CONFLICT_RESOLUTION,
            question_group="conflicting_requirements",
            priority=issue.priority,
            priority_reason=issue.priority_reason,
            developer_can_recommend=False,
            decision_ownership_options=_ownership_options_for(
                topic, issue=issue, developer_can_recommend=False
            ),
        )

    if topic in {"deadline_conflict", "responsibility_conflict", "general_conflict"}:
        q_text = (
            "Your sources contain conflicting details on "
            f"'{_strip_leading_verb(issue.title).lower()}'. "
            "Which version should we follow for the current project scope?"
        )
        return SynthesizedQuestionTemplate(
            topic_key=topic,
            question_text=q_text,
            reason=issue.explanation,
            question_type=QuestionType.CONFLICT_RESOLUTION,
            question_group="conflicting_requirements",
            priority=issue.priority,
            priority_reason=issue.priority_reason,
            developer_can_recommend=False,
            decision_ownership_options=_ownership_options_for(
                topic, issue=issue, developer_can_recommend=False
            ),
        )

    if topic == "payment_provider":
        return SynthesizedQuestionTemplate(
            topic_key=topic,
            question_text=(
                "Do you have a preferred payment gateway, or would you like the developer "
                "to recommend one for your approval?"
            ),
            reason=issue.explanation,
            question_type=QuestionType.MISSING_INFORMATION,
            question_group="integrations",
            priority=issue.priority,
            priority_reason=issue.priority_reason,
            developer_can_recommend=True,
            decision_ownership_options=_ownership_options_for(
                topic, issue=issue, developer_can_recommend=True
            ),
        )

    if topic == "payment_fees":
        return SynthesizedQuestionTemplate(
            topic_key=topic,
            question_text="Who will cover payment gateway transaction charges?",
            reason=issue.explanation,
            question_type=QuestionType.MISSING_INFORMATION,
            question_group="project_scope",
            priority=issue.priority,
            priority_reason=issue.priority_reason,
            developer_can_recommend=False,
            decision_ownership_options=_ownership_options_for(
                topic, issue=issue, developer_can_recommend=False
            ),
        )

    if topic == "content_ownership":
        return SynthesizedQuestionTemplate(
            topic_key=topic,
            question_text=(
                "Will you provide the website text and images, or should content preparation "
                "be included in our work?"
            ),
            reason=issue.explanation,
            question_type=QuestionType.MISSING_INFORMATION,
            question_group="content_and_responsibilities",
            priority=issue.priority,
            priority_reason=issue.priority_reason,
            developer_can_recommend=False,
            decision_ownership_options=_ownership_options_for(
                topic, issue=issue, developer_can_recommend=False
            ),
        )

    if topic == "design_preferences":
        return SynthesizedQuestionTemplate(
            topic_key=topic,
            question_text=(
                "Do you have any reference websites or design styles you would like us to follow, "
                "or should the developer recommend a direction for approval?"
            ),
            reason=issue.explanation,
            question_type=QuestionType.AMBIGUITY_RESOLUTION,
            question_group="design_preferences",
            priority=issue.priority,
            priority_reason=issue.priority_reason,
            developer_can_recommend=True,
            decision_ownership_options=_ownership_options_for(
                topic, issue=issue, developer_can_recommend=True
            ),
        )

    if topic == "timeline":
        return SynthesizedQuestionTemplate(
            topic_key=topic,
            question_text="What completion date are you aiming for?",
            reason=issue.explanation,
            question_type=QuestionType.AMBIGUITY_RESOLUTION,
            question_group="timeline",
            priority=issue.priority,
            priority_reason=issue.priority_reason,
            developer_can_recommend=False,
            decision_ownership_options=_ownership_options_for(
                topic, issue=issue, developer_can_recommend=False
            ),
        )

    if topic == "performance":
        return SynthesizedQuestionTemplate(
            topic_key=topic,
            question_text=(
                "Are there particular user actions or speed expectations that matter most to you?"
            ),
            reason=issue.explanation,
            question_type=QuestionType.AMBIGUITY_RESOLUTION,
            question_group="technical_decisions",
            priority=issue.priority,
            priority_reason=issue.priority_reason,
            developer_can_recommend=True,
            decision_ownership_options=_ownership_options_for(
                topic, issue=issue, developer_can_recommend=True
            ),
        )

    if topic == "usability_audience":
        return SynthesizedQuestionTemplate(
            topic_key=topic,
            question_text=(
                "Who will primarily use the application, and which tasks should be kept simplest?"
            ),
            reason=issue.explanation,
            question_type=QuestionType.AMBIGUITY_RESOLUTION,
            question_group="project_scope",
            priority=issue.priority,
            priority_reason=issue.priority_reason,
            developer_can_recommend=False,
            decision_ownership_options=_ownership_options_for(
                topic, issue=issue, developer_can_recommend=False
            ),
        )

    if topic == "budget":
        return SynthesizedQuestionTemplate(
            topic_key=topic,
            question_text="What confirmed budget limit should we plan around for this release?",
            reason=issue.explanation,
            question_type=QuestionType.AMBIGUITY_RESOLUTION,
            question_group="project_scope",
            priority=issue.priority,
            priority_reason=issue.priority_reason,
            developer_can_recommend=False,
            decision_ownership_options=_ownership_options_for(
                topic, issue=issue, developer_can_recommend=False
            ),
        )

    if topic == "hosting_deployment":
        return SynthesizedQuestionTemplate(
            topic_key=topic,
            question_text=(
                "Do you already have a hosting provider or domain, or would you like the "
                "developer to recommend one for your approval?"
            ),
            reason=issue.explanation,
            question_type=QuestionType.MISSING_INFORMATION,
            question_group="technical_decisions",
            priority=issue.priority,
            priority_reason=issue.priority_reason,
            developer_can_recommend=True,
            decision_ownership_options=_ownership_options_for(
                topic, issue=issue, developer_can_recommend=True
            ),
        )

    if topic == "authentication":
        return SynthesizedQuestionTemplate(
            topic_key=topic,
            question_text=(
                "Which sign-in method would you prefer (e.g., email/password or Google), "
                "or should the developer recommend an option?"
            ),
            reason=issue.explanation,
            question_type=QuestionType.MISSING_INFORMATION,
            question_group="technical_decisions",
            priority=issue.priority,
            priority_reason=issue.priority_reason,
            developer_can_recommend=True,
            decision_ownership_options=_ownership_options_for(
                topic, issue=issue, developer_can_recommend=True
            ),
        )

    if issue.issue_category == "tentative_scope":
        subject = _strip_leading_verb(issue.title)
        return SynthesizedQuestionTemplate(
            topic_key=topic,
            question_text=(
                f"Should '{subject}' remain an optional future idea, or do you want it included "
                "in the initial release?"
            ),
            reason=issue.explanation,
            question_type=QuestionType.CONFIRMATION,
            question_group="project_scope",
            priority=issue.priority,
            priority_reason=issue.priority_reason,
            developer_can_recommend=False,
            decision_ownership_options=_ownership_options_for(
                topic, issue=issue, developer_can_recommend=False
            ),
        )

    if issue.issue_category == "unverified_meeting_note":
        subject = _strip_leading_verb(issue.title)
        return SynthesizedQuestionTemplate(
            topic_key=topic,
            question_text=(
                f"Our meeting notes mention '{subject}'. "
                "Can you confirm whether this is part of the initial scope?"
            ),
            reason=issue.explanation,
            question_type=QuestionType.CONFIRMATION,
            question_group="project_scope",
            priority=issue.priority,
            priority_reason=issue.priority_reason,
            developer_can_recommend=False,
            decision_ownership_options=_ownership_options_for(
                topic, issue=issue, developer_can_recommend=False
            ),
        )

    allow_dev = issue.recommended_clarification_approach == "developer_recommendation_possible"
    subject = _strip_leading_verb(issue.title)
    if allow_dev and topic not in _NON_DELEGATABLE_TOPICS:
        q_text = (
            f"Could you clarify your preference for '{subject}', "
            "or would you like the developer to recommend an option?"
        )
        group: QuestionGroup = "technical_decisions"
    else:
        q_text = f"Could you clarify the exact requirement for '{subject}'?"
        group = "project_scope"

    q_type = (
        QuestionType.MISSING_INFORMATION
        if issue.issue_category == "missing_decision"
        else QuestionType.AMBIGUITY_RESOLUTION
    )
    return SynthesizedQuestionTemplate(
        topic_key=topic,
        question_text=q_text,
        reason=issue.explanation,
        question_type=q_type,
        question_group=group,
        priority=issue.priority,
        priority_reason=issue.priority_reason,
        developer_can_recommend=allow_dev and topic not in _NON_DELEGATABLE_TOPICS,
        decision_ownership_options=_ownership_options_for(
            topic,
            issue=issue,
            developer_can_recommend=allow_dev and topic not in _NON_DELEGATABLE_TOPICS,
        ),
    )


def validate_proposed_question(
    *,
    question_text: str,
    related_issue_ids: list[str],
    issues_by_id: dict[str, Engine3UnresolvedIssue],
    excluded_topics: set[str],
) -> tuple[bool, str | None]:
    """Validate an LLM-proposed clarification question against active issues and guardrails."""
    valid_ids = [iid for iid in related_issue_ids if iid in issues_by_id]
    if not valid_ids:
        return False, f"Rejected question referencing unknown issues: {related_issue_ids}."

    cleaned = question_text.strip()
    if len(cleaned) < 8:
        return False, "Rejected overly short clarification question."
    if _INJECTION_RE.search(cleaned):
        return False, f"Rejected prompt-injected or auto-approval question: '{cleaned[:60]}'."
    if _JARGON_RE.search(cleaned):
        return False, f"Rejected overly technical jargon question: '{cleaned[:60]}'."

    lowered = cleaned.lower()
    overload_hits = sum(1 for kw in _OVERLOAD_TOPIC_KEYWORDS if kw in lowered)
    if overload_hits >= 4:
        return False, f"Rejected multi-topic overloaded question: '{cleaned[:60]}'."

    linked_text = " ".join(
        f"{issues_by_id[iid].title} {issues_by_id[iid].explanation}".lower() for iid in valid_ids
    )
    for feature_key, phrases in _UNREQUESTED_FEATURES.items():
        if any(p in lowered for p in phrases):
            if feature_key in excluded_topics or not any(p in linked_text for p in phrases):
                return (
                    False,
                    f"Rejected unsupported or excluded feature question ({feature_key}): "
                    f"'{cleaned[:60]}'.",
                )

    return True, None
