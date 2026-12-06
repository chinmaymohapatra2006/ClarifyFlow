"""Server-side orchestration service for Engine 3 question generation, ownership, and responses."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from fastapi import status

from app.core.exceptions import AppError
from app.db.base import (
    ProjectRepository,
    RepositoryConflictError,
    RepositoryError,
    RepositoryNotFoundError,
)
from app.db.clarification_store import (
    ClarificationFlightCoordinator,
    ClarificationStore,
    SupabaseClarificationStore,
    get_clarification_flight_coordinator,
)
from app.engines.clarification import ClarificationInput, ClarificationIntelligenceEngine
from app.engines.clarification_ownership import apply_question_update, record_question_response
from app.engines.extraction_prep import compute_source_fingerprint
from app.providers.errors import (
    AIInfrastructureError,
    AuthenticationFailure,
    ContentBlocked,
    ProviderNotConfigured,
    ProviderTimeout,
    ProviderUnavailable,
    RateLimitExceeded,
    StructuredOutputValidationFailure,
    UsageLimitExceeded,
)
from app.providers.manager import AIProviderManager
from app.schemas.ambiguity import build_engine3_handoff
from app.schemas.clarification import (
    ClarificationQuestion,
    ClarificationQuestionDetailResponse,
    ClarificationQuestionUpdateRequest,
    ClarificationResponseCreateRequest,
    ClarificationResponseSubmitResult,
    ClarificationRunResult,
)
from app.schemas.decision import ClarificationResponse, DecisionRecord
from app.schemas.enums import QuestionStatus
from app.services.ambiguity_service import InMemoryAmbiguityRunStore
from app.services.extraction_service import InMemoryExtractionRunStore


def _mark_clarification_stale(
    run: ClarificationRunResult, warning: str | None = None
) -> ClarificationRunResult:
    warnings = list(run.warnings)
    if warning:
        warnings = list(dict.fromkeys([*warnings, warning]))
    return run.model_copy(
        update={
            "is_stale": True,
            "generation_status": "stale",
            "warnings": warnings,
        }
    )


class ClarificationService:
    """Coordinates authorized Engine 3 generation, review updates, and response capture."""

    def __init__(
        self,
        *,
        repository: ProjectRepository,
        extraction_run_store: InMemoryExtractionRunStore,
        ambiguity_run_store: InMemoryAmbiguityRunStore,
        clarification_store: ClarificationStore,
        provider_manager: AIProviderManager,
        flight_coordinator: ClarificationFlightCoordinator | None = None,
    ) -> None:
        self._repository = repository
        self._extraction_run_store = extraction_run_store
        self._ambiguity_run_store = ambiguity_run_store
        self._clarification_store = clarification_store
        self._engine = ClarificationIntelligenceEngine(provider_manager)
        self._flights = flight_coordinator or get_clarification_flight_coordinator()

    @property
    def _storage_mode(self) -> str:
        return (
            "supabase"
            if isinstance(self._clarification_store, SupabaseClarificationStore)
            else "memory"
        )

    @staticmethod
    def _map_ai_error(exc: AIInfrastructureError) -> AppError:
        if isinstance(exc, RateLimitExceeded):
            return AppError(
                "Clarification generation is temporarily rate-limited. Retry shortly.",
                code=exc.code,
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        if isinstance(
            exc,
            ProviderUnavailable | ProviderTimeout | ProviderNotConfigured | AuthenticationFailure,
        ):
            return AppError(
                "Clarification generation is temporarily unavailable. "
                "Your project information and previous analyses remain intact.",
                code=exc.code,
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if isinstance(exc, UsageLimitExceeded):
            return AppError(
                exc.message,
                code=exc.code,
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        if isinstance(exc, StructuredOutputValidationFailure):
            return AppError(
                "The AI provider returned malformed clarification output. "
                "Retry or check provider configuration.",
                code=exc.code,
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        if isinstance(exc, ContentBlocked):
            return AppError(
                "Clarification generation was blocked by the AI provider safety filter.",
                code=exc.code,
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        return AppError(
            "Unable to generate clarification questions right now.",
            code=exc.code,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    async def generate_for_project(
        self,
        project_id: str,
        *,
        owner_id: str,
        max_questions: int = 10,
        force_regenerate: bool = False,
    ) -> ClarificationRunResult:
        """Validate latest Engine 2 run, execute Engine 3, and store results safely."""
        try:
            project = await self._repository.get_project(project_id, owner_id=owner_id)
        except RepositoryError as exc:
            raise AppError(
                "Unable to load project for clarification generation.",
                code="REPOSITORY_ERROR",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

        if project is None:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        latest_analysis = await self._ambiguity_run_store.get_latest_run(owner_id, project_id)
        if latest_analysis is None:
            raise AppError(
                "Run ambiguity analysis (Engine 2) before generating clarification questions.",
                code="AMBIGUITY_ANALYSIS_REQUIRED",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        current_fp = compute_source_fingerprint(project.sources)
        latest_extraction = await self._extraction_run_store.get_latest_run(owner_id, project_id)
        if (
            latest_analysis.is_stale
            or latest_analysis.source_fingerprint != current_fp
            or project.analysis_stale
            or (
                latest_extraction is not None
                and latest_extraction.run_id != latest_analysis.extraction_run_id
            )
        ):
            raise AppError(
                "Ambiguity analysis results are stale relative to current sources. "
                "Re-run extraction and ambiguity analysis before generating questions.",
                code="STALE_AMBIGUITY_INPUT",
                status_code=status.HTTP_409_CONFLICT,
            )

        previous_run = await self._clarification_store.get_latest_run(owner_id, project_id)
        if (
            not force_regenerate
            and previous_run is not None
            and not previous_run.is_stale
            and previous_run.analysis_run_id == latest_analysis.analysis_id
            and previous_run.source_fingerprint == current_fp
            and previous_run.max_questions_limit == max_questions
        ):
            return previous_run

        in_flight = self._flights.get_in_flight(
            owner_id, project_id, latest_analysis.analysis_id, current_fp
        )
        if in_flight is not None:
            shared = await asyncio.shield(in_flight)
            return shared.model_copy(update={"reused_in_flight": True})

        owner_future = self._flights.register_in_flight(
            owner_id, project_id, latest_analysis.analysis_id, current_fp
        )

        handoff = build_engine3_handoff(latest_analysis)

        # Preserve already-deferred issues if regenerating on the same analysis context
        prior_deferred_issue_ids: list[str] = []
        if previous_run is not None:
            for prev_q in previous_run.questions:
                if prev_q.status == QuestionStatus.DEFERRED:
                    prior_deferred_issue_ids.extend(prev_q.related_issue_ids)

        try:
            try:
                output = await self._engine.run(
                    ClarificationInput(
                        project_id=project.project_id,
                        project_category=project.category,
                        ambiguity_handoff=handoff,
                        max_questions=max_questions,
                        deferred_issue_ids=list(dict.fromkeys(prior_deferred_issue_ids)),
                    )
                )
            except AIInfrastructureError as exc:
                mapped = self._map_ai_error(exc)
                if not owner_future.done():
                    owner_future.set_exception(mapped)
                raise mapped from exc

            result = output.to_run_result(
                storage_mode="supabase" if self._storage_mode == "supabase" else "memory"
            )

            # Never discard recorded responses or manual question wording edits on regeneration
            if previous_run is not None and (
                previous_run.responses
                or any(
                    q.original_question_text and q.question_text != q.original_question_text
                    for q in previous_run.questions
                )
            ):
                result = self._carry_forward_human_records(previous_run, result)

            post_project = await self._repository.get_project(project_id, owner_id=owner_id)
            if post_project is None:
                missing_err = AppError(
                    f"Project '{project_id}' was deleted while generation was running.",
                    code="PROJECT_NOT_FOUND",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
                if not owner_future.done():
                    owner_future.set_exception(missing_err)
                raise missing_err

            post_fp = compute_source_fingerprint(post_project.sources)
            if post_fp != current_fp or post_project.revision != project.revision:
                result = _mark_clarification_stale(
                    result,
                    "Project sources were modified while clarification generation was running. "
                    "Re-run extraction, ambiguity analysis, and clarification generation.",
                )

            try:
                saved = await self._clarification_store.save_run(owner_id, result)
            except RepositoryError as exc:
                repo_err = AppError(
                    "Unable to persist generated clarification questions.",
                    code="REPOSITORY_ERROR",
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )
                if not owner_future.done():
                    owner_future.set_exception(repo_err)
                raise repo_err from exc

            if not owner_future.done():
                owner_future.set_result(saved)
            return saved
        except BaseException as exc:
            if not owner_future.done():
                if isinstance(exc, asyncio.CancelledError):
                    owner_future.cancel()
                else:
                    owner_future.set_exception(exc)
            raise
        finally:
            self._flights.clear_in_flight(
                owner_id, project_id, latest_analysis.analysis_id, current_fp
            )

    @staticmethod
    def _carry_forward_human_records(
        previous_run: ClarificationRunResult, new_run: ClarificationRunResult
    ) -> ClarificationRunResult:
        """Preserve human-edited question wording and prior recorded responses when regenerating."""
        prev_q_by_typed_key = {
            (q.related_requirement_id, q.question_type, q.question_group): q
            for q in previous_run.questions
        }
        prev_q_by_req = {q.related_requirement_id: q for q in previous_run.questions}
        prev_resp_by_qid: dict[str, list[ClarificationResponse]] = {}
        prev_resp_by_req: dict[str, list[ClarificationResponse]] = {}
        for resp in previous_run.responses:
            prev_resp_by_qid.setdefault(resp.question_id, []).append(resp)
            prev_resp_by_req.setdefault(resp.related_requirement_id, []).append(resp)

        updated_questions: list[ClarificationQuestion] = []
        carried_responses: list[ClarificationResponse] = []
        claimed_resp_ids: set[str] = set()

        for q in new_run.questions:
            matched_prev_q = prev_q_by_typed_key.get(
                (q.related_requirement_id, q.question_type, q.question_group)
            )
            if matched_prev_q is None and q.related_issue_ids:
                q_issues = set(q.related_issue_ids)
                matched_prev_q = next(
                    (
                        pq
                        for pq in previous_run.questions
                        if q_issues & set(pq.related_issue_ids)
                    ),
                    None,
                )
            if matched_prev_q is None:
                matched_prev_q = prev_q_by_req.get(q.related_requirement_id)

            raw_resps = (
                prev_resp_by_qid.get(matched_prev_q.question_id, [])
                if matched_prev_q is not None
                else prev_resp_by_req.get(q.related_requirement_id, [])
            )
            req_responses = [
                r.model_copy(update={"question_id": q.question_id})
                for r in raw_resps
                if r.response_id not in claimed_resp_ids
            ]
            claimed_resp_ids.update(r.response_id for r in req_responses)
            carried_responses.extend(req_responses)
            updates: dict[str, object] = {}
            if (
                matched_prev_q is not None
                and matched_prev_q.original_question_text
                and matched_prev_q.question_text != matched_prev_q.original_question_text
            ):
                updates["question_text"] = matched_prev_q.question_text
                updates["ready_to_share"] = matched_prev_q.ready_to_share
            if req_responses:
                latest_r = req_responses[-1]
                updates["response_count"] = len(req_responses)
                updates["latest_response_summary"] = (
                    latest_r.response_text or latest_r.proposal_text or latest_r.selected_option
                )
            updated_questions.append(q.model_copy(update=updates) if updates else q)

        if not carried_responses and not any(
            q.question_text != q.original_question_text for q in updated_questions
        ):
            return new_run

        return new_run.model_copy(
            update={
                "questions": updated_questions,
                "responses": carried_responses,
                "warnings": list(
                    dict.fromkeys(
                        [
                            *new_run.warnings,
                            "Preserved prior recorded clarification responses/wording edits.",
                        ]
                    )
                ),
            }
        )

    async def get_latest_clarifications(
        self,
        project_id: str,
        *,
        owner_id: str,
    ) -> ClarificationRunResult:
        """Return latest Engine 3 run with live source/analysis staleness checks."""
        try:
            project = await self._repository.get_project(project_id, owner_id=owner_id)
        except RepositoryError as exc:
            raise AppError(
                "Unable to verify project access.",
                code="REPOSITORY_ERROR",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

        if project is None:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        run = await self._clarification_store.get_latest_run(owner_id, project_id)
        if run is None:
            raise AppError(
                f"No clarification questions found for project '{project_id}'.",
                code="CLARIFICATIONS_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        current_fp = compute_source_fingerprint(project.sources)
        latest_analysis = await self._ambiguity_run_store.get_latest_run(owner_id, project_id)
        if (
            run.is_stale
            or run.source_fingerprint != current_fp
            or project.analysis_stale
            or (
                latest_analysis is not None
                and latest_analysis.analysis_id != run.analysis_run_id
            )
        ):
            return _mark_clarification_stale(
                run,
                "Project sources or ambiguity analysis changed after these questions "
                "were generated.",
            )

        return run

    async def get_question_detail(
        self,
        project_id: str,
        question_id: str,
        *,
        owner_id: str,
    ) -> ClarificationQuestionDetailResponse:
        """Inspect one question, its linked DecisionRecord, and response history."""
        run = await self.get_latest_clarifications(project_id, owner_id=owner_id)
        question = next((q for q in run.questions if q.question_id == question_id), None)
        if question is None:
            raise AppError(
                f"Clarification question '{question_id}' was not found.",
                code="QUESTION_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        decision = next(
            (d for d in run.decisions if d.related_question_id == question_id),
            None,
        )
        responses = [r for r in run.responses if r.question_id == question_id]
        return ClarificationQuestionDetailResponse(
            question=question,
            decision=decision,
            responses=responses,
        )

    @staticmethod
    def _resolve_question_and_decision(
        run: ClarificationRunResult, question_id: str
    ) -> tuple[ClarificationQuestion, DecisionRecord]:
        question = next((q for q in run.questions if q.question_id == question_id), None)
        if question is None:
            raise AppError(
                f"Clarification question '{question_id}' was not found.",
                code="QUESTION_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        decision = next(
            (d for d in run.decisions if d.related_question_id == question_id),
            None,
        )
        if decision is None:
            now = datetime.now(UTC)
            decision = DecisionRecord(
                decision_id=f"DEC-{question_id}",
                project_id=run.project_id,
                related_question_id=question_id,
                requirement_id=question.related_requirement_id,
                decision_owner=question.decision_owner,
                decision_status="unresolved",
                approval_state=question.approval_state,
                created_at=now,
                updated_at=now,
            )
        return question, decision

    async def update_question(
        self,
        project_id: str,
        question_id: str,
        payload: ClarificationQuestionUpdateRequest,
        *,
        owner_id: str,
    ) -> ClarificationQuestionDetailResponse:
        """Update permitted wording/review/ownership state without granting auto-approval."""
        run = await self.get_latest_clarifications(project_id, owner_id=owner_id)
        question, decision = self._resolve_question_and_decision(run, question_id)

        updated_question, updated_decision = apply_question_update(
            question=question,
            decision=decision,
            payload=payload,
            actor_user_id=owner_id,
        )

        try:
            await self._clarification_store.update_question_and_decision(
                owner_id=owner_id,
                project_id=project_id,
                clarification_run_id=run.clarification_run_id,
                question=updated_question,
                decision=updated_decision,
                expected_updated_at=question.updated_at,
            )
        except RepositoryNotFoundError as exc:
            raise AppError(
                f"Clarification question '{question_id}' was not found.",
                code="QUESTION_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            ) from exc
        except RepositoryConflictError as exc:
            raise AppError(str(exc), code="REVISION_CONFLICT", status_code=409) from exc
        except RepositoryError as exc:
            raise AppError(
                "Unable to update clarification question.",
                code="REPOSITORY_ERROR",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

        responses = [r for r in run.responses if r.question_id == question_id]
        return ClarificationQuestionDetailResponse(
            question=updated_question,
            decision=updated_decision,
            responses=responses,
        )

    async def submit_response(
        self,
        project_id: str,
        question_id: str,
        payload: ClarificationResponseCreateRequest,
        *,
        owner_id: str,
    ) -> ClarificationResponseSubmitResult:
        """Record an answer/decision choice with provenance while preserving scope & approval."""
        run = await self.get_latest_clarifications(project_id, owner_id=owner_id)
        question, decision = self._resolve_question_and_decision(run, question_id)

        response_record, updated_question, updated_decision = record_question_response(
            question=question,
            decision=decision,
            payload=payload,
            actor_user_id=owner_id,
        )

        try:
            await self._clarification_store.append_response_and_update(
                owner_id=owner_id,
                project_id=project_id,
                clarification_run_id=run.clarification_run_id,
                response=response_record,
                question=updated_question,
                decision=updated_decision,
                expected_updated_at=question.updated_at,
            )
        except RepositoryNotFoundError as exc:
            raise AppError(
                f"Clarification question '{question_id}' was not found.",
                code="QUESTION_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            ) from exc
        except RepositoryConflictError as exc:
            raise AppError(str(exc), code="REVISION_CONFLICT", status_code=409) from exc
        except RepositoryError as exc:
            raise AppError(
                "Unable to save clarification response.",
                code="REPOSITORY_ERROR",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

        msg = (
            "Clarification response recorded (awaiting client verification)."
            if not response_record.provided_by_client_directly
            else "Client response recorded for later review."
        )
        return ClarificationResponseSubmitResult(
            response=response_record,
            question=updated_question,
            decision=updated_decision,
            message=msg,
        )
