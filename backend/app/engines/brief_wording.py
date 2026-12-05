"""Optional Engine 4 narrative wording polish with strict semantic fidelity guards."""

from __future__ import annotations

import json
import re

from app.prompts.base import PromptTemplate, sanitize_source_text
from app.prompts.brief import BRIEF_WORDING_PROMPT_V1
from app.providers.base import AIProvider, AIProviderKind
from app.providers.errors import AIInfrastructureError
from app.providers.manager import AIProviderManager
from app.schemas.brief import LLMBriefWordingResponse, ProjectBrief

_FORBIDDEN_APPROVAL_CLAIMS_RE = re.compile(
    r"\b(?:client[- ]approved|approved\s+by\s+(?:the\s+)?client|signed\s+off|"
    r"final\s+contract|binding\s+agreement|automatically\s+approved)\b",
    re.IGNORECASE,
)

# Concrete solutions / features commonly hallucinated into e-commerce/software briefs
_SENSITIVE_TECH_AND_FEATURE_TOKENS = (
    "stripe",
    "razorpay",
    "paypal",
    "payu",
    "square",
    "loyalty program",
    "loyalty points",
    "user registration",
    "customer registration",
    "account registration",
    "order tracking",
    "inventory management",
    "inventory dashboard",
    "product reviews",
    "react",
    "next.js",
    "vue",
    "angular",
    "django",
    "postgresql",
    "mongodb",
    "mysql",
    "aws",
    "docker",
    "kubernetes",
    "shopify",
    "woocommerce",
    "ios",
    "iphone",
    "android",
    "blockchain",
    "web3",
    "nft",
    "email marketing",
)

_DEV_TAKES_CLIENT_ASSET_RE = re.compile(
    r"\b(?:developer|team|freelancer)\s+(?:will|shall|must)\s+"
    r"(?:provide|supply|upload|photograph|shoot|create|prepare)"
    r"(?:[^.\n]{0,60})?\s+(?:the\s+)?(?:all\s+)?(?:product\s+)?"
    r"(?:photos?|photographs?|pictures?|images?|assets?|logo|branding)\b",
    re.IGNORECASE,
)

_CALENDAR_DATE_OR_MONEY_RE = re.compile(
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}"
    r"(?:,\s*20\d{2})?|\b20\d{2}-\d{2}-\d{2}\b|[$₹€£]\s*\d+",
    re.IGNORECASE,
)


def verify_ai_wording_fidelity(
    *,
    deterministic_brief: ProjectBrief,
    llm_wording: LLMBriefWordingResponse,
) -> tuple[bool, list[str]]:
    """Verify AI wording introduces zero hallucinated features, dates, budgets, or approvals."""
    rejections: list[str] = []

    baseline_corpus = " ".join(
        [
            deterministic_brief.title,
            deterministic_brief.overview,
            deterministic_brief.timeline,
            *deterministic_brief.project_objectives,
            *(f"{r.title} {r.description}" for r in deterministic_brief.functional_requirements),
            *(
                f"{r.title} {r.description}"
                for r in deterministic_brief.non_functional_requirements
            ),
            *(c.statement for c in deterministic_brief.technical_constraints),
        ]
    ).lower()

    # Check both positive + timeline text; excluded items must NEVER be introduced as active goals
    excluded_titles = [e.title.lower() for e in deterministic_brief.explicit_exclusions]

    candidate_texts = [
        llm_wording.improved_overview,
        llm_wording.improved_timeline_summary,
        *llm_wording.improved_objectives,
    ]
    joined_candidate = " ".join(candidate_texts)
    lowered_candidate = joined_candidate.lower()

    # 1. Forbid false client approval claims unless verified client approval actually exists
    if (
        deterministic_brief.approval_state != "approved"
        and not deterministic_brief.confirmed_deliverables
        and _FORBIDDEN_APPROVAL_CLAIMS_RE.search(joined_candidate)
    ):
        rejections.append("Rejected AI wording claiming false client approval or sign-off.")

    # 2. Reject unrequested payment gateways, platforms, tech stacks, or invented features
    for token in _SENSITIVE_TECH_AND_FEATURE_TOKENS:
        pat = re.compile(rf"\b{re.escape(token)}\b", re.IGNORECASE)
        if pat.search(lowered_candidate) and not pat.search(baseline_corpus):
            rejections.append(
                "Rejected AI wording introducing an unsupported technology, gateway, or feature."
            )

    # 3. Reject excluded feature promotion into overview/objectives
    for ex_title in excluded_titles:
        # Check main nouns from exclusion title if not explicitly prefaced as excluded
        if (
            ex_title
            and ex_title in llm_wording.improved_overview.lower()
            and "exclud" not in llm_wording.improved_overview.lower()
            and "not " not in llm_wording.improved_overview.lower()
        ):
            rejections.append(
                "Rejected AI wording promoting explicitly excluded scope as active work."
            )

    # 4. Reject invented dates or priced/currency values not present in baseline corpus
    for match in _CALENDAR_DATE_OR_MONEY_RE.findall(joined_candidate):
        if match.lower() not in baseline_corpus:
            rejections.append(
                "Rejected AI wording introducing an unsupported calendar date or currency value."
            )

    # 5. If timeline was unconfirmed ('To be confirmed'), forbid hiding uncertainty
    if (
        "to be confirmed" in deterministic_brief.timeline.lower()
        and "to be confirmed" not in llm_wording.improved_timeline_summary.lower()
        and "pending" not in llm_wording.improved_timeline_summary.lower()
    ):
        rejections.append(
            "Rejected AI wording that removed 'To be confirmed' from an unresolved timeline."
        )

    # 6. Prevent AI from transferring client-owned material responsibilities to the developer
    if (
        deterministic_brief.client_responsibilities
        and _DEV_TAKES_CLIENT_ASSET_RE.search(joined_candidate)
    ):
        rejections.append(
            "Rejected AI wording transferring client asset responsibilities to developer."
        )

    return len(rejections) == 0, rejections


