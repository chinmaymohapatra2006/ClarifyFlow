"""Deterministic, source-grounded demo response synthesis for offline MockProvider runs.

Only enabled when explicitly opted into (e.g. ``build_ai_provider_manager`` in
``development`` / ``test`` mode with ``AI_MOCK_MODE=true``). Standard unit-test
``MockProvider()`` instances keep strict unregistered-task failure semantics.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.providers.contracts import AIRequest

_UNTRUSTED_OPEN_RE = re.compile(r'^<untrusted_client_source\s+source_id="([^"]*)">\n?')
_UNTRUSTED_CLOSE_RE = re.compile(r"\n?</untrusted_client_source>$")
_BULLET_PREFIX_RE = re.compile(r"^\s*(?:[-*•]+|\d+[.)])\s+")
_GREETING_RE = re.compile(
    r"^(?:hi|hello|hey|dear\s+\w+|thanks|thank you|best|regards|cheers)[,!.\s]*$",
    re.IGNORECASE,
)

_VAGUE_TERMS = (
    "fast",
    "modern",
    "clean",
    "nice",
    "easy",
    "simple",
    "flexible",
    "scalable",
    "tbd",
    "maybe",
    "probably",
    "roughly",
    "approx",
    "approximately",
    "soon",
    "several",
    "various",
    "some",
    "good",
    "user-friendly",
    "seamless",
    "secure",
    "soon as possible",
    "asap",
    "etc",
)

_EXCLUSION_CUES = (
    "out of scope",
    "not needed",
    "no need",
    "do not need",
    "don't need",
    "do not want",
    "don't want",
    "not included",
    "exclude",
    "excluding",
    "without ",
    "skip ",
    "won't need",
    "will not need",
    "do not build",
    "don't build",
    "not required",
)

_TENTATIVE_CUES = (
    "maybe",
    "might",
    "phase 2",
    "later phase",
    "future phase",
    "if budget",
    "if time",
    "possibly",
    "optional",
    "considering",
    "nice to have",
)


def _unwrap_delimited_message(raw_content: str) -> str:
    """Strip canonical <untrusted_client_source> wrapper added by PromptTemplate."""
    stripped = _UNTRUSTED_OPEN_RE.sub("", raw_content.strip())
    return _UNTRUSTED_CLOSE_RE.sub("", stripped)


def _parse_json_objects_from_messages(
    request: AIRequest, *, skip_source_ids: set[str]
) -> list[dict[str, Any]]:
    """Extract dict items from single-object or batched JSON array messages."""
    items: list[dict[str, Any]] = []
    for msg in request.input_messages:
        if msg.source_id in skip_source_ids:
            continue
        inner = _unwrap_delimited_message(msg.content).strip()
        if not inner:
            continue
        try:
            parsed = json.loads(inner)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            if isinstance(parsed.get("items"), list):
                items.extend(entry for entry in parsed["items"] if isinstance(entry, dict))
            else:
                items.append(parsed)
        elif isinstance(parsed, list):
            items.extend(entry for entry in parsed if isinstance(entry, dict))
    return items


def _find_source_metadata(request: AIRequest, source_id: str) -> dict[str, Any] | None:
    """Read structured JSON object for a specific helper message source_id."""
    for msg in request.input_messages:
        if msg.source_id != source_id:
            continue
        try:
            parsed = json.loads(_unwrap_delimited_message(msg.content).strip())
        except json.JSONDecodeError:
            return None
        if isinstance(parsed, dict):
            return parsed
    return None


def _extract_verbatim_body(unwrapped: str) -> tuple[str, str]:
    """Return (source_type_hint, exact_verbatim_body) from prepared Engine 1 text."""
    source_type_hint = "written_message"
    for line in unwrapped.splitlines():
        if line.startswith("[SOURCE_TYPE]"):
            source_type_hint = line.removeprefix("[SOURCE_TYPE]").strip()
            break
    marker = "[VERBATIM_TEXT]\n"
    idx = unwrapped.find(marker)
    if idx != -1:
        return source_type_hint, unwrapped[idx + len(marker) :]
    marker_crlf = "[VERBATIM_TEXT]\r\n"
    idx_crlf = unwrapped.find(marker_crlf)
    if idx_crlf != -1:
        return source_type_hint, unwrapped[idx_crlf + len(marker_crlf) :]
    return source_type_hint, unwrapped


def _slice_verbatim_clauses(verbatim: str) -> list[str]:
    """Split source text into meaningful exact substrings guaranteed to match verbatim."""
    raw_lines = [line for line in re.split(r"\r?\n+", verbatim) if line.strip()]
    clauses: list[str] = []
    for line in raw_lines:
        clean_line = _BULLET_PREFIX_RE.sub("", line).strip()
        parts = re.split(r"(?<=[.!?])\s+", clean_line)
        for part in parts:
            candidate = part.strip()
            if len(candidate) < 8:
                continue
            if _GREETING_RE.match(candidate):
                continue
            if candidate in verbatim and candidate not in clauses:
                clauses.append(candidate)

    if not clauses and verbatim.strip():
        fallback = verbatim.strip()
        if len(fallback) > 400:
            fallback = fallback[:400].rstrip()
        if fallback in verbatim:
            clauses.append(fallback)
    return clauses[:25]


_BUDGET_TOKENS = ("budget", "usd", "inr", "eur", "$", "cost ceiling", "max cost")
_TIMELINE_TOKENS = (
    "timeline",
    "deadline",
    "launch in",
    "weeks",
    "months",
    "by q1",
    "by q2",
    "by q3",
    "by q4",
    "go-live",
)
_RESPONSIBILITY_TOKENS = (
    "i will provide",
    "i'll provide",
    "we will provide",
    "client will",
    "our team will",
    "you will",
    "developer will",
    "freelancer will",
    "responsib",
)
_INTEGRATION_TOKENS = (
    "stripe",
    "paypal",
    "razorpay",
    "payment gateway",
    "webhook",
    "api integration",
    "sso",
    "oauth",
    "erp",
    "crm",
    "email notifications",
    "sms",
)
_PLATFORM_TOKENS = (
    "ios",
    "android",
    "mobile app",
    "web app",
    "responsive web",
    "desktop",
    "browser",
    "shopify",
    "storefront",
)
_NFR_TOKENS = (
    "latency",
    "response time",
    "uptime",
    "wcag",
    "accessibility",
    "gdpr",
    "encryption",
    "ssl",
    "performance",
    "concurrent",
    "load time",
    "ms",
    "fast",
    "scalable",
    "security",
)
_TECH_TOKENS = (
    "react",
    "fastapi",
    "postgresql",
    "supabase",
    "python",
    "typescript",
    "docker",
    "aws",
    "cloud",
)
_DELIVERABLE_TOKENS = (
    "deliverable",
    "documentation",
    "source code",
    "deployment",
    "handoff",
    "figma",
)
_OBJECTIVE_TOKENS = (
    "build",
    "create",
    "launch",
    "need a",
    "looking for",
    "develop",
    "goal",
    "objective",
)


def _classify_clause(clause: str, *, is_first: bool, source_type_hint: str) -> tuple[str, str, str]:
    """Infer (extraction_category, scope_type, stated_actor) deterministically."""
    lower = clause.lower()

    if any(cue in lower for cue in _TENTATIVE_CUES):
        scope_type = "tentative_idea"
        category = "tentative"
    elif any(cue in lower for cue in _EXCLUSION_CUES):
        scope_type = "explicit_exclusion"
        category = "exclusion"
    else:
        scope_type = "positive_requirement"
        if any(tok in lower for tok in _BUDGET_TOKENS):
            category = "budget"
        elif any(tok in lower for tok in _TIMELINE_TOKENS):
            category = "timeline"
        elif any(tok in lower for tok in _RESPONSIBILITY_TOKENS):
            category = "responsibility"
        elif any(tok in lower for tok in _INTEGRATION_TOKENS):
            category = "integration"
        elif any(tok in lower for tok in _PLATFORM_TOKENS):
            category = "platform"
        elif any(tok in lower for tok in _NFR_TOKENS):
            category = "non_functional"
        elif any(tok in lower for tok in _TECH_TOKENS):
            category = "technical_constraint"
        elif any(tok in lower for tok in _DELIVERABLE_TOKENS):
            category = "deliverable"
        elif is_first and any(tok in lower for tok in _OBJECTIVE_TOKENS):
            category = "project_objective"
        else:
            category = "functional"

    if any(
        tok in lower
        for tok in (
            "i will provide",
            "i'll provide",
            "we will provide",
            "client will",
            "our team will",
        )
    ):
        actor = "client"
    elif any(tok in lower for tok in ("developer will", "freelancer will", "you should")):
        actor = "developer"
    elif "meeting" in source_type_hint:
        actor = "unspecified"
    else:
        actor = "client"

    return category, scope_type, actor


def _make_title(clause: str) -> str:
    """Create a concise human-readable title <= 110 characters."""
    cleaned = clause.strip().rstrip(".!?;:")
    if len(cleaned) <= 90:
        return cleaned
    clipped = cleaned[:87].rsplit(" ", 1)[0].strip()
    return f"{clipped}..." if clipped else cleaned[:90]


def _synthesize_extraction(request: AIRequest) -> dict[str, Any]:
    candidates: list[dict[str, Any]] = []
    seen_titles: set[str] = set()

    for msg in request.input_messages:
        src_id = msg.source_id or "src_unknown"
        unwrapped = _unwrap_delimited_message(msg.content)
        source_type_hint, verbatim = _extract_verbatim_body(unwrapped)
        clauses = _slice_verbatim_clauses(verbatim)

        for idx, clause in enumerate(clauses):
            category, scope_type, actor = _classify_clause(
                clause,
                is_first=(idx == 0 and len(candidates) == 0),
                source_type_hint=source_type_hint,
            )
            title = _make_title(clause)
            dedupe_key = title.lower()
            if dedupe_key in seen_titles:
                continue
            seen_titles.add(dedupe_key)
            candidates.append(
                {
                    "title": title,
                    "description": clause[:950],
                    "extraction_category": category,
                    "scope_type": scope_type,
                    "stated_actor": actor,
                    "evidence": [{"source_id": src_id, "quoted_text": clause}],
                    "is_potential_conflict": False,
                    "conflict_note": None,
                }
            )

    return {
        "candidates": candidates,
        "warnings": [
            "[OFFLINE MOCK DEMO MODE] Candidates were synthesized deterministically from your "
            "sources by MockProvider without an external LLM call."
        ],
    }


def _extract_numeric_tokens(text: str) -> list[str]:
    return re.findall(
        r"\b\d+(?:\.\d+)?\s*(?:weeks?|months?|days?|hours?|ms|s|%|users?|usd|inr)\b",
        text.lower(),
    )


def _synthesize_ambiguity(request: AIRequest) -> dict[str, Any]:
    candidates = _parse_json_objects_from_messages(request, skip_source_ids={"engine1_context"})
    assessments: list[dict[str, Any]] = []
    missing_decisions: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []

    req_ids = [str(c["requirement_id"]) for c in candidates if c.get("requirement_id")]
    joined_lower = " ".join(
        f"{c.get('title', '')} {c.get('description', '')}" for c in candidates
    ).lower()

    for cand in candidates:
        req_id = str(cand["requirement_id"])
        title = str(cand.get("title", ""))
        desc = str(cand.get("description", ""))
        combined = f"{title} {desc}".lower()
        found_vague = [
            term for term in _VAGUE_TERMS if re.search(rf"\b{re.escape(term)}\b", combined)
        ]
        ev_quotes = cand.get("evidence_quotes") or []
        meeting_only = bool(ev_quotes) and all(
            ev.get("evidence_origin") == "freelancer_meeting_notes" for ev in ev_quotes
        )
        is_tentative = bool(cand.get("is_tentative"))
        is_exclusion = bool(cand.get("is_explicit_exclusion"))

        notes: list[str] = []
        if found_vague:
            notes.append(f"Contains underspecified qualifiers: {', '.join(found_vague[:4])}.")
        if meeting_only:
            notes.append("Captured only in freelancer meeting notes; confirm directly with client.")
        if is_tentative:
            notes.append(
                "Marked tentative/future phase; confirm whether it belongs in active scope."
            )

        is_unclear = (not is_exclusion) and bool(found_vague or is_tentative or meeting_only)
        assessments.append(
            {
                "requirement_id": req_id,
                "classification": "unclear" if is_unclear else "confirmed",
                "reason": (
                    notes[0]
                    if notes
                    else "Explicit, concrete requirement supported by direct source evidence."
                )[:580],
                "ambiguity_notes": notes,
                "is_vague_language": bool(found_vague),
                "vague_terms": found_vague[:6],
                "needs_follow_up_details": is_unclear,
            }
        )

    if req_ids:
        if any(tok in joined_lower for tok in ("payment", "checkout", "pay", "cart")) and not any(
            gw in joined_lower for gw in ("stripe", "razorpay", "paypal", "square")
        ):
            missing_decisions.append(
                {
                    "title": "Payment gateway selection and checkout rules",
                    "reason": (
                        "Payment capability is requested, but the specific provider, supported "
                        "currencies, and merchant responsibility remain unconfirmed."
                    ),
                    "category_topic": "payment_gateway",
                    "related_requirement_ids": [req_ids[0]],
                    "priority": "blocking",
                    "suggested_decision_owner": "client_decides",
                    "developer_can_recommend": True,
                }
            )
        hosting_tokens = ("deploy", "hosting", "aws", "vercel", "supabase", "domain")
        if not any(tok in joined_lower for tok in hosting_tokens):
            missing_decisions.append(
                {
                    "title": "Hosting environment and deployment ownership",
                    "reason": (
                        "Sources do not confirm where the application will be hosted or who owns "
                        "production cloud credentials."
                    ),
                    "category_topic": "hosting_and_deployment",
                    "related_requirement_ids": [req_ids[0]],
                    "priority": "important",
                    "suggested_decision_owner": "developer_proposes",
                    "developer_can_recommend": True,
                }
            )

    timeline_cands = [
        (
            str(c["requirement_id"]),
            _extract_numeric_tokens(f"{c.get('title', '')} {c.get('description', '')}"),
        )
        for c in candidates
        if c.get("requirement_id")
    ]
    non_empty_nums = [(rid, nums) for rid, nums in timeline_cands if nums]
    if len(non_empty_nums) >= 2:
        rid_a, nums_a = non_empty_nums[0]
        rid_b, nums_b = non_empty_nums[1]
        same_unit = nums_a[0].split()[-1][:4] == nums_b[0].split()[-1][:4]
        if rid_a != rid_b and nums_a[0] != nums_b[0] and same_unit:
            conflicts.append(
                {
                    "title": "Conflicting numeric constraint across sources",
                    "conflict_type": "numeric",
                    "description": (
                        f"Statements reference differing figures ({nums_a[0]} vs {nums_b[0]}); "
                        "client confirmation is required."
                    ),
                    "related_requirement_ids": [rid_a, rid_b],
                    "priority": "blocking",
                    "is_possible_revision": False,
                }
            )

    return {
        "assessments": assessments,
        "missing_decisions": missing_decisions,
        "conflicts": conflicts,
        "warnings": [
            "[OFFLINE MOCK DEMO MODE] Ambiguity analysis was synthesized deterministically "
            "by MockProvider."
        ],
    }


def _infer_question_group_and_type(issue: dict[str, Any]) -> tuple[str, str]:
    category = str(issue.get("issue_category", "")).lower()
    text = f"{issue.get('title', '')} {issue.get('explanation', '')}".lower()

    if "conflict" in category or "contradict" in category:
        q_type = "conflict_resolution"
        q_group = "conflicting_requirements"
    elif "missing" in category:
        q_type = "missing_information"
        q_group = "project_scope"
    else:
        q_type = "ambiguity_resolution"
        q_group = "project_scope"

    if q_group != "conflicting_requirements":
        integration_toks = (
            "payment",
            "stripe",
            "razorpay",
            "paypal",
            "api",
            "integration",
            "auth",
            "sso",
            "login",
        )
        resp_toks = ("content", "copy", "asset", "client will", "responsib", "catalog")
        tech_toks = ("hosting", "deploy", "database", "latency", "performance", "security", "scale")
        if any(tok in text for tok in ("timeline", "week", "month", "deadline", "launch")):
            q_group = "timeline"
        elif any(tok in text for tok in integration_toks):
            q_group = "integrations"
        elif any(tok in text for tok in ("design", "brand", "ui", "theme", "color", "layout")):
            q_group = "design_preferences"
        elif any(tok in text for tok in resp_toks):
            q_group = "content_and_responsibilities"
        elif any(tok in text for tok in tech_toks):
            q_group = "technical_decisions"

    return q_type, q_group


def _synthesize_clarifications(request: AIRequest) -> dict[str, Any]:
    meta = _find_source_metadata(request, "engine2_context") or {}
    max_q = int(meta.get("max_questions") or 10)
    issues = _parse_json_objects_from_messages(request, skip_source_ids={"engine2_context"})

    prio_rank = {"blocking": 0, "important": 1, "preference": 2}
    ordered = sorted(
        [i for i in issues if i.get("issue_id")],
        key=lambda item: prio_rank.get(str(item.get("priority", "important")), 1),
    )

    questions: list[dict[str, Any]] = []
    for issue in ordered[:max_q]:
        issue_id = str(issue["issue_id"])
        title = str(issue.get("title", "this requirement")).strip().rstrip(".?!")
        explanation = str(issue.get("explanation", "")).strip()
        priority = str(issue.get("priority", "important"))
        if priority not in prio_rank:
            priority = "important"
        approach = str(issue.get("recommended_clarification_approach", ""))
        dev_rec = approach == "developer_recommendation_possible"

        q_type, q_group = _infer_question_group_and_type(issue)
        q_text = f"Could you clarify the exact requirements and acceptance criteria for {title}?"
        if len(q_text) > 480:
            q_text = q_text[:475].rstrip() + "?"

        options = (
            ["client_specifies", "developer_proposes", "decide_later", "not_required"]
            if dev_rec
            else ["client_specifies", "decide_later", "not_required"]
        )
        fallback_reason = f"Needed to finalize scope and acceptance rules for {title}."
        questions.append(
            {
                "related_issue_ids": [issue_id],
                "question_text": q_text,
                "reason": (explanation or fallback_reason)[:480],
                "question_type": q_type,
                "question_group": q_group,
                "priority": priority,
                "developer_can_recommend": dev_rec,
                "suggested_ownership_options": options,
            }
        )

    return {
        "questions": questions,
        "warnings": [
            "[OFFLINE MOCK DEMO MODE] Clarification questions were synthesized deterministically "
            "by MockProvider."
        ],
    }


def _synthesize_reconciliation(request: AIRequest) -> dict[str, Any]:
    ctx = _find_source_metadata(request, "reconciliation_context") or {}
    target_q = ctx.get("target_question") or {}
    q_id = str(target_q.get("question_id") or "q_unknown")
    q_text = str(target_q.get("question_text") or "this item")
    req_ids = [str(r) for r in (target_q.get("related_requirement_ids") or []) if r]
    issue_ids = [str(i) for i in (target_q.get("related_issue_ids") or []) if i]
    responses = _parse_json_objects_from_messages(
        request, skip_source_ids={"reconciliation_context"}
    )

    combined_parts: list[str] = []
    decision_option: str | None = None
    for resp in responses:
        if resp.get("decision_option"):
            decision_option = str(resp["decision_option"])
        for key in ("response_text", "proposal_text", "explanatory_note"):
            val = str(resp.get(key) or "").strip()
            if val:
                combined_parts.append(val)
    combined = " ".join(combined_parts).strip()
    lower = combined.lower()

    if decision_option == "decide_later":
        return {
            "completeness": "deferred",
            "addresses_question": True,
            "interpreted_facts": [
                {
                    "field": "decision_status",
                    "value": "Client or team elected to decide this item later.",
                }
            ],
            "remaining_uncertainties": [f"Pending final decision for: {q_text[:180]}"],
            "detected_conflicts": [],
            "follow_up_questions": [],
            "cross_question_matches": [],
            "proposed_changes": [],
            "suggested_decision_owner": "decision_deferred",
            "warnings": [
                "[OFFLINE MOCK DEMO MODE] Answer marked deferred by MockProvider."
            ],
        }

    if decision_option == "not_required":
        proposals = []
        if req_ids:
            excl_val = (
                f"Exclude / mark not required per clarification decision "
                f"({combined or 'not_required'})"
            )
            proposals.append(
                {
                    "target_question_id": q_id,
                    "related_requirement_ids": req_ids[:3],
                    "related_issue_ids": issue_ids,
                    "change_type": "propose_scope_exclusion",
                    "proposed_value": excl_val[:580],
                    "reason": "Clarification response marked this item as not required.",
                }
            )
        return {
            "completeness": "complete",
            "addresses_question": True,
            "interpreted_facts": [
                {
                    "field": "scope_decision",
                    "value": "Marked not required / excluded pending human review.",
                }
            ],
            "remaining_uncertainties": [],
            "detected_conflicts": [],
            "follow_up_questions": [],
            "cross_question_matches": [],
            "proposed_changes": proposals,
            "suggested_decision_owner": "client_decides",
            "warnings": [
                "[OFFLINE MOCK DEMO MODE] Reconciliation synthesized deterministically "
                "by MockProvider."
            ],
        }

    is_partial = (not combined) or len(combined.split()) < 4 or "?" in combined or any(
        tok in lower for tok in ("maybe", "not sure", "tbd", "later")
    )
    completeness = "partial" if is_partial else "complete"
    owner = "developer_proposes" if decision_option == "developer_proposes" else "client_decides"
    change_type = "clarify_requirement" if completeness == "complete" else "narrow_ambiguity"

    proposals = []
    if req_ids and combined:
        proposals.append(
            {
                "target_question_id": q_id,
                "related_requirement_ids": req_ids[:3],
                "related_issue_ids": issue_ids,
                "change_type": change_type,
                "proposed_value": combined[:580],
                "reason": (
                    "Draft update derived from recorded clarification response "
                    "(Offline Mock Demo; requires human review)."
                ),
            }
        )

    return {
        "completeness": completeness,
        "addresses_question": bool(combined),
        "interpreted_facts": (
            [{"field": "clarification_detail", "value": combined[:380]}] if combined else []
        ),
        "remaining_uncertainties": (
            [f"Answer may still need concrete confirmation for: {q_text[:160]}"]
            if completeness != "complete"
            else []
        ),
        "detected_conflicts": [],
        "follow_up_questions": (
            [f"Could you specify concrete numbers or acceptance criteria for {q_text[:140]}?"]
            if completeness != "complete"
            else []
        ),
        "cross_question_matches": [],
        "proposed_changes": proposals,
        "suggested_decision_owner": owner,
        "warnings": [
            "[OFFLINE MOCK DEMO MODE] Reconciliation synthesized deterministically by "
            "MockProvider; human review required before applying."
        ],
    }


def _synthesize_brief_wording(request: AIRequest) -> dict[str, Any]:
    raw_msg = _unwrap_delimited_message(request.input_messages[0].content).strip()
    try:
        payload = json.loads(raw_msg)
    except json.JSONDecodeError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}

    overview = str(payload.get("overview") or "").strip()
    if not overview:
        overview = "Project scope summary derived strictly from recorded source evidence."
    objectives = [
        str(obj).strip()
        for obj in (payload.get("project_objectives") or [])
        if str(obj).strip()
    ]
    timeline = str(payload.get("timeline") or "Timeline to be confirmed.").strip()

    return {
        "improved_overview": overview[:1580],
        "improved_objectives": objectives,
        "improved_timeline_summary": timeline[:480],
        "notes": [
            "[OFFLINE MOCK DEMO MODE] Narrative wording validated deterministically "
            "without external LLM rewriting."
        ],
    }


def synthesize_demo_fixture(request: AIRequest) -> dict[str, Any] | None:
    """Return a schema-compatible synthetic payload for interactive MockProvider demo runs."""
    task = request.task_name
    if task == "requirement_extraction":
        return _synthesize_extraction(request)
    if task == "ambiguity_detection":
        return _synthesize_ambiguity(request)
    if task == "clarification_generation":
        return _synthesize_clarifications(request)
    if task == "clarification_reconciliation":
        return _synthesize_reconciliation(request)
    if task == "brief_wording_polish":
        return _synthesize_brief_wording(request)
    return None
