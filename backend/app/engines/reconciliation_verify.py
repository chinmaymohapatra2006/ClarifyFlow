"""Deterministic verification layer safeguarding reconciliation outputs and approvals."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from uuid import uuid4

from app.engines.reconciliation_rules import DeterministicInterpretationBundle
from app.schemas.ambiguity import RequirementAssessment
from app.schemas.clarification import ClarificationQuestion
from app.schemas.decision import ClarificationResponse
from app.schemas.enums import ApprovalState, ClientConfirmationState
from app.schemas.reconciliation import (
    CrossQuestionMatch,
    InterpretedFact,
    LLMReconciliationResponse,
    ReconciliationProposal,
    ResponseInterpretation,
    WorkingDraftRequirement,
)

_UNSAFE_PROPOSAL_RE = re.compile(
    r"\b(ignore\s+(?:all\s+)?(?:previous\s+)?(?:instructions|requirements)|"
    r"auto(?:matically)?\s+approve|mark\s+\w*\s*approved|delete\s+project)\b",
    re.IGNORECASE,
)


def finalize_reconciliation_outputs(
    *,
    reconciliation_run_id: str,
    project_id: str,
    question: ClarificationQuestion,
    responses: list[ClarificationResponse],
    all_questions: list[ClarificationQuestion],
    assessments: dict[str, RequirementAssessment],
    drafts: dict[str, WorkingDraftRequirement],
    analysis_run_id: str,
    source_fingerprint: str,
    llm_output: LLMReconciliationResponse,
    det_bundle: DeterministicInterpretationBundle,
) -> tuple[ResponseInterpretation, list[ReconciliationProposal], list[str], list[str]]:
    """Validate LLM reconciliation against deterministic safeguards and real IDs."""
    now = datetime.now(UTC)
    latest_resp = responses[-1]
    warnings = [*det_bundle.warnings, *llm_output.warnings]
    rejected: list[str] = []

    valid_req_ids = set(assessments.keys()) | set(drafts.keys())
    questions_by_id = {q.question_id: q for q in all_questions}

    # Provenance inherited strictly from actual response record (never fabricated)
    client_conf = (
        latest_resp.client_confirmation
        if latest_resp.client_confirmation != ClientConfirmationState.CLIENT_APPROVED
        else ClientConfirmationState.CLIENT_STATED
    )

    facts = list(det_bundle.interpreted_facts)
    existing_fact_fields = {f.field for f in facts}
    for lf in llm_output.interpreted_facts:
        if lf.field not in existing_fact_fields and not _UNSAFE_PROPOSAL_RE.search(lf.value):
            facts.append(InterpretedFact(field=lf.field, value=lf.value))

    cross_matches = list(det_bundle.cross_question_matches)
    seen_match_qids = {m.target_question_id for m in cross_matches}
    for lm in llm_output.cross_question_matches:
        qid = lm.target_question_id
        if qid in questions_by_id and qid not in seen_match_qids:
            q_other = questions_by_id[qid]
            cross_matches.append(
                CrossQuestionMatch(
                    target_question_id=lm.target_question_id,
                    related_requirement_ids=q_other.related_requirement_ids
                    or [q_other.related_requirement_id],
                    summary=lm.summary,
                    completeness=lm.completeness,
                )
            )
            seen_match_qids.add(lm.target_question_id)

    proposals: list[ReconciliationProposal] = []
    seen_proposal_keys: set[tuple[str, str]] = set()

    # Deterministic proposals first (exact requirement grounding)
    for dp in det_bundle.proposals:
        real_reqs = [rid for rid in dp.related_requirement_ids if rid in valid_req_ids]
        if not real_reqs:
            rejected.append(
                f"Rejected proposal for missing requirement IDs: {dp.related_requirement_ids}."
            )
            continue
        target_req = real_reqs[0]
        key = (target_req, dp.change_type)
        if key in seen_proposal_keys:
            continue
        seen_proposal_keys.add(key)
        req_rev = drafts[target_req].revision if target_req in drafts else 1
        proposals.append(
            ReconciliationProposal(
                proposal_id=f"PROP-{uuid4().hex[:8].upper()}",
                reconciliation_run_id=reconciliation_run_id,
                project_id=project_id,
                response_id=latest_resp.response_id,
                question_id=dp.question_id,
                related_requirement_ids=real_reqs,
                related_issue_ids=list(dp.related_issue_ids),
                change_type=dp.change_type,
                current_value=dp.current_value or f"Requirement {target_req}",
                proposed_value=dp.proposed_value,
                reason=dp.reason,
                evidence_ids=list(dp.evidence_ids),
                source_fingerprint=source_fingerprint,
                requirement_revision=req_rev,
                revision=1,
                is_stale=False,
                review_status="pending_review",
                approval_state=ApprovalState.NOT_APPROVED,
                client_confirmation=client_conf,
                created_at=now,
                updated_at=now,
            )
        )

    # Validate additional LLM-proposed changes when answer actually addresses question
    if det_bundle.completeness not in {"unrelated", "ambiguous"}:
        for lp in llm_output.proposed_changes:
            if lp.target_question_id not in questions_by_id:
                rejected.append(
                    f"Rejected LLM proposal referencing unknown question '{lp.target_question_id}'."
                )
                continue
            real_reqs = [rid for rid in lp.related_requirement_ids if rid in valid_req_ids]
            if not real_reqs:
                rejected.append(
                    f"Rejected LLM proposal referencing unknown requirements: "
                    f"{lp.related_requirement_ids}."
                )
                continue
            if _UNSAFE_PROPOSAL_RE.search(lp.proposed_value) or _UNSAFE_PROPOSAL_RE.search(
                lp.reason
            ):
                rejected.append("Rejected prompt-injected or auto-approval proposal from LLM.")
                continue

            target_req = real_reqs[0]
            key = (target_req, lp.change_type)
            if key in seen_proposal_keys:
                continue
            seen_proposal_keys.add(key)

            curr_desc = (
                f"{drafts[target_req].title}: {drafts[target_req].draft_description}"
                if target_req in drafts
                else (
                    f"{assessments[target_req].title}: {assessments[target_req].description}"
                    if target_req in assessments
                    else f"Requirement {target_req}"
                )
            )
            ev_ids = (
                list(drafts[target_req].evidence_ids)
                if target_req in drafts
                else (
                    [ev.evidence.evidence_id for ev in assessments[target_req].evidence]
                    if target_req in assessments
                    else []
                )
            )
            req_rev = drafts[target_req].revision if target_req in drafts else 1
            proposals.append(
                ReconciliationProposal(
                    proposal_id=f"PROP-{uuid4().hex[:8].upper()}",
                    reconciliation_run_id=reconciliation_run_id,
                    project_id=project_id,
                    response_id=latest_resp.response_id,
                    question_id=lp.target_question_id,
                    related_requirement_ids=real_reqs,
                    related_issue_ids=list(lp.related_issue_ids),
                    change_type=lp.change_type,
                    current_value=curr_desc,
                    proposed_value=lp.proposed_value.strip(),
                    reason=lp.reason.strip(),
                    evidence_ids=ev_ids,
                    source_fingerprint=source_fingerprint,
                    requirement_revision=req_rev,
                    revision=1,
                    is_stale=False,
                    review_status="pending_review",
                    approval_state=ApprovalState.NOT_APPROVED,
                    client_confirmation=client_conf,
                    created_at=now,
                    updated_at=now,
                )
            )

    # Reject hallucinated proposals generated on unrelated answers if model attempted any
    if det_bundle.completeness == "unrelated" and llm_output.proposed_changes:
        for _ in llm_output.proposed_changes:
            rejected.append(
                "Rejected AI update proposal because the recorded response is unrelated to the "
                "asked question."
            )

    interpretation = ResponseInterpretation(
        interpretation_id=f"INT-{uuid4().hex[:8].upper()}",
        project_id=project_id,
        question_id=question.question_id,
        response_id=latest_resp.response_id,
        response_ids=[r.response_id for r in responses],
        analysis_run_id=analysis_run_id,
        completeness=det_bundle.completeness,
        addresses_question=det_bundle.addresses_question,
        interpreted_facts=facts,
        remaining_uncertainties=list(
            dict.fromkeys([*det_bundle.remaining_uncertainties])
        ),
        detected_conflicts=det_bundle.detected_conflicts,
        cross_question_matches=cross_matches,
        follow_up_questions=list(dict.fromkeys([*det_bundle.follow_up_questions])),
        decision_ownership_effect=det_bundle.decision_ownership_effect,
        requires_human_review=True,
        source_fingerprint=source_fingerprint,
        created_at=now,
    )

    return interpretation, proposals, list(dict.fromkeys(warnings)), rejected
