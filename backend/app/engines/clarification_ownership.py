"""Server-authoritative Decision Ownership and Response Capture transitions."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from fastapi import status

from app.core.exceptions import AppError
from app.schemas.clarification import (
    ClarificationQuestion,
    ClarificationQuestionUpdateRequest,
    ClarificationResponseCreateRequest,
    DecisionDispositionOption,
)
from app.schemas.decision import ClarificationResponse, DecisionRecord, DecisionStatus
from app.schemas.enums import (
    AnswerType,
    ApprovalState,
    ClientConfirmationState,
    DecisionOwner,
    EvidenceOrigin,
    QuestionStatus,
    ReviewStatus,
    SourceType,
)

_OPTION_TO_ANSWER_TYPE: dict[DecisionDispositionOption, AnswerType] = {
    "client_specifies": AnswerType.CLIENT_SPECIFIES,
    "developer_proposes": AnswerType.DEVELOPER_PROPOSES,
    "decide_later": AnswerType.DECIDE_LATER,
    "not_required": AnswerType.NOT_REQUIRED,
}


def resolve_ownership_transition(
    *,
    question: ClarificationQuestion,
    decision_option: DecisionDispositionOption,
    proposal_text: str | None = None,
    has_answer_text: bool = False,
) -> tuple[AnswerType, DecisionOwner, DecisionStatus, ApprovalState, QuestionStatus]:
    """Validate and compute server-authoritative state changes for a decision option."""
    allowed = question.decision_ownership_options or [
        "client_specifies",
        "developer_proposes",
        "decide_later",
        "not_required",
    ]
    if decision_option not in allowed:
        raise AppError(
            f"Decision option '{decision_option}' is not permitted for question "
            f"'{question.question_id}'.",
            code="DECISION_OPTION_NOT_ALLOWED",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    cleaned_proposal = proposal_text.strip() if proposal_text else ""

    if decision_option == "client_specifies":
        q_status = QuestionStatus.ANSWERED if has_answer_text else QuestionStatus.PENDING
        return (
            AnswerType.CLIENT_SPECIFIES,
            DecisionOwner.CLIENT_DECIDES,
            "awaiting_client_input",
            ApprovalState.NOT_APPROVED,
            q_status,
        )

    if decision_option == "developer_proposes":
        if cleaned_proposal:
            return (
                AnswerType.DEVELOPER_PROPOSES,
                DecisionOwner.DEVELOPER_PROPOSES,
                "awaiting_approval",
                ApprovalState.AWAITING_APPROVAL,
                QuestionStatus.ANSWERED if has_answer_text else QuestionStatus.PENDING,
            )
        return (
            AnswerType.DEVELOPER_PROPOSES,
            DecisionOwner.DEVELOPER_PROPOSES,
            "awaiting_proposal",
            ApprovalState.NOT_APPROVED,
            QuestionStatus.PENDING,
        )

    if decision_option == "decide_later":
        return (
            AnswerType.DECIDE_LATER,
            DecisionOwner.DECISION_DEFERRED,
            "deferred",
            ApprovalState.NOT_APPROVED,
            QuestionStatus.DEFERRED,
        )

    # Not Required: proposed exclusion pending confirmation — never deletes confirmed scope
    return (
        AnswerType.NOT_REQUIRED,
        DecisionOwner.CLIENT_DECIDES,
        "exclusion_proposed",
        ApprovalState.AWAITING_APPROVAL,
        QuestionStatus.NOT_REQUIRED,
    )


def apply_question_update(
    *,
    question: ClarificationQuestion,
    decision: DecisionRecord,
    payload: ClarificationQuestionUpdateRequest,
    actor_user_id: str,
) -> tuple[ClarificationQuestion, DecisionRecord]:
    """Apply validated presentation/ownership updates without implying client approval."""
    now = datetime.now(UTC)
    q_updates: dict[str, object] = {"updated_at": now}
    d_updates: dict[str, object] = {"updated_at": now}

    if payload.question_text is not None:
        cleaned = payload.question_text.strip()
        if len(cleaned) < 5:
            raise AppError(
                "Edited question text must contain at least 5 non-whitespace characters.",
                code="INVALID_QUESTION_TEXT",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        q_updates["question_text"] = cleaned
        if question.original_question_text is None:
            q_updates["original_question_text"] = question.question_text

    if payload.ready_to_share is not None:
        q_updates["ready_to_share"] = payload.ready_to_share
        if payload.ready_to_share and payload.review_status is None:
            q_updates["review_status"] = ReviewStatus.REVIEWED

    if payload.review_status is not None:
        q_updates["review_status"] = ReviewStatus(payload.review_status)

    if payload.proposal_text is not None:
        cleaned_prop = payload.proposal_text.strip() or None
        q_updates["proposal_text"] = cleaned_prop
        d_updates["proposed_solution"] = cleaned_prop

    if payload.decision_option is not None:
        ans_type, owner, dec_status, approval, q_status = resolve_ownership_transition(
            question=question,
            decision_option=payload.decision_option,
            proposal_text=(
                payload.proposal_text
                if payload.proposal_text is not None
                else question.proposal_text
            ),
            has_answer_text=bool(question.latest_response_summary),
        )
        q_updates["selected_decision_option"] = ans_type
        q_updates["answer_type"] = ans_type
        q_updates["decision_owner"] = owner
        q_updates["approval_state"] = approval
        q_updates["status"] = q_status

        d_updates["selected_option"] = ans_type
        d_updates["decision_owner"] = owner
        d_updates["decision_status"] = dec_status
        d_updates["approval_state"] = approval
        d_updates["recorded_by"] = actor_user_id
    elif payload.status is not None:
        target_status = QuestionStatus(payload.status)
        q_updates["status"] = target_status
        if target_status == QuestionStatus.DEFERRED:
            q_updates["decision_owner"] = DecisionOwner.DECISION_DEFERRED
            q_updates["approval_state"] = ApprovalState.NOT_APPROVED
            d_updates["decision_owner"] = DecisionOwner.DECISION_DEFERRED
            d_updates["decision_status"] = "deferred"
            d_updates["approval_state"] = ApprovalState.NOT_APPROVED

    updated_question = question.model_copy(update=q_updates)
    updated_decision = decision.model_copy(update=d_updates)
    # Re-run Pydantic model validators on modified models
    validated_question = ClarificationQuestion.model_validate(updated_question.model_dump())
    validated_decision = DecisionRecord.model_validate(updated_decision.model_dump())
    return validated_question, validated_decision


def record_question_response(
    *,
    question: ClarificationQuestion,
    decision: DecisionRecord,
    payload: ClarificationResponseCreateRequest,
    actor_user_id: str,
) -> tuple[ClarificationResponse, ClarificationQuestion, DecisionRecord]:
    """Record a clarification response & provenance cleanly without auto-approving scope."""
    cleaned_answer = payload.response_text.strip() if payload.response_text else ""
    cleaned_note = payload.explanatory_note.strip() if payload.explanatory_note else ""
    cleaned_proposal = payload.proposal_text.strip() if payload.proposal_text else ""

    if (
        not cleaned_answer
        and not cleaned_proposal
        and payload.decision_option is None
        and not cleaned_note
    ):
        raise AppError(
            "Provide an answer, proposal, note, or decision ownership option before saving.",
            code="EMPTY_CLARIFICATION_RESPONSE",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    now = datetime.now(UTC)

    # Provenance: freelancer entries NEVER produce verified client approval
    if (
        payload.provided_by_client_directly
        and payload.response_source_type == SourceType.CLIENT_ANSWER
    ):
        confirmation_state = ClientConfirmationState.CLIENT_STATED
    else:
        confirmation_state = ClientConfirmationState.UNVERIFIED

    selected_opt_enum: AnswerType | None = None
    owner = question.decision_owner
    dec_status = decision.decision_status
    approval = ApprovalState.NOT_APPROVED
    q_status = question.status

    if payload.decision_option is not None:
        selected_opt_enum, owner, dec_status, approval, q_status = resolve_ownership_transition(
            question=question,
            decision_option=payload.decision_option,
            proposal_text=cleaned_proposal or question.proposal_text,
            has_answer_text=bool(cleaned_answer),
        )
    else:
        selected_opt_enum = question.selected_decision_option
        if cleaned_proposal and owner == DecisionOwner.DEVELOPER_PROPOSES:
            dec_status = "awaiting_approval"
            approval = ApprovalState.AWAITING_APPROVAL
        elif cleaned_answer:
            q_status = QuestionStatus.ANSWERED

    answer_type_val = selected_opt_enum or question.answer_type
    response_record = ClarificationResponse(
        response_id=f"RES-{uuid4().hex[:10].upper()}",
        question_id=question.question_id,
        project_id=question.project_id,
        related_requirement_id=question.related_requirement_id,
        answer_type=answer_type_val,
        decision_option=selected_opt_enum,
        decision_owner=owner,
        response_text=cleaned_answer or None,
        explanatory_note=cleaned_note or None,
        proposal_text=cleaned_proposal or None,
        selected_option=payload.decision_option,
        responded_by=actor_user_id,
        response_source_type=payload.response_source_type,
        provided_by_client_directly=payload.provided_by_client_directly,
        client_confirmation=confirmation_state,
        approval_state=ApprovalState.NOT_APPROVED,
        responded_at=now,
    )

    summary_parts = [p for p in (cleaned_answer, cleaned_proposal, cleaned_note) if p]
    summary_text = summary_parts[0][:160] if summary_parts else payload.decision_option

    updated_question = ClarificationQuestion.model_validate(
        question.model_copy(
            update={
                "status": q_status,
                "selected_decision_option": selected_opt_enum,
                "answer_type": answer_type_val,
                "decision_owner": owner,
                "proposal_text": cleaned_proposal or question.proposal_text,
                "approval_state": approval,
                "client_confirmation": confirmation_state,
                "latest_response_summary": summary_text,
                "response_count": question.response_count + 1,
                "review_status": ReviewStatus.REVIEWED,
                "updated_at": now,
            }
        ).model_dump()
    )

    updated_decision = DecisionRecord.model_validate(
        decision.model_copy(
            update={
                "decision_owner": owner,
                "decision_status": dec_status,
                "selected_option": selected_opt_enum,
                "proposed_solution": cleaned_proposal or decision.proposed_solution,
                "recorded_response": cleaned_answer or decision.recorded_response,
                "recorded_by": actor_user_id,
                "response_source_type": payload.response_source_type,
                "client_confirmation": confirmation_state,
                "approval_state": approval,
                "origin_of_decision": (
                    EvidenceOrigin.CLIENT_DIRECT
                    if payload.provided_by_client_directly
                    and payload.response_source_type == SourceType.CLIENT_ANSWER
                    else EvidenceOrigin.FREELANCER_MEETING_NOTES
                ),
                "review_status": ReviewStatus.REVIEWED,
                "updated_at": now,
            }
        ).model_dump()
    )

    return response_record, updated_question, updated_decision
