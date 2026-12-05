"""Category-specific missing-information checklists evaluated against active scope."""

from __future__ import annotations

import re
from collections.abc import Sequence

from pydantic import BaseModel, Field

from app.schemas.ambiguity import MissingIssueType
from app.schemas.enums import DecisionOwner, PriorityLevel, ScopeType
from app.schemas.extraction import Engine2HandoffCandidate, ExtractionCategory

_CONDITIONAL_TRIGGER_RE = re.compile(
    r"\b(if we include|if budget allows|conditional|phase 2|may add|might add|later)\b",
    re.IGNORECASE,
)


class ChecklistRule(BaseModel):
    """Data-driven checklist rule triggered only when relevant scope exists."""

    topic_id: str
    categories: tuple[str, ...]
    title: str
    reason: str
    missing_issue_type: MissingIssueType = "implementation_choice"
    trigger_keywords: tuple[str, ...] = ()
    trigger_extraction_categories: tuple[ExtractionCategory, ...] = ()
    requires_non_exclusion: bool = True
    satisfied_keywords: tuple[str, ...] = ()
    unresolved_override_keywords: tuple[str, ...] = ()
    excluded_by_keywords: tuple[str, ...] = ()
    priority: PriorityLevel = PriorityLevel.IMPORTANT
    suggested_decision_owner: DecisionOwner = DecisionOwner.CLIENT_DECIDES
    developer_can_recommend: bool = False
    allow_conditional_issue: bool = False


class ChecklistCandidateMatch(BaseModel):
    """Contextual missing-decision candidate discovered from checklist evaluation."""

    topic_id: str
    title: str
    reason: str
    missing_issue_type: MissingIssueType
    related_requirement_ids: list[str] = Field(..., min_length=1)
    priority: PriorityLevel
    is_conditional: bool = False
    suggested_decision_owner: DecisionOwner
    developer_can_recommend: bool


