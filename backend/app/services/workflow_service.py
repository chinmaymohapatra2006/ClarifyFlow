"""Centralized server-authoritative workflow orchestrator across Engines 1-4 (Prompt 16)."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from fastapi import status

from app.core.categories import DEFAULT_CATEGORIES
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.db.base import ProjectRepository, RepositoryError, RepositoryUnavailableError
from app.db.brief_store import BriefStore
from app.db.clarification_store import ClarificationStore
from app.db.reconciliation_store import ReconciliationStore
from app.engines.extraction_prep import compute_source_fingerprint
from app.orchestration.workflow_ledger import (
    WorkflowLedger,
    get_in_memory_workflow_ledger,
    validate_stage_transition,
)
from app.schemas.brief import BriefGenerateRequest
from app.schemas.enums import (
    ApprovalState,
    QuestionStatus,
    RequirementClassification,
    ReviewStatus,
    WorkflowStatus,
)
from app.schemas.workflow import (
    INVALIDATION_MAP,
    STAGE_DEPENDENCY_GRAPH,
    STAGE_LABELS,
    ExecutableWorkflowStageId,
    WorkflowNextAction,
    WorkflowRunRecord,
    WorkflowRunStepRequest,
    WorkflowRunStepResult,
    WorkflowStageId,
    WorkflowStageState,
    WorkflowStageStatus,
    WorkflowStatusResponse,
)
from app.services.ambiguity_service import AmbiguityRunStore
from app.services.extraction_service import ExtractionRunStore
from app.services.source_validation import validate_source_record

if TYPE_CHECKING:
    from app.services.ambiguity_service import AmbiguityService
    from app.services.brief_service import BriefService
    from app.services.clarification_service import ClarificationService
    from app.services.extraction_service import ExtractionService

logger = logging.getLogger(__name__)


_STAGE_IN_FLIGHT: dict[
    tuple[str, str, str, str, int, bool, bool],
    asyncio.Future[tuple[str | None, object]],
] = {}


def _consume_stage_exc(fut: asyncio.Future[tuple[str | None, object]]) -> None:
    if not fut.cancelled():
        fut.exception()


class WorkflowService:
    """Authoritative orchestrator validating readiness, dependencies, transitions, and runs."""

    def __init__(
        self,
        *,
        repository: ProjectRepository,
        extraction_run_store: ExtractionRunStore,
        ambiguity_run_store: AmbiguityRunStore,
        clarification_store: ClarificationStore,
        reconciliation_store: ReconciliationStore,
        brief_store: BriefStore,
        extraction_service: ExtractionService | None = None,
        ambiguity_service: AmbiguityService | None = None,
        clarification_service: ClarificationService | None = None,
        brief_service: BriefService | None = None,
        ledger: WorkflowLedger | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._repository = repository
        self._extraction_run_store = extraction_run_store
        self._ambiguity_run_store = ambiguity_run_store
        self._clarification_store = clarification_store
        self._reconciliation_store = reconciliation_store
        self._brief_store = brief_store
        self._extraction_service = extraction_service
        self._ambiguity_service = ambiguity_service
        self._clarification_service = clarification_service
        self._brief_service = brief_service
        self._ledger = ledger or get_in_memory_workflow_ledger()
        self._settings = settings or get_settings()

    @staticmethod
    def _map_repo_error(exc: RepositoryError) -> AppError:
        if isinstance(exc, RepositoryUnavailableError):
            return AppError(
                "Database service is temporarily unavailable.",
                code="DATABASE_UNAVAILABLE",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return AppError(
            "Unable to load project workflow state.",
            code="REPOSITORY_ERROR",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    @staticmethod
    def _latest_failed_for_stage(
        runs: list[WorkflowRunRecord],
        stage: WorkflowStageId,
        current_fp: str,
        completed_at: datetime | None,
        upstream_run_id: str | None = None,
    ) -> WorkflowRunRecord | None:
        for item in runs:
            if item.stage != stage or item.status != "failed":
                continue
            if item.source_fingerprint and item.source_fingerprint != current_fp:
                continue
            if upstream_run_id and item.upstream_run_id and item.upstream_run_id != upstream_run_id:
                continue
            if completed_at is not None and item.started_at <= completed_at:
                return None
            return item
        return None

    async def evaluate_workflow_status(
        self, project_id: str, *, owner_id: str
    ) -> WorkflowStatusResponse:
        """Compute authoritative cross-engine workflow state without triggering AI calls."""
        try:
            project = await self._repository.get_project(project_id, owner_id=owner_id)
        except RepositoryError as exc:
            raise self._map_repo_error(exc) from exc

        if project is None:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        current_fp = compute_source_fingerprint(project.sources)
        latest_ext = await self._extraction_run_store.get_latest_run(owner_id, project_id)
        latest_amb = await self._ambiguity_run_store.get_latest_run(owner_id, project_id)
        latest_clar = await self._clarification_store.get_latest_run(owner_id, project_id)
        drafts = await self._reconciliation_store.list_working_drafts(owner_id, project_id)
        proposals = await self._reconciliation_store.list_proposals(owner_id, project_id)
        briefs = await self._brief_store.list_briefs(owner_id, project_id)
        latest_brief = briefs[0] if briefs else None

        active_op = await self._ledger.get_active_operation(
            owner_id=owner_id, project_id=project_id
        )
        recent_runs = await self._ledger.get_recent_runs(owner_id=owner_id, project_id=project_id)
        active_stage = active_op[0] if active_op is not None else None

        # --- Stage 1: Intake ---
        intake_errors: list[str] = []
        if not project.title.strip():
            intake_errors.append("Project title is required.")
        if project.category not in DEFAULT_CATEGORIES:
            intake_errors.append("Valid project category is required.")
        if not project.sources:
            intake_errors.append("Add at least one client source.")
        for src in project.sources:
            if src.project_id != project_id or not validate_source_record(src).is_valid:
                intake_errors.append(f"Source '{src.title}' failed validation.")

        ext_matches_fp = (
            latest_ext is not None
            and latest_ext.project_id == project_id
            and latest_ext.source_fingerprint == current_fp
            and not latest_ext.is_stale
        )

        intake_valid = len(intake_errors) == 0
        intake_completed = intake_valid and (
            project.workflow_status
            in {
                WorkflowStatus.READY_FOR_ANALYSIS,
                WorkflowStatus.ANALYSIS_PENDING,
                WorkflowStatus.ANALYSIS_COMPLETED,
                WorkflowStatus.HUMAN_REVIEW_PENDING,
                WorkflowStatus.CLARIFICATION_PENDING,
                WorkflowStatus.DRAFT_BRIEF_AVAILABLE,
                WorkflowStatus.BRIEF_REVIEWED,
            }
            or ext_matches_fp
        )
        intake_status: WorkflowStageStatus = (
            "completed"
            if intake_completed
            else ("ready" if intake_valid else "not_started")
        )
        intake_actions: list[WorkflowNextAction] = []
        if not intake_valid:
            intake_actions.append(
                WorkflowNextAction(
                    action_id="add_sources",
                    label="Add Project Details & Sources",
                    description="Provide a valid title and at least one client message or note.",
                    target_stage="intake",
                    tab_id="capture",
                    is_recommended=True,
                )
            )
        elif not intake_completed:
            intake_actions.append(
                WorkflowNextAction(
                    action_id="complete_intake",
                    label="Complete Intake Review",
                    description="Validate captured sources and mark project ready for extraction.",
                    target_stage="intake",
                    tab_id="review",
                    endpoint=f"/api/projects/{project_id}/intake/complete",
                    method="POST",
                    is_recommended=False,
                )
            )

        intake_state = WorkflowStageState(
            stage="intake",
            label=STAGE_LABELS["intake"],
            status=intake_status,
            ready=intake_valid,
            blocked_reasons=intake_errors,
            prerequisite_stages=[],
            item_count=len(project.sources),
            next_actions=intake_actions,
        )

        # --- Stage 2: Requirement Extraction (Engine 1) ---
        ext_valid = ext_matches_fp and not project.analysis_stale
        ext_stale = latest_ext is not None and not ext_valid
        ext_failed = self._latest_failed_for_stage(
            recent_runs,
            "extraction",
            current_fp,
            latest_ext.created_at if ext_valid and latest_ext else None,
        )
        ext_status: WorkflowStageStatus
        ext_blocked: list[str] = []
        if active_stage == "extraction":
            ext_status = "running"
        elif not intake_valid:
            ext_status = "blocked"
            ext_blocked = list(intake_errors)
        elif ext_valid:
            ext_status = "completed"
        elif ext_stale:
            ext_status = "stale"
        elif ext_failed is not None:
            ext_status = "failed"
        else:
            ext_status = "ready"

        ext_actions: list[WorkflowNextAction] = []
        if ext_status in {"ready", "stale", "failed"}:
            ext_actions.append(
                WorkflowNextAction(
                    action_id="run_extraction",
                    label=(
                        "Retry Requirement Extraction"
                        if ext_status == "failed"
                        else (
                            "Re-run Requirement Extraction"
                            if ext_status == "stale"
                            else "Extract Requirements"
                        )
                    ),
                    description=(
                        "Extract verified evidence-linked requirements from current sources."
                    ),
                    target_stage="extraction",
                    tab_id="extract",
                    endpoint=f"/api/projects/{project_id}/extract",
                    method="POST",
                    requires_ai=True,
                    is_recommended=True,
                )
            )

        ext_state = WorkflowStageState(
            stage="extraction",
            label=STAGE_LABELS["extraction"],
            status=ext_status,
            ready=intake_valid and active_stage != "extraction",
            is_running=active_stage == "extraction",
            is_stale=ext_stale,
            current_run_id=latest_ext.run_id if ext_valid and latest_ext else None,
            latest_attempt_status=ext_failed.status if ext_failed else (ext_status),
            blocked_reasons=ext_blocked,
            prerequisite_stages=list(STAGE_DEPENDENCY_GRAPH["extraction"]),
            last_error_code=ext_failed.error_code if ext_failed else None,
            last_error_message=ext_failed.error_message if ext_failed else None,
            completed_at=latest_ext.created_at if latest_ext else None,
            item_count=len(latest_ext.candidates) if latest_ext else 0,
            next_actions=ext_actions,
        )

        # --- Stage 3: Ambiguity Analysis (Engine 2) ---
        amb_valid = (
            ext_valid
            and latest_ext is not None
            and latest_amb is not None
            and latest_amb.project_id == project_id
            and latest_amb.extraction_run_id == latest_ext.run_id
            and latest_amb.source_fingerprint == current_fp
            and not latest_amb.is_stale
        )
        amb_stale = latest_amb is not None and not amb_valid
        has_candidates = bool(ext_valid and latest_ext and latest_ext.candidates)
        amb_failed = self._latest_failed_for_stage(
            recent_runs,
            "analysis",
            current_fp,
            latest_amb.created_at if amb_valid and latest_amb else None,
            upstream_run_id=latest_ext.run_id if ext_valid and latest_ext else None,
        )
        amb_blocked: list[str] = []
        if active_stage == "analysis":
            amb_status: WorkflowStageStatus = "running"
        elif not ext_valid:
            amb_status = "stale" if amb_stale else "blocked"
            amb_blocked = [
                "Extracted requirements are stale; re-run Engine 1 first."
                if ext_stale
                else "Complete Requirement Extraction (Engine 1) first."
            ]
        elif not has_candidates:
            amb_status = "blocked"
            amb_blocked = ["Cannot analyze ambiguity without extracted requirement candidates."]
        elif amb_valid:
            amb_status = "completed"
        elif amb_stale:
            amb_status = "stale"
        elif amb_failed is not None:
            amb_status = "failed"
        else:
            amb_status = "ready"

        amb_actions: list[WorkflowNextAction] = []
        if amb_status in {"ready", "failed"} or (amb_status == "stale" and ext_valid):
            amb_actions.append(
                WorkflowNextAction(
                    action_id="run_analysis",
                    label=(
                        "Retry Ambiguity Analysis"
                        if amb_status == "failed"
                        else (
                            "Re-run Ambiguity Analysis"
                            if amb_status == "stale"
                            else "Analyze Ambiguity"
                        )
                    ),
                    description="Classify Confirmed vs Unclear/Missing scope and conflicts.",
                    target_stage="analysis",
                    tab_id="ambiguity",
                    endpoint=f"/api/projects/{project_id}/analyze-ambiguity",
                    method="POST",
                    requires_ai=True,
                    is_recommended=True,
                )
            )

        amb_state = WorkflowStageState(
            stage="analysis",
            label=STAGE_LABELS["analysis"],
            status=amb_status,
            ready=ext_valid and has_candidates and active_stage != "analysis",
            is_running=active_stage == "analysis",
            is_stale=amb_stale,
            current_run_id=latest_amb.analysis_id if amb_valid and latest_amb else None,
            latest_attempt_status=amb_failed.status if amb_failed else amb_status,
            blocked_reasons=amb_blocked,
            prerequisite_stages=list(STAGE_DEPENDENCY_GRAPH["analysis"]),
            prerequisite_run_ids=(
                {"extraction": latest_ext.run_id} if ext_valid and latest_ext else {}
            ),
            last_error_code=amb_failed.error_code if amb_failed else None,
            last_error_message=amb_failed.error_message if amb_failed else None,
            completed_at=latest_amb.created_at if latest_amb else None,
            item_count=len(latest_amb.assessments) if latest_amb else 0,
            next_actions=amb_actions,
        )

        # --- Stage 4: Clarification Generation (Engine 3) ---
        unresolved_count = 0
        if amb_valid and latest_amb is not None:
            unresolved_count = (
                len(latest_amb.missing_decisions)
                + len(latest_amb.conflicts)
                + sum(
                    1
                    for a in latest_amb.assessments
                    if a.classification != RequirementClassification.CONFIRMED
                )
            )
        zero_issues_outcome = bool(amb_valid and unresolved_count == 0)

        clar_valid = (
            amb_valid
            and latest_amb is not None
            and latest_clar is not None
            and latest_clar.project_id == project_id
            and latest_clar.analysis_run_id == latest_amb.analysis_id
            and latest_clar.source_fingerprint == current_fp
            and not latest_clar.is_stale
        )
        clar_stale = latest_clar is not None and not clar_valid
        clar_failed = self._latest_failed_for_stage(
            recent_runs,
            "clarification_generation",
            current_fp,
            latest_clar.updated_at if clar_valid and latest_clar else None,
            upstream_run_id=latest_amb.analysis_id if amb_valid and latest_amb else None,
        )
        clar_blocked: list[str] = []
        if active_stage == "clarification_generation":
            clar_status: WorkflowStageStatus = "running"
        elif not amb_valid:
            clar_status = "stale" if clar_stale else "blocked"
            clar_blocked = [
                "Ambiguity analysis is stale; re-run Engine 2 first."
                if amb_stale
                else "Complete Ambiguity Analysis (Engine 2) first."
            ]
        elif clar_valid:
            clar_status = "completed"
        elif clar_stale:
            clar_status = "stale"
        elif clar_failed is not None:
            clar_status = "failed"
        else:
            clar_status = "ready"

        clar_actions: list[WorkflowNextAction] = []
        if clar_status in {"ready", "failed"} or (clar_status == "stale" and amb_valid):
            clar_actions.append(
                WorkflowNextAction(
                    action_id="run_clarifications",
                    label=(
                        "Retry Question Generation"
                        if clar_status == "failed"
                        else (
                            "Check for Zero Needed Questions"
                            if zero_issues_outcome
                            else "Generate Clarification Questions"
                        )
                    ),
                    description=(
                        "Confirm zero clarification questions are required for clear scope."
                        if zero_issues_outcome
                        else "Turn unresolved ambiguities & conflicts into prioritized questions."
                    ),
                    target_stage="clarification_generation",
                    tab_id="clarifications",
                    endpoint=f"/api/projects/{project_id}/clarifications/generate",
                    method="POST",
                    requires_ai=True,
                    is_recommended=not zero_issues_outcome,
                )
            )

        clar_notes: list[str] = []
        if zero_issues_outcome:
            clar_notes.append(
                "Ambiguity analysis found zero unresolved issues; zero-question outcome valid."
            )

        clar_state = WorkflowStageState(
            stage="clarification_generation",
            label=STAGE_LABELS["clarification_generation"],
            status=clar_status,
            ready=amb_valid and active_stage != "clarification_generation",
            is_running=active_stage == "clarification_generation",
            is_stale=clar_stale,
            current_run_id=(
                latest_clar.clarification_run_id if clar_valid and latest_clar else None
            ),
            latest_attempt_status=clar_failed.status if clar_failed else clar_status,
            blocked_reasons=clar_blocked,
            prerequisite_stages=list(STAGE_DEPENDENCY_GRAPH["clarification_generation"]),
            prerequisite_run_ids=(
                {"analysis": latest_amb.analysis_id} if amb_valid and latest_amb else {}
            ),
            last_error_code=clar_failed.error_code if clar_failed else None,
            last_error_message=clar_failed.error_message if clar_failed else None,
            completed_at=latest_clar.updated_at if latest_clar else None,
            item_count=len(latest_clar.questions) if latest_clar else 0,
            notes=clar_notes,
            next_actions=clar_actions,
        )

        # --- Stage 5: Clarification Responses & Reconciliation Review ---
        resp_blocked: list[str] = []
        resp_notes: list[str] = []
        open_q_count = 0
        pending_proposals = sum(
            1 for p in proposals if p.review_status == "pending_review" and not p.is_stale
        )
        if clar_valid and latest_clar is not None:
            open_q_count = sum(
                1
                for q in latest_clar.questions
                if q.status in {QuestionStatus.PENDING}
                and len([r for r in latest_clar.responses if r.question_id == q.question_id]) == 0
            )
            if len(latest_clar.questions) == 0:
                resp_status: WorkflowStageStatus = "completed"
                resp_notes.append("No client clarification questions needed.")
            elif open_q_count == 0 and pending_proposals == 0:
                resp_status = "completed"
                resp_notes.append("All generated questions have recorded responses or deferrals.")
            else:
                resp_status = "ready"
                resp_notes.append(
                    f"{open_q_count} open question(s) remain; you can record answers or proceed "
                    "directly to draft brief generation."
                )
        elif clar_stale:
            resp_status = "stale"
            resp_blocked = ["Clarification set is stale after source/analysis update."]
        else:
            resp_status = "ready" if zero_issues_outcome else "blocked"
            if zero_issues_outcome:
                resp_notes.append("Zero unresolved issues; optional response step bypassed.")
            else:
                resp_blocked = ["Generate clarification questions (or proceed with draft brief)."]

        resp_actions: list[WorkflowNextAction] = []
        if clar_valid and latest_clar is not None and (open_q_count > 0 or pending_proposals > 0):
            resp_actions.append(
                WorkflowNextAction(
                    action_id="review_clarifications",
                    label="Review Questions & Record Answers",
                    description="Copy questions, record client decisions, or review draft updates.",
                    target_stage="clarification_responses",
                    tab_id="clarifications",
                    is_recommended=False,
                )
            )

        resp_state = WorkflowStageState(
            stage="clarification_responses",
            label=STAGE_LABELS["clarification_responses"],
            status=resp_status,
            ready=clar_valid or zero_issues_outcome,
            is_stale=clar_stale,
            blocked_reasons=resp_blocked,
            prerequisite_stages=list(STAGE_DEPENDENCY_GRAPH["clarification_responses"]),
            prerequisite_run_ids=(
                {"clarification_generation": latest_clar.clarification_run_id}
                if clar_valid and latest_clar
                else {}
            ),
            item_count=len(latest_clar.responses) if latest_clar else 0,
            notes=resp_notes,
            next_actions=resp_actions,
        )

        # --- Stage 6: Project Brief Generation (Engine 4) ---
        brief_stale_reasons: list[str] = []
        brief_valid = False
        if latest_brief is not None:
            if latest_brief.project_id != project_id:
                brief_stale_reasons.append("Brief project reference mismatch.")
            elif not ext_valid or not amb_valid:
                brief_stale_reasons.append("Upstream extraction or analysis changed/is stale.")
            elif latest_brief.source_fingerprint != current_fp or latest_brief.is_stale:
                brief_stale_reasons.append("Sources changed after brief generation.")
            elif (
                latest_ext is not None
                and latest_brief.extraction_run_id != latest_ext.run_id
            ):
                brief_stale_reasons.append("New requirement extraction run available.")
            elif (
                latest_amb is not None
                and latest_brief.analysis_run_id != latest_amb.analysis_id
            ):
                brief_stale_reasons.append("New ambiguity analysis run available.")
            elif (
                clar_valid
                and latest_clar is not None
                and latest_brief.clarification_run_id != latest_clar.clarification_run_id
            ):
                brief_stale_reasons.append("Clarification set changed after brief generation.")
            elif any(d.updated_at > latest_brief.generated_at for d in drafts):
                brief_stale_reasons.append("Accepted draft requirement changes available.")
            elif any(
                p.review_status == "accepted_for_draft"
                and p.applied_at is not None
                and p.applied_at > latest_brief.generated_at
                for p in proposals
            ):
                brief_stale_reasons.append("Applied reconciliation update available.")
            elif (
                latest_clar is not None
                and latest_clar.updated_at > latest_brief.generated_at
            ):
                brief_stale_reasons.append("New clarification responses recorded after brief.")
            else:
                brief_valid = True

        brief_stale = latest_brief is not None and not brief_valid
        brief_prereq_ok = ext_valid and amb_valid
        brief_failed = self._latest_failed_for_stage(
            recent_runs,
            "brief_generation",
            current_fp,
            latest_brief.generated_at if brief_valid and latest_brief else None,
            upstream_run_id=latest_amb.analysis_id if amb_valid and latest_amb else None,
        )
        brief_blocked: list[str] = []
        if active_stage == "brief_generation":
            brief_status: WorkflowStageStatus = "running"
        elif not brief_prereq_ok:
            brief_status = "stale" if brief_stale else "blocked"
            brief_blocked = [
                "Valid current Extraction and Ambiguity Analysis are required before brief "
                "generation."
            ]
        elif brief_valid:
            brief_status = "completed"
        elif brief_stale:
            brief_status = "stale"
        elif brief_failed is not None:
            brief_status = "failed"
        else:
            brief_status = "ready"

        brief_actions: list[WorkflowNextAction] = []
        if brief_status in {"ready", "failed"} or (brief_status == "stale" and brief_prereq_ok):
            brief_actions.append(
                WorkflowNextAction(
                    action_id="generate_brief",
                    label=(
                        "Retry Project Brief"
                        if brief_status == "failed"
                        else (
                            "Regenerate Project Brief"
                            if brief_status == "stale"
                            else "Generate Project Brief"
                        )
                    ),
                    description=(
                        "Compile a draft Project Brief even while open decisions stay marked "
                        "'To be confirmed'."
                    ),
                    target_stage="brief_generation",
                    tab_id="brief",
                    endpoint=f"/api/projects/{project_id}/briefs/generate",
                    method="POST",
                    requires_ai=False,
                    is_recommended=(
                        brief_status == "stale"
                        or clar_valid
                        or zero_issues_outcome
                    ),
                )
            )

        brief_prereq_runs: dict[str, str] = {}
        if ext_valid and latest_ext is not None:
            brief_prereq_runs["extraction"] = latest_ext.run_id
        if amb_valid and latest_amb is not None:
            brief_prereq_runs["analysis"] = latest_amb.analysis_id
        if clar_valid and latest_clar is not None:
            brief_prereq_runs["clarification_generation"] = latest_clar.clarification_run_id

        brief_gen_state = WorkflowStageState(
            stage="brief_generation",
            label=STAGE_LABELS["brief_generation"],
            status=brief_status,
            ready=brief_prereq_ok and active_stage != "brief_generation",
            is_running=active_stage == "brief_generation",
            is_stale=brief_stale,
            current_run_id=latest_brief.brief_id if brief_valid and latest_brief else None,
            latest_attempt_status=brief_failed.status if brief_failed else brief_status,
            blocked_reasons=brief_blocked,
            prerequisite_stages=list(STAGE_DEPENDENCY_GRAPH["brief_generation"]),
            prerequisite_run_ids=brief_prereq_runs,
            last_error_code=brief_failed.error_code if brief_failed else None,
            last_error_message=brief_failed.error_message if brief_failed else None,
            completed_at=latest_brief.generated_at if latest_brief else None,
            item_count=len(briefs),
            notes=brief_stale_reasons,
            next_actions=brief_actions,
        )

        # --- Stage 7: Brief Review & Editing ---
        review_blocked: list[str] = []
        review_notes: list[str] = []
        if latest_brief is None:
            review_status: WorkflowStageStatus = "blocked"
            review_blocked = ["Generate an initial Project Brief draft first."]
        elif brief_stale:
            review_status = "stale"
            review_notes.append("Previous edited versions remain preserved for comparison.")
        elif latest_brief.review_status == ReviewStatus.REVIEWED:
            review_status = "completed"
            review_notes.append(
                "Internal review completed "
                f"(Client Approval remains: {latest_brief.approval_state})."
            )
        else:
            review_status = "ready"
            review_notes.append("Inspect deliverables, quality diagnostics, and edit sections.")

        review_actions: list[WorkflowNextAction] = []
        if latest_brief is not None:
            review_actions.append(
                WorkflowNextAction(
                    action_id="review_brief",
                    label="Review & Edit Project Brief",
                    description="Inspect traceability, warnings, and permitted narrative sections.",
                    target_stage="brief_review",
                    tab_id="brief",
                    is_recommended=brief_valid and review_status != "completed",
                )
            )

        brief_review_state = WorkflowStageState(
            stage="brief_review",
            label=STAGE_LABELS["brief_review"],
            status=review_status,
            ready=latest_brief is not None and not brief_stale,
            is_stale=brief_stale,
            current_run_id=latest_brief.brief_id if latest_brief and brief_valid else None,
            blocked_reasons=review_blocked,
            prerequisite_stages=list(STAGE_DEPENDENCY_GRAPH["brief_review"]),
            prerequisite_run_ids=(
                {"brief_generation": latest_brief.brief_id} if brief_valid and latest_brief else {}
            ),
            completed_at=latest_brief.updated_at if latest_brief else None,
            item_count=latest_brief.revision if latest_brief else 0,
            notes=review_notes,
            next_actions=review_actions,
        )

        stages = [
            intake_state,
            ext_state,
            amb_state,
            clar_state,
            resp_state,
            brief_gen_state,
            brief_review_state,
        ]

        combined_next_actions: list[WorkflowNextAction] = []
        for st in stages:
            combined_next_actions.extend(st.next_actions)

        current_stage = self._resolve_current_stage(
            active_stage=active_stage,
            stages=stages,
            zero_issues_outcome=zero_issues_outcome,
        )

        return WorkflowStatusResponse(
            project_id=project_id,
            project_title=project.title,
            workflow_version=1,
            project_workflow_status=project.workflow_status,
            current_stage=current_stage,
            source_count=len(project.sources),
            source_fingerprint=current_fp,
            has_active_operation=active_op is not None,
            active_stage=active_stage,
            zero_issues_outcome=zero_issues_outcome,
            brief_approval_state=(
                latest_brief.approval_state if latest_brief else ApprovalState.NOT_APPROVED
            ),
            stages=stages,
            recent_runs=recent_runs[:10],
            next_actions=combined_next_actions,
            dependency_graph={k: list(v) for k, v in STAGE_DEPENDENCY_GRAPH.items()},
            invalidation_rules={k: list(v) for k, v in INVALIDATION_MAP.items()},
            evaluated_at=datetime.now(UTC),
        )

    @staticmethod
    def _resolve_current_stage(
        *,
        active_stage: WorkflowStageId | None,
        stages: list[WorkflowStageState],
        zero_issues_outcome: bool,
    ) -> WorkflowStageId:
        if active_stage is not None:
            return active_stage
        by_id = {s.stage: s for s in stages}
        if by_id["intake"].status != "completed" and by_id["extraction"].status == "blocked":
            return "intake"
        if by_id["extraction"].status in {"ready", "failed", "stale", "blocked"}:
            return "extraction"
        if by_id["analysis"].status in {"ready", "failed", "stale", "blocked"}:
            return "analysis"
        if (
            not zero_issues_outcome
            and by_id["clarification_generation"].status in {"ready", "failed", "stale"}
        ):
            return "clarification_generation"
        if by_id["brief_generation"].status in {"ready", "failed", "stale"}:
            return "brief_generation"
        if by_id["brief_review"].status in {"ready", "stale"}:
            return "brief_review"
        return "brief_review" if by_id["brief_review"].status == "completed" else "intake"

    def _choose_next_executable_stage(
        self, snapshot: WorkflowStatusResponse
    ) -> ExecutableWorkflowStageId:
        by_id = {s.stage: s for s in snapshot.stages}
        ordered: tuple[ExecutableWorkflowStageId, ...] = (
            "extraction",
            "analysis",
            "clarification_generation",
            "brief_generation",
        )
        for st_id in ordered:
            st = by_id[st_id]
            if (
                st_id == "clarification_generation"
                and snapshot.zero_issues_outcome
                and st.status == "ready"
                and by_id["brief_generation"].ready
            ):
                # Legitimate zero-issue project can go straight to brief or clarify
                continue
            if st.status in {"ready", "failed", "stale"} and st.ready:
                return st_id

        if by_id["intake"].status in {"not_started", "ready"} and not by_id["extraction"].ready:
            raise AppError(
                "Add valid client project sources before running workflow stages.",
                code="SOURCES_REQUIRED",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        raise AppError(
            "All workflow stages are already up to date for the current project snapshot.",
            code="NO_PENDING_WORKFLOW_STEP",
            status_code=status.HTTP_409_CONFLICT,
        )

    async def run_step(
        self,
        project_id: str,
        payload: WorkflowRunStepRequest,
        *,
        owner_id: str,
    ) -> WorkflowRunStepResult:
        """Validate readiness & transitions and delegate execution cleanly to target engine."""
        if (
            self._extraction_service is None
            or self._ambiguity_service is None
            or self._clarification_service is None
            or self._brief_service is None
        ):
            raise AppError(
                "Workflow orchestrator services are unavailable.",
                code="ORCHESTRATOR_UNCONFIGURED",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        snapshot = await self.evaluate_workflow_status(project_id, owner_id=owner_id)
        target_stage: ExecutableWorkflowStageId = (
            payload.target_stage or self._choose_next_executable_stage(snapshot)
        )
        by_id = {s.stage: s for s in snapshot.stages}
        stage_state = by_id[target_stage]

        if not stage_state.ready:
            code = "PREREQUISITE_BLOCKED"
            http_status = status.HTTP_422_UNPROCESSABLE_ENTITY
            if stage_state.is_stale or any(
                "stale" in r.lower() for r in stage_state.blocked_reasons
            ):
                code = (
                    "STALE_EXTRACTION_INPUT"
                    if target_stage == "analysis"
                    else "STALE_AMBIGUITY_INPUT"
                )
                http_status = status.HTTP_409_CONFLICT
            raise AppError(
                "; ".join(stage_state.blocked_reasons)
                or f"Stage '{target_stage}' prerequisites are not satisfied.",
                code=code,
                status_code=http_status,
                details={
                    "target_stage": target_stage,
                    "blocked_reasons": stage_state.blocked_reasons,
                },
            )

        if stage_state.status == "completed" and not payload.force_regenerate:
            return WorkflowRunStepResult(
                executed_stage=target_stage,
                reused_existing=True,
                run_id=stage_state.current_run_id,
                message=f"Stage '{STAGE_LABELS[target_stage]}' is already current; reused result.",
                workflow=snapshot,
            )

        validate_stage_transition(stage_state.status, "running")
        upstream_id = (
            next(iter(stage_state.prerequisite_run_ids.values()), None)
            if stage_state.prerequisite_run_ids
            else None
        )
        run_id, _res = await self._execute_tracked_stage(
            project_id=project_id,
            owner_id=owner_id,
            stage=target_stage,
            source_fingerprint=snapshot.source_fingerprint,
            upstream_run_id=upstream_id,
            force_regenerate=payload.force_regenerate or stage_state.status == "stale",
            use_ai_wording=payload.use_ai_wording,
        )

        updated = await self.evaluate_workflow_status(project_id, owner_id=owner_id)
        return WorkflowRunStepResult(
            executed_stage=target_stage,
            reused_existing=False,
            run_id=run_id,
            message=f"{STAGE_LABELS[target_stage]} completed safely.",
            workflow=updated,
        )

    async def execute_direct_stage(
        self,
        *,
        project_id: str,
        owner_id: str,
        stage: ExecutableWorkflowStageId,
        max_questions: int = 10,
        force_regenerate: bool = False,
        use_ai_wording: bool = False,
    ) -> object:
        """Execute a stage via direct REST route with centralized lock & ledger tracking."""
        try:
            project = await self._repository.get_project(project_id, owner_id=owner_id)
        except RepositoryError as exc:
            raise self._map_repo_error(exc) from exc

        if project is None:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        fp = compute_source_fingerprint(project.sources)
        _run_id, result = await self._execute_tracked_stage(
            project_id=project_id,
            owner_id=owner_id,
            stage=stage,
            source_fingerprint=fp,
            upstream_run_id=None,
            max_questions=max_questions,
            force_regenerate=force_regenerate,
            use_ai_wording=use_ai_wording,
        )
        return result

    async def _execute_tracked_stage(
        self,
        *,
        project_id: str,
        owner_id: str,
        stage: ExecutableWorkflowStageId,
        source_fingerprint: str,
        upstream_run_id: str | None = None,
        max_questions: int = 10,
        force_regenerate: bool = False,
        use_ai_wording: bool = False,
    ) -> tuple[str | None, object]:
        if (
            self._extraction_service is None
            or self._ambiguity_service is None
            or self._clarification_service is None
            or self._brief_service is None
        ):
            raise AppError(
                "Workflow orchestrator services are unavailable.",
                code="ORCHESTRATOR_UNCONFIGURED",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        flight_key = (
            owner_id,
            project_id,
            stage,
            source_fingerprint,
            max_questions,
            force_regenerate,
            use_ai_wording,
        )
        existing_flight = _STAGE_IN_FLIGHT.get(flight_key)
        if existing_flight is not None and existing_flight.done():
            _STAGE_IN_FLIGHT.pop(flight_key, None)
            existing_flight = None
        if existing_flight is not None:
            return await asyncio.shield(existing_flight)

        owner_flight: asyncio.Future[tuple[str | None, object]] = (
            asyncio.get_running_loop().create_future()
        )
        owner_flight.add_done_callback(_consume_stage_exc)
        _STAGE_IN_FLIGHT[flight_key] = owner_flight

        op_id: str | None = None
        try:
            op_id = await self._ledger.try_start_operation(
                owner_id=owner_id,
                project_id=project_id,
                stage=stage,
                source_fingerprint=source_fingerprint,
                upstream_run_id=upstream_run_id,
            )
            logger.info(
                "Workflow step started project_id=%s stage=%s op_id=%s",
                project_id,
                stage,
                op_id,
            )

            run_id: str | None = None
            provider: str | None = None
            model: str | None = None
            prompt_ver: str | None = None
            res_stale = False
            result_obj: object
            if stage == "extraction":
                ext_res = await self._extraction_service.extract_for_project(
                    project_id, owner_id=owner_id
                )
                result_obj = ext_res
                run_id = ext_res.run_id
                provider = str(ext_res.provider)
                model = ext_res.model
                prompt_ver = ext_res.prompt_version
                res_stale = ext_res.is_stale
                await self._sync_project_status(
                    project_id, owner_id=owner_id, next_status=WorkflowStatus.HUMAN_REVIEW_PENDING
                )
            elif stage == "analysis":
                amb_res = await self._ambiguity_service.analyze_project_ambiguity(
                    project_id, owner_id=owner_id
                )
                result_obj = amb_res
                run_id = amb_res.analysis_id
                provider = str(amb_res.provider)
                model = amb_res.model
                prompt_ver = amb_res.prompt_version
                res_stale = amb_res.is_stale
                await self._sync_project_status(
                    project_id, owner_id=owner_id, next_status=WorkflowStatus.ANALYSIS_COMPLETED
                )
            elif stage == "clarification_generation":
                clar_res = await self._clarification_service.generate_for_project(
                    project_id,
                    owner_id=owner_id,
                    max_questions=max_questions,
                    force_regenerate=force_regenerate,
                )
                result_obj = clar_res
                run_id = clar_res.clarification_run_id
                provider = str(clar_res.provider)
                model = clar_res.model
                prompt_ver = clar_res.prompt_version
                res_stale = clar_res.is_stale
                next_st = (
                    WorkflowStatus.CLARIFICATION_PENDING
                    if len(clar_res.questions) > 0
                    else WorkflowStatus.ANALYSIS_COMPLETED
                )
                await self._sync_project_status(project_id, owner_id=owner_id, next_status=next_st)
            else:
                use_ai = use_ai_wording and self._settings.workflow_allow_optional_ai_wording
                brief_res = await self._brief_service.generate_brief(
                    project_id,
                    BriefGenerateRequest(
                        use_ai_wording=use_ai,
                        force_regenerate=force_regenerate,
                    ),
                    owner_id=owner_id,
                )
                result_obj = brief_res
                run_id = brief_res.brief_id
                provider = str(brief_res.wording_provider) if brief_res.ai_wording_used else None
                model = brief_res.wording_model if brief_res.ai_wording_used else None
                prompt_ver = brief_res.template_version
                res_stale = brief_res.is_stale

            await self._ledger.complete_operation(
                owner_id=owner_id,
                project_id=project_id,
                op_id=op_id,
                stage=stage,
                actual_run_id=run_id,
                provider=provider,
                model=model,
                prompt_version=prompt_ver,
                is_stale=res_stale,
            )
            logger.info(
                "Workflow step finished project_id=%s stage=%s run_id=%s stale=%s",
                project_id,
                stage,
                run_id,
                res_stale,
            )
            if not owner_flight.done():
                owner_flight.set_result((run_id, result_obj))
            return run_id, result_obj
        except asyncio.CancelledError:
            if not owner_flight.done():
                owner_flight.cancel()
            if op_id is not None:
                self._ledger.release_aborted_operation_sync(
                    owner_id=owner_id,
                    project_id=project_id,
                    op_id=op_id,
                )
                try:
                    await asyncio.shield(
                        self._ledger.fail_operation(
                            owner_id=owner_id,
                            project_id=project_id,
                            op_id=op_id,
                            error_code="REQUEST_CANCELLED",
                            error_message=(
                                "Workflow operation was interrupted or cancelled "
                                "before completion."
                            ),
                        )
                    )
                except (Exception, asyncio.CancelledError):
                    pass
                logger.warning(
                    "Workflow step cancelled project_id=%s stage=%s op_id=%s",
                    project_id,
                    stage,
                    op_id,
                )
            raise
        except AppError as exc:
            if not owner_flight.done():
                owner_flight.set_exception(exc)
            if op_id is not None:
                await self._ledger.fail_operation(
                    owner_id=owner_id,
                    project_id=project_id,
                    op_id=op_id,
                    error_code=exc.code,
                    error_message=exc.message,
                )
                logger.warning(
                    "Workflow step failed project_id=%s stage=%s error_code=%s",
                    project_id,
                    stage,
                    exc.code,
                )
            raise
        except Exception as exc:
            if op_id is not None:
                await self._ledger.fail_operation(
                    owner_id=owner_id,
                    project_id=project_id,
                    op_id=op_id,
                    error_code="WORKFLOW_STEP_FAILED",
                    error_message=(
                        "Unexpected error executing workflow stage. Existing data preserved."
                    ),
                )
            logger.exception("Workflow step crashed: %s", type(exc).__name__)
            err = AppError(
                "Unable to complete workflow stage. Existing project data remains preserved.",
                code="WORKFLOW_STEP_FAILED",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
            if not owner_flight.done():
                owner_flight.set_exception(err)
            raise err from exc
        finally:
            if _STAGE_IN_FLIGHT.get(flight_key) is owner_flight:
                _STAGE_IN_FLIGHT.pop(flight_key, None)

    async def _sync_project_status(
        self,
        project_id: str,
        *,
        owner_id: str,
        next_status: WorkflowStatus,
    ) -> None:
        try:
            project = await self._repository.get_project(project_id, owner_id=owner_id)
            if project is None:
                return
            await self._repository.update_project(
                project.model_copy(
                    update={"workflow_status": next_status, "updated_at": datetime.now(UTC)}
                ),
                owner_id=owner_id,
            )
        except RepositoryError:
            pass
