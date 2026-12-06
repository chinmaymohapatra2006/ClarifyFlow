"""Server-side orchestration service for Engine 3 answer interpretation and reconciliation."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import status

from app.core.exceptions import AppError
from app.db.base import (
    ProjectRepository,
    RepositoryConflictError,
    RepositoryError,
    RepositoryNotFoundError,
)
from app.db.clarification_store import ClarificationStore
from app.db.reconciliation_store import (
    ReconciliationFlightCoordinator,
    ReconciliationStore,
    SupabaseReconciliationStore,
    get_reconciliation_flight_coordinator,
)
from app.engines.extraction_prep import compute_source_fingerprint
from app.engines.reconciliation import ReconciliationEngine, ReconciliationInput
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
from app.schemas.ambiguity import AmbiguityAnalysisResult
from app.schemas.enums import (
    ApprovalState,
    ClientConfirmationState,
    DecisionOwner,
    QuestionStatus,
    RequirementClassification,
    ReviewStatus,
)
from app.schemas.reconciliation import (
    DraftRequirementRevision,
    ProposalReviewRequest,
    ProposalReviewResult,
    ReconcileQuestionRequest,
    ReconciliationProposal,
    ReconciliationProposalsListResponse,
    ReconciliationRunResult,
    WorkingDraftRequirement,
)
from app.services.ambiguity_service import InMemoryAmbiguityRunStore
from app.services.extraction_service import InMemoryExtractionRunStore


class ReconciliationService:
    """Coordinates authorized answer interpretation, proposals, and safe draft updates."""

    def __init__(
        self,
        *,
        repository: ProjectRepository,
        extraction_run_store: InMemoryExtractionRunStore,
        ambiguity_run_store: InMemoryAmbiguityRunStore,
        clarification_store: ClarificationStore,
        reconciliation_store: ReconciliationStore,
        provider_manager: AIProviderManager,
        flight_coordinator: ReconciliationFlightCoordinator | None = None,
    ) -> None:
        self._repository = repository
        self._extraction_run_store = extraction_run_store
        self._ambiguity_run_store = ambiguity_run_store
        self._clarification_store = clarification_store
        self._reconciliation_store = reconciliation_store
        self._engine = ReconciliationEngine(provider_manager)
        self._flights = flight_coordinator or get_reconciliation_flight_coordinator()

    @property
    def _storage_mode(self) -> str:
        return (
            "supabase"
            if isinstance(self._reconciliation_store, SupabaseReconciliationStore)
            else "memory"
        )

    @staticmethod
    def _map_ai_error(exc: AIInfrastructureError) -> AppError:
        if isinstance(exc, RateLimitExceeded):
            return AppError(
                "Answer reconciliation is temporarily rate-limited. Retry shortly.",
                code=exc.code,
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        if isinstance(
            exc,
            ProviderUnavailable | ProviderTimeout | ProviderNotConfigured | AuthenticationFailure,
        ):
            return AppError(
                "Answer reconciliation is temporarily unavailable. Recorded responses remain safe.",
                code=exc.code,
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if isinstance(exc, UsageLimitExceeded | StructuredOutputValidationFailure):
            return AppError(
                exc.message,
                code=exc.code,
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        if isinstance(exc, ContentBlocked):
            return AppError(
                "Reconciliation was blocked by the AI provider safety filter.",
                code=exc.code,
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        return AppError(
            "Unable to reconcile recorded response right now.",
            code=exc.code,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    @staticmethod
    def _seed_working_drafts(
        project_id: str, analysis: AmbiguityAnalysisResult | None, now: datetime
    ) -> list[WorkingDraftRequirement]:
        if analysis is None:
            return []
        return [
            WorkingDraftRequirement(
                requirement_id=a.requirement_id,
                project_id=project_id,
                title=a.title,
                original_description=a.description,
                draft_description=a.description,
                classification=a.classification,
                scope_type=a.scope_type,
                decision_owner=a.decision_owner,
                approval_state=ApprovalState.NOT_APPROVED,
                review_status=ReviewStatus.PENDING_REVIEW,
                revision=1,
                evidence_ids=[ev.evidence.evidence_id for ev in a.evidence],
                applied_proposal_ids=[],
                updated_at=now,
            )
            for a in analysis.assessments
        ]

    async def reconcile_question(
        self,
        project_id: str,
        question_id: str,
        payload: ReconcileQuestionRequest,
        *,
        owner_id: str,
    ) -> ReconciliationRunResult:
        """Interpret recorded answer(s) for one question and generate reviewable proposals."""
        try:
            project = await self._repository.get_project(project_id, owner_id=owner_id)
        except RepositoryError as exc:
            raise AppError(
                "Unable to load project for reconciliation.",
                code="REPOSITORY_ERROR",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

        if project is None:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        clarification_run = await self._clarification_store.get_latest_run(owner_id, project_id)
        if clarification_run is None:
            raise AppError(
                f"No clarification questions found for project '{project_id}'.",
                code="CLARIFICATIONS_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        current_fp = compute_source_fingerprint(project.sources)
        latest_analysis = await self._ambiguity_run_store.get_latest_run(owner_id, project_id)
        if (
            clarification_run.is_stale
            or clarification_run.source_fingerprint != current_fp
            or project.analysis_stale
            or (
                latest_analysis is not None
                and latest_analysis.analysis_id != clarification_run.analysis_run_id
            )
        ):
            raise AppError(
                "Clarification questions are stale because sources or ambiguity analysis changed. "
                "Refresh analysis before reconciling responses.",
                code="STALE_CLARIFICATIONS",
                status_code=status.HTTP_409_CONFLICT,
            )

        target_question = next(
            (q for q in clarification_run.questions if q.question_id == question_id),
            None,
        )
        if target_question is None:
            raise AppError(
                f"Clarification question '{question_id}' was not found.",
                code="QUESTION_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        q_responses = [r for r in clarification_run.responses if r.question_id == question_id]
        if payload.response_id is not None:
            q_responses = [r for r in q_responses if r.response_id == payload.response_id]
            if not q_responses:
                raise AppError(
                    f"Clarification response '{payload.response_id}' was not found for "
                    f"question '{question_id}'.",
                    code="RESPONSE_NOT_FOUND",
                    status_code=status.HTTP_404_NOT_FOUND,
                )

        if not q_responses:
            raise AppError(
                "Record a clarification response before running reconciliation.",
                code="RESPONSE_REQUIRED",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        response_ids = [r.response_id for r in q_responses]
        response_sig = "|".join(response_ids)

        if not payload.force_reconcile:
            previous = await self._reconciliation_store.get_latest_run_for_question(
                owner_id, project_id, question_id
            )
            if (
                previous is not None
                and not previous.is_stale
                and previous.source_fingerprint == current_fp
                and previous.response_ids == response_ids
            ):
                return previous

        in_flight = self._flights.get_in_flight(owner_id, project_id, question_id, response_sig)
        if in_flight is not None:
            shared = await asyncio.shield(in_flight)
            return shared.model_copy(update={"reused_in_flight": True})

        owner_future = self._flights.register_in_flight(
            owner_id, project_id, question_id, response_sig
        )

        now = datetime.now(UTC)
        try:
            drafts = await self._reconciliation_store.ensure_working_drafts(
                owner_id,
                project_id,
                self._seed_working_drafts(project_id, latest_analysis, now),
            )
        except RepositoryError as exc:
            mapped = AppError(
                "Unable to initialize working draft requirements.",
                code="REPOSITORY_ERROR",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
            if not owner_future.done():
                owner_future.set_exception(mapped)
            raise mapped from exc

        try:
            try:
                output = await self._engine.run(
                    ReconciliationInput(
                        project_id=project_id,
                        project_category=project.category,
                        clarification_run=clarification_run,
                        target_question=target_question,
                        target_responses=q_responses,
                        assessments=latest_analysis.assessments if latest_analysis else [],
                        working_draft_requirements=drafts,
                    )
                )
            except AIInfrastructureError as exc:
                mapped = self._map_ai_error(exc)
                if not owner_future.done():
                    owner_future.set_exception(mapped)
                raise mapped from exc

            run_result = output.to_run_result(
                storage_mode="supabase" if self._storage_mode == "supabase" else "memory"
            )

            post_project = await self._repository.get_project(project_id, owner_id=owner_id)
            if post_project is None:
                missing_err = AppError(
                    f"Project '{project_id}' was deleted while reconciliation was running.",
                    code="PROJECT_NOT_FOUND",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
                if not owner_future.done():
                    owner_future.set_exception(missing_err)
                raise missing_err

            post_fp = compute_source_fingerprint(post_project.sources)
            if post_fp != current_fp or post_project.revision != project.revision:
                stale_props = [
                    p.model_copy(update={"is_stale": True}) for p in run_result.proposals
                ]
                run_result = run_result.model_copy(
                    update={
                        "is_stale": True,
                        "proposals": stale_props,
                        "warnings": list(
                            dict.fromkeys(
                                [
                                    *run_result.warnings,
                                    "Project sources changed while reconciliation was running; "
                                    "proposals marked stale and cannot be applied.",
                                ]
                            )
                        ),
                    }
                )

            try:
                saved_run = await self._reconciliation_store.save_reconciliation_run(
                    owner_id, run_result
                )
            except RepositoryError as exc:
                repo_err = AppError(
                    "Unable to save reconciliation results.",
                    code="REPOSITORY_ERROR",
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )
                if not owner_future.done():
                    owner_future.set_exception(repo_err)
                raise repo_err from exc

            # Sync completeness, follow-ups, and ownership metadata on the question safely
            dec = next(
                (d for d in clarification_run.decisions if d.related_question_id == question_id),
                None,
            )
            if dec is not None:
                eff_owner = (
                    run_result.interpretation.decision_ownership_effect
                    if run_result.interpretation.decision_ownership_effect
                    != DecisionOwner.UNASSIGNED
                    else target_question.decision_owner
                )
                new_status = target_question.status
                if run_result.interpretation.completeness == "deferred":
                    new_status = QuestionStatus.DEFERRED
                elif (
                    eff_owner == DecisionOwner.DEVELOPER_PROPOSES
                    and not target_question.proposal_text
                ):
                    new_status = QuestionStatus.PENDING

                updated_q = target_question.model_copy(
                    update={
                        "answer_completeness": run_result.interpretation.completeness,
                        "follow_up_suggestions": run_result.interpretation.follow_up_questions,
                        "linked_reconciliation_id": run_result.reconciliation_run_id,
                        "decision_owner": eff_owner,
                        "status": new_status,
                        "approval_state": ApprovalState.NOT_APPROVED,
                        "updated_at": datetime.now(UTC),
                    }
                )
                updated_d = dec.model_copy(
                    update={
                        "decision_owner": eff_owner,
                        "decision_status": (
                            "deferred"
                            if eff_owner == DecisionOwner.DECISION_DEFERRED
                            else (
                                "awaiting_proposal"
                                if eff_owner == DecisionOwner.DEVELOPER_PROPOSES
                                and not dec.proposed_solution
                                else dec.decision_status
                            )
                        ),
                        "approval_state": ApprovalState.NOT_APPROVED,
                        "updated_at": datetime.now(UTC),
                    }
                )
                await self._clarification_store.update_question_and_decision(
                    owner_id=owner_id,
                    project_id=project_id,
                    clarification_run_id=clarification_run.clarification_run_id,
                    question=updated_q,
                    decision=updated_d,
                    expected_updated_at=target_question.updated_at,
                )

            if not owner_future.done():
                owner_future.set_result(saved_run)
            return saved_run
        except BaseException as exc:
            if not owner_future.done():
                if isinstance(exc, asyncio.CancelledError):
                    owner_future.cancel()
                else:
                    owner_future.set_exception(exc)
            raise
        finally:
            self._flights.clear_in_flight(owner_id, project_id, question_id, response_sig)

    async def list_project_proposals(
        self, project_id: str, *, owner_id: str
    ) -> ReconciliationProposalsListResponse:
        """Return project reconciliation proposals, draft requirements, and revision log."""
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

        current_fp = compute_source_fingerprint(project.sources)
        latest_analysis = await self._ambiguity_run_store.get_latest_run(owner_id, project_id)
        now = datetime.now(UTC)

        drafts = await self._reconciliation_store.ensure_working_drafts(
            owner_id,
            project_id,
            self._seed_working_drafts(project_id, latest_analysis, now),
        )
        raw_proposals = await self._reconciliation_store.list_proposals(owner_id, project_id)
        revisions = await self._reconciliation_store.list_revisions(owner_id, project_id)
        interpretations = await self._reconciliation_store.list_interpretations(
            owner_id, project_id
        )

        checked_proposals = [
            p.model_copy(
                update={
                    "is_stale": bool(
                        p.is_stale or p.source_fingerprint != current_fp or project.analysis_stale
                    )
                }
            )
            for p in raw_proposals
        ]
        any_stale = bool(project.analysis_stale or any(p.is_stale for p in checked_proposals))
        mode = "supabase" if self._storage_mode == "supabase" else "memory"
        notice = (
            "Persisted in Supabase PostgreSQL with project-owner Row Level Security."
            if mode == "supabase"
            else "Temporary session storage: reconciliation history is not persisted across "
            "backend restarts."
        )
        return ReconciliationProposalsListResponse(
            project_id=project_id,
            is_stale=any_stale,
            source_fingerprint=current_fp,
            proposals=checked_proposals,
            working_draft_requirements=drafts,
            revision_history=revisions,
            interpretations=interpretations,
            storage_mode=mode,
            storage_notice=notice,
        )

    async def get_proposal(
        self, project_id: str, proposal_id: str, *, owner_id: str
    ) -> ReconciliationProposal:
        """Retrieve one authorized reconciliation proposal with live staleness evaluation."""
        project = await self._repository.get_project(project_id, owner_id=owner_id)
        if project is None:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        proposal = await self._reconciliation_store.get_proposal(owner_id, project_id, proposal_id)
        if proposal is None:
            raise AppError(
                f"Reconciliation proposal '{proposal_id}' was not found.",
                code="PROPOSAL_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        current_fp = compute_source_fingerprint(project.sources)
        if proposal.source_fingerprint != current_fp or project.analysis_stale:
            return proposal.model_copy(update={"is_stale": True})
        return proposal

    async def review_proposal(
        self,
        project_id: str,
        proposal_id: str,
        payload: ProposalReviewRequest,
        *,
        owner_id: str,
    ) -> ProposalReviewResult:
        """Apply human review decision (accept_for_draft/reject/defer_review) safely."""
        project = await self._repository.get_project(project_id, owner_id=owner_id)
        if project is None:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        proposal = await self._reconciliation_store.get_proposal(owner_id, project_id, proposal_id)
        if proposal is None:
            raise AppError(
                f"Reconciliation proposal '{proposal_id}' was not found.",
                code="PROPOSAL_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if proposal.revision != payload.expected_revision:
            raise AppError(
                f"Proposal '{proposal_id}' has revision {proposal.revision}, expected "
                f"{payload.expected_revision}. Refresh before retrying.",
                code="REVISION_CONFLICT",
                status_code=status.HTTP_409_CONFLICT,
            )

        current_fp = compute_source_fingerprint(project.sources)
        if proposal.is_stale or proposal.source_fingerprint != current_fp or project.analysis_stale:
            raise AppError(
                "Cannot apply or finalize a stale reconciliation proposal. "
                "Re-run extraction, ambiguity analysis, and reconciliation first.",
                code="STALE_PROPOSAL",
                status_code=status.HTTP_409_CONFLICT,
            )

        if proposal.review_status in {"accepted_for_draft", "rejected"}:
            raise AppError(
                f"Proposal '{proposal_id}' has already been {proposal.review_status}.",
                code="PROPOSAL_ALREADY_FINALIZED",
                status_code=status.HTTP_409_CONFLICT,
            )

        now = datetime.now(UTC)
        next_rev = proposal.revision + 1

        if payload.action == "reject":
            updated_prop = proposal.model_copy(
                update={
                    "review_status": "rejected",
                    "reviewed_by": owner_id,
                    "review_note": payload.review_note,
                    "reviewed_at": now,
                    "applied_to_draft": False,
                    "revision": next_rev,
                    "updated_at": now,
                }
            )
            saved = await self._reconciliation_store.update_proposal_review(
                owner_id=owner_id,
                project_id=project_id,
                proposal=updated_prop,
                expected_revision=payload.expected_revision,
            )
            return ProposalReviewResult(
                proposal=saved,
                updated_requirement=None,
                revision_entry=None,
                message="Proposal rejected. Existing requirements remain unchanged.",
            )

        if payload.action == "defer_review":
            updated_prop = proposal.model_copy(
                update={
                    "review_status": "deferred_review",
                    "reviewed_by": owner_id,
                    "review_note": payload.review_note,
                    "reviewed_at": now,
                    "applied_to_draft": False,
                    "revision": next_rev,
                    "updated_at": now,
                }
            )
            saved = await self._reconciliation_store.update_proposal_review(
                owner_id=owner_id,
                project_id=project_id,
                proposal=updated_prop,
                expected_revision=payload.expected_revision,
            )
            return ProposalReviewResult(
                proposal=saved,
                updated_requirement=None,
                revision_entry=None,
                message="Proposal kept for later review.",
            )

        # Action == "accept_for_draft": apply non-destructive draft update to targeted req ONLY
        target_req_id = proposal.related_requirement_ids[0]
        drafts = await self._reconciliation_store.list_working_drafts(owner_id, project_id)
        target_draft = next(
            (d for d in drafts if d.requirement_id == target_req_id),
            None,
        )
        if target_draft is None:
            raise AppError(
                f"Target requirement '{target_req_id}' does not exist in working drafts.",
                code="REQUIREMENT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if target_draft.revision != proposal.requirement_revision:
            raise AppError(
                f"Requirement '{target_req_id}' has changed concurrently (rev "
                f"{target_draft.revision} vs proposal baseline {proposal.requirement_revision}). "
                "Re-run reconciliation before applying.",
                code="STALE_PROPOSAL",
                status_code=status.HTTP_409_CONFLICT,
            )

        next_classification = target_draft.classification
        next_scope = target_draft.scope_type
        next_approval = ApprovalState.NOT_APPROVED
        if proposal.change_type == "propose_scope_exclusion":
            # Never auto-delete requirement; hold awaiting client confirmation
            next_approval = ApprovalState.AWAITING_APPROVAL
        elif (
            target_draft.classification == RequirementClassification.UNCLEAR
            and proposal.client_confirmation == ClientConfirmationState.CLIENT_STATED
            and proposal.change_type
            in {
                "clarify_requirement",
                "update_description",
                "resolve_missing_decision",
                "narrow_ambiguity",
                "scope_revision",
            }
        ):
            # Promote unclear -> confirmed draft classification without fabricating approval.
            next_classification = RequirementClassification.CONFIRMED

        new_draft_rev = target_draft.revision + 1
        updated_draft = WorkingDraftRequirement.model_validate(
            target_draft.model_copy(
                update={
                    "draft_description": proposal.proposed_value,
                    "classification": next_classification,
                    "scope_type": next_scope,
                    "approval_state": next_approval,
                    "review_status": ReviewStatus.REVIEWED,
                    "revision": new_draft_rev,
                    "applied_proposal_ids": [
                        *target_draft.applied_proposal_ids,
                        proposal.proposal_id,
                    ],
                    "updated_at": now,
                }
            ).model_dump()
        )
        revision_entry = DraftRequirementRevision(
            revision_id=f"REV-{uuid4().hex[:8].upper()}",
            project_id=project_id,
            requirement_id=target_req_id,
            proposal_id=proposal.proposal_id,
            response_id=proposal.response_id,
            revision=new_draft_rev,
            previous_description=target_draft.draft_description,
            updated_description=proposal.proposed_value,
            previous_classification=target_draft.classification,
            updated_classification=next_classification,
            previous_scope_type=target_draft.scope_type,
            updated_scope_type=next_scope,
            approval_state=ApprovalState.NOT_APPROVED,
            applied_by=owner_id,
            applied_at=now,
        )
        updated_prop = proposal.model_copy(
            update={
                "review_status": "accepted_for_draft",
                "reviewed_by": owner_id,
                "review_note": payload.review_note,
                "reviewed_at": now,
                "applied_to_draft": True,
                "applied_at": now,
                "approval_state": ApprovalState.NOT_APPROVED,
                "revision": next_rev,
                "updated_at": now,
            }
        )

        try:
            saved = await self._reconciliation_store.update_proposal_review(
                owner_id=owner_id,
                project_id=project_id,
                proposal=updated_prop,
                expected_revision=payload.expected_revision,
                updated_draft=updated_draft,
                expected_draft_revision=target_draft.revision,
                revision_entry=revision_entry,
            )
        except RepositoryNotFoundError as exc:
            raise AppError(str(exc), code="PROPOSAL_NOT_FOUND", status_code=404) from exc
        except RepositoryConflictError as exc:
            raise AppError(str(exc), code="REVISION_CONFLICT", status_code=409) from exc
        except RepositoryError as exc:
            raise AppError(
                "Unable to persist draft proposal update.",
                code="REPOSITORY_ERROR",
                status_code=500,
            ) from exc

        return ProposalReviewResult(
            proposal=saved,
            updated_requirement=updated_draft,
            revision_entry=revision_entry,
            message=(
                "Accepted correction into working draft (original source preserved; "
                "client approval still required separately)."
            ),
        )