CATEGORY_CHECKLIST_RULES: tuple[ChecklistRule, ...] = (
    # Website & E-commerce
    ChecklistRule(
        topic_id="payment_provider",
        categories=(
            "website_development",
            "mobile_app_development",
            "software_development",
            "other",
        ),
        title="Payment provider selection",
        reason=(
            "Online payments are requested, but the client has not selected a payment provider "
            "or asked the developer to recommend one."
        ),
        missing_issue_type="implementation_choice",
        trigger_keywords=("payment", "payments", "pay online", "checkout", "gateway"),
        satisfied_keywords=(
            "stripe",
            "razorpay",
            "paypal",
            "square",
            "braintree",
            "cashfree",
            "paytm",
        ),
        unresolved_override_keywords=(
            "not selected a payment",
            "payment gateway has not been selected",
            "undecided",
            "not chosen",
            "to be decided",
        ),
        excluded_by_keywords=(
            "no payment",
            "no online payment",
            "no online transactions",
            "online payments are not needed",
            "do not want online payments",
            "do not need online payments",
            "informational website only",
        ),
        priority=PriorityLevel.IMPORTANT,
        suggested_decision_owner=DecisionOwner.DEVELOPER_PROPOSES,
        developer_can_recommend=True,
        allow_conditional_issue=True,
    ),
    ChecklistRule(
        topic_id="portfolio_content_ownership",
        categories=("website_development",),
        title="Page content responsibility",
        reason=(
            "Portfolio pages were requested without stating who supplies the page text and assets."
        ),
        missing_issue_type="client_responsibility",
        trigger_keywords=("portfolio", "about page", "projects page"),
        satisfied_keywords=(
            "client will provide content",
            "provide photos",
            "provide product photos",
            "supply content",
            "developer prepares",
            "provide text",
            "we will provide",
        ),
        priority=PriorityLevel.IMPORTANT,
        suggested_decision_owner=DecisionOwner.CLIENT_DECIDES,
        developer_can_recommend=False,
    ),
    ChecklistRule(
        topic_id="website_authentication",
        categories=("website_development", "mobile_app_development", "software_development"),
        title="Authentication and user login method",
        reason="User accounts or login are in current scope without specifying auth method.",
        missing_issue_type="implementation_choice",
        trigger_keywords=("user account", "customer account", "login", "sign in", "authentication"),
        satisfied_keywords=(
            "oauth",
            "google login",
            "email and password",
            "otp",
            "sso",
            "jwt",
            "optional for guests",
        ),
        excluded_by_keywords=(
            "do not want customers to create accounts",
            "do not want user registration",
            "no user registration",
            "no accounts",
            "no login",
        ),
        priority=PriorityLevel.IMPORTANT,
        suggested_decision_owner=DecisionOwner.DEVELOPER_PROPOSES,
        developer_can_recommend=True,
        allow_conditional_issue=False,
    ),
    # Mobile Applications
    ChecklistRule(
        topic_id="mobile_target_platforms",
        categories=("mobile_app_development",),
        title="Target mobile platforms (Android and/or iOS)",
        reason=(
            "A mobile application is requested, but target OS platforms (Android, iOS, or both) "
            "are not explicitly specified."
        ),
        missing_issue_type="scope_decision",
        trigger_keywords=("mobile app", "mobile application", "smartphone app", "app"),
        satisfied_keywords=(
            "android",
            "ios",
            "iphone",
            "cross-platform",
            "react native",
            "flutter",
        ),
        unresolved_override_keywords=("haven't decided android", "platform undecided"),
        priority=PriorityLevel.BLOCKING,
        suggested_decision_owner=DecisionOwner.CLIENT_DECIDES,
        developer_can_recommend=True,
    ),
    # Software Development
    ChecklistRule(
        topic_id="software_user_roles",
        categories=("software_development",),
        title="User roles and access permissions",
        reason="Software workflows or dashboard access were requested without defining user roles.",
        missing_issue_type="scope_decision",
        trigger_keywords=(
            "dashboard",
            "workflow",
            "management",
            "portal",
            "internal tool",
            "roles",
        ),
        satisfied_keywords=(
            "admin",
            "staff",
            "viewer",
            "role-based",
            "rbac",
            "single role",
            "manager",
        ),
        priority=PriorityLevel.IMPORTANT,
        suggested_decision_owner=DecisionOwner.CLIENT_DECIDES,
        developer_can_recommend=True,
    ),
    # UI/UX & Graphic Design
    ChecklistRule(
        topic_id="ui_ux_deliverable_format",
        categories=("ui_ux_graphic_design",),
        title="Design deliverables and handoff format",
        reason=(
            "UI/UX work is requested without specifying handoff format, target screens, "
            "or branding."
        ),
        missing_issue_type="acceptance_criteria",
        trigger_keywords=("ui", "ux", "design", "wireframe", "prototype", "redesign", "mockups"),
        satisfied_keywords=("figma", "sketch", "adobe xd", "pdf", "svg", "png"),
        priority=PriorityLevel.IMPORTANT,
        suggested_decision_owner=DecisionOwner.CLIENT_DECIDES,
        developer_can_recommend=True,
    ),
    # AI / ML Development
    ChecklistRule(
        topic_id="ai_ml_data_evaluation",
        categories=("ai_ml_development",),
        title="Training/input data availability and evaluation criteria",
        reason=(
            "AI/ML capability is in scope without stating source data availability or how "
            "accuracy and human review will be evaluated."
        ),
        missing_issue_type="acceptance_criteria",
        trigger_keywords=("ai", "ml", "model", "chatbot", "classifier", "prediction", "rag", "llm"),
        satisfied_keywords=(
            "accuracy",
            "f1",
            "dataset",
            "labeled data",
            "precision",
            "human review",
        ),
        priority=PriorityLevel.BLOCKING,
        suggested_decision_owner=DecisionOwner.CLIENT_DECIDES,
        developer_can_recommend=True,
    ),
    # Automation
    ChecklistRule(
        topic_id="automation_triggers_and_errors",
        categories=("automation",),
        title="Automation trigger events, error handling, and credentials",
        reason=(
            "Workflow automation is requested without defining the exact trigger event or "
            "failure-handling behavior."
        ),
        missing_issue_type="technical_constraint",
        trigger_keywords=("automate", "automation", "sync", "webhook", "workflow", "pipeline"),
        satisfied_keywords=("cron", "webhook", "trigger", "retry", "dead letter", "alert"),
        priority=PriorityLevel.IMPORTANT,
        suggested_decision_owner=DecisionOwner.DEVELOPER_PROPOSES,
        developer_can_recommend=True,
    ),
)