async def apply_optional_ai_wording(
    *,
    brief: ProjectBrief,
    provider: AIProviderManager | AIProvider,
    prompt_template: PromptTemplate = BRIEF_WORDING_PROMPT_V1,
) -> ProjectBrief:
    """Polish narrative prose via AIProviderManager with strict deterministic fallback."""
    if not isinstance(provider, AIProviderManager) and not hasattr(provider, "execute_structured"):
        return brief

    structured_payload = {
        "project_id": brief.project_id,
        "title": brief.title,
        "project_category": brief.project_category,
        "overview": brief.overview,
        "project_objectives": brief.project_objectives,
        "timeline": brief.timeline,
        "supported_scope": [r.title for r in brief.functional_requirements],
        "non_functional_scope": [r.title for r in brief.non_functional_requirements],
        "explicit_exclusions": [e.title for e in brief.explicit_exclusions],
        "tentative_future_scope": [t.title for t in brief.tentative_future_scope],
        "pending_decisions": [d.title for d in brief.unresolved_decisions],
        "approval_state": str(brief.approval_state),
    }

    sanitized = sanitize_source_text(json.dumps(structured_payload, ensure_ascii=False))
    ai_request = prompt_template.build_request(
        [{"source_id": brief.project_id, "content": sanitized}],
        context_metadata={
            "project_id": brief.project_id,
            "project_category": brief.project_category,
        },
    )

    try:
        ai_res = await provider.execute_structured(ai_request, LLMBriefWordingResponse)
    except AIInfrastructureError as exc:
        return brief.model_copy(
            update={
                "ai_wording_used": False,
                "warnings": [
                    *brief.warnings,
                    (
                        f"Optional AI wording unavailable ({exc.code}); "
                        "deterministic wording retained."
                    ),
                ],
            }
        )

    is_valid, rejected = verify_ai_wording_fidelity(
        deterministic_brief=brief,
        llm_wording=ai_res.data,
    )
    if not is_valid:
        return brief.model_copy(
            update={
                "ai_wording_used": False,
                "wording_provider": ai_res.provider,
                "wording_model": ai_res.model,
                "wording_prompt_version": ai_res.prompt_version,
                "rejected_wording_attempts": [*brief.rejected_wording_attempts, *rejected],
                "warnings": [
                    *brief.warnings,
                    "AI wording failed protected-field verification; deterministic draft retained.",
                ],
            }
        )

    updated_objectives = (
        [obj.strip() for obj in ai_res.data.improved_objectives if obj.strip()]
        if ai_res.data.improved_objectives
        else brief.project_objectives
    )
    provider_kind: AIProviderKind = ai_res.provider

    return brief.model_copy(
        update={
            "overview": ai_res.data.improved_overview.strip(),
            "project_objectives": updated_objectives,
            "timeline": ai_res.data.improved_timeline_summary.strip(),
            "ai_wording_used": True,
            "wording_provider": provider_kind,
            "wording_model": ai_res.model,
            "wording_prompt_version": ai_res.prompt_version,
        }
    )