def _contains_any(text: str, terms: tuple[str, ...]) -> bool:
    lowered = text.lower()
    for term in terms:
        if " " in term:
            if term in lowered:
                return True
        elif re.search(rf"\b{re.escape(term)}\b", lowered):
            return True
    return False


def evaluate_category_checklists(
    project_category: str,
    candidates: Sequence[Engine2HandoffCandidate],
    *,
    blocked_requirement_ids: set[str] | None = None,
) -> list[ChecklistCandidateMatch]:
    """Discover scope-relevant missing decisions guarded against exclusions and conflicts."""
    blocked_ids = blocked_requirement_ids or set()
    active_non_excluded = [
        c
        for c in candidates
        if c.scope_type != ScopeType.EXPLICIT_EXCLUSION and c.candidate_id not in blocked_ids
    ]
    excluded_candidates = [
        c for c in candidates if c.scope_type == ScopeType.EXPLICIT_EXCLUSION
    ]

    all_active_text = " ".join(f"{c.title} {c.description}" for c in active_non_excluded)
    all_excluded_text = " ".join(f"{c.title} {c.description}" for c in excluded_candidates)

    discovered: list[ChecklistCandidateMatch] = []

    for rule in CATEGORY_CHECKLIST_RULES:
        if project_category not in rule.categories and project_category != "other":
            continue

        matching_cands = [
            cand
            for cand in (active_non_excluded if rule.requires_non_exclusion else candidates)
            if (
                _contains_any(f"{cand.title} {cand.description}", rule.trigger_keywords)
                or cand.extraction_category in rule.trigger_extraction_categories
            )
        ]
        if not matching_cands:
            continue

        if rule.excluded_by_keywords and _contains_any(
            all_excluded_text, rule.excluded_by_keywords
        ):
            continue
        if rule.excluded_by_keywords and _contains_any(all_active_text, rule.excluded_by_keywords):
            continue

        has_explicit_unresolved = _contains_any(
            all_active_text, rule.unresolved_override_keywords
        )
        already_satisfied = bool(
            rule.satisfied_keywords and _contains_any(all_active_text, rule.satisfied_keywords)
        )
        if already_satisfied and not has_explicit_unresolved:
            continue

        all_conditional_or_tentative = all(
            c.is_tentative
            or bool(_CONDITIONAL_TRIGGER_RE.search(f"{c.title} {c.description}"))
            for c in matching_cands
        )

        # Skip conditional ideas if secondary sub-features are premature
        if all_conditional_or_tentative and not has_explicit_unresolved:
            if not rule.allow_conditional_issue:
                continue
            discovered.append(
                ChecklistCandidateMatch(
                    topic_id=rule.topic_id,
                    title=f"{rule.title} (if included in scope)",
                    reason=(
                        f"{rule.reason} Applies only if the conditional feature is approved."
                    ),
                    missing_issue_type="optional_preference",
                    related_requirement_ids=[c.candidate_id for c in matching_cands],
                    priority=PriorityLevel.PREFERENCE,
                    is_conditional=True,
                    suggested_decision_owner=DecisionOwner.DECISION_DEFERRED,
                    developer_can_recommend=rule.developer_can_recommend,
                )
            )
            continue

        discovered.append(
            ChecklistCandidateMatch(
                topic_id=rule.topic_id,
                title=rule.title,
                reason=rule.reason,
                missing_issue_type=rule.missing_issue_type,
                related_requirement_ids=[c.candidate_id for c in matching_cands],
                priority=rule.priority,
                is_conditional=False,
                suggested_decision_owner=rule.suggested_decision_owner,
                developer_can_recommend=rule.developer_can_recommend,
            )
        )

    return discovered
