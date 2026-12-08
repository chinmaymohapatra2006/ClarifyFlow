"""Project and Source management REST API routes."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Response, status

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.db.base import ProjectRepository
from app.db.brief_store import (
    BriefFlightCoordinator,
    BriefStore,
    get_brief_flight_coordinator,
    get_brief_store,
)
from app.db.clarification_store import (
    ClarificationFlightCoordinator,
    ClarificationStore,
    get_clarification_flight_coordinator,
    get_clarification_store,
)
from app.db.dependencies import get_project_repository
from app.db.reconciliation_store import (
    ReconciliationFlightCoordinator,
    ReconciliationStore,
    get_reconciliation_flight_coordinator,
    get_reconciliation_store,
)
from app.orchestration.workflow_ledger import WorkflowLedger, get_workflow_ledger
from app.providers.dependencies import get_ai_provider_manager
from app.providers.manager import AIProviderManager
from app.schemas.ambiguity import AmbiguityAnalysisResult
from app.schemas.api_projects import (
    APIErrorResponse,
    IntakeValidationResponse,
    ProjectCreateRequest,
    ProjectListResponse,
    ProjectResponse,
    ProjectUpdateRequest,
    SourceCreateRequest,
    SourceResponse,
    SourceUpdateRequest,
)
from app.schemas.brief import (
    BriefGenerateRequest,
    BriefListResponse,
    BriefQualityReport,
    BriefUpdateRequest,
    BriefVersionComparison,
    ProjectBrief,
)
from app.schemas.clarification import (
    ClarificationGenerateRequest,
    ClarificationQuestionDetailResponse,
    ClarificationQuestionUpdateRequest,
    ClarificationResponseCreateRequest,
    ClarificationResponseSubmitResult,
    ClarificationRunResult,
)
from app.schemas.extraction import ExtractionRunResult
from app.schemas.reconciliation import (
    ProposalReviewRequest,
    ProposalReviewResult,
    ReconcileQuestionRequest,
    ReconciliationProposal,
    ReconciliationProposalsListResponse,
    ReconciliationRunResult,
)
from app.schemas.workflow import (
    WorkflowRunStepRequest,
    WorkflowRunStepResult,
    WorkflowStatusResponse,
)
from app.services.ambiguity_service import (
    AmbiguityRunStore,
    AmbiguityService,
    get_ambiguity_run_store,
)
from app.services.brief_service import BriefService
from app.services.clarification_service import ClarificationService
from app.services.extraction_service import (
    ExtractionRunStore,
    ExtractionService,
    get_extraction_run_store,
)
from app.services.project_service import ProjectService
from app.services.reconciliation_service import ReconciliationService
from app.services.workflow_service import WorkflowService

router = APIRouter(prefix="/projects", tags=["projects"])


def get_project_service(
    repository: Annotated[ProjectRepository, Depends(get_project_repository)],
) -> ProjectService:
    """Construct ProjectService with injected repository."""
    return ProjectService(repository)


def get_extraction_service(
    repository: Annotated[ProjectRepository, Depends(get_project_repository)],
    provider_manager: Annotated[AIProviderManager, Depends(get_ai_provider_manager)],
    run_store: Annotated[ExtractionRunStore, Depends(get_extraction_run_store)],
) -> ExtractionService:
    """Construct ExtractionService with injected repository, provider manager, and store."""
    return ExtractionService(
        repository=repository,
        provider_manager=provider_manager,
        run_store=run_store,
    )


def get_ambiguity_service(
    repository: Annotated[ProjectRepository, Depends(get_project_repository)],
    extraction_run_store: Annotated[ExtractionRunStore, Depends(get_extraction_run_store)],
    provider_manager: Annotated[AIProviderManager, Depends(get_ai_provider_manager)],
    ambiguity_run_store: Annotated[AmbiguityRunStore, Depends(get_ambiguity_run_store)],
) -> AmbiguityService:
    """Construct AmbiguityService with injected stores and AIProviderManager."""
    return AmbiguityService(
        repository=repository,
        extraction_run_store=extraction_run_store,
        provider_manager=provider_manager,
        ambiguity_run_store=ambiguity_run_store,
    )


def get_clarification_service(
    repository: Annotated[ProjectRepository, Depends(get_project_repository)],
    extraction_run_store: Annotated[ExtractionRunStore, Depends(get_extraction_run_store)],
    ambiguity_run_store: Annotated[AmbiguityRunStore, Depends(get_ambiguity_run_store)],
    clarification_store: Annotated[ClarificationStore, Depends(get_clarification_store)],
    provider_manager: Annotated[AIProviderManager, Depends(get_ai_provider_manager)],
    flight_coordinator: Annotated[
        ClarificationFlightCoordinator, Depends(get_clarification_flight_coordinator)
    ],
) -> ClarificationService:
    """Construct ClarificationService with injected stores, repository, and AIProviderManager."""
    return ClarificationService(
        repository=repository,
        extraction_run_store=extraction_run_store,
        ambiguity_run_store=ambiguity_run_store,
        clarification_store=clarification_store,
        provider_manager=provider_manager,
        flight_coordinator=flight_coordinator,
    )


def get_reconciliation_service(
    repository: Annotated[ProjectRepository, Depends(get_project_repository)],
    extraction_run_store: Annotated[ExtractionRunStore, Depends(get_extraction_run_store)],
    ambiguity_run_store: Annotated[AmbiguityRunStore, Depends(get_ambiguity_run_store)],
    clarification_store: Annotated[ClarificationStore, Depends(get_clarification_store)],
    reconciliation_store: Annotated[ReconciliationStore, Depends(get_reconciliation_store)],
    provider_manager: Annotated[AIProviderManager, Depends(get_ai_provider_manager)],
    flight_coordinator: Annotated[
        ReconciliationFlightCoordinator, Depends(get_reconciliation_flight_coordinator)
    ],
) -> ReconciliationService:
    """Construct ReconciliationService with injected stores and AIProviderManager."""
    return ReconciliationService(
        repository=repository,
        extraction_run_store=extraction_run_store,
        ambiguity_run_store=ambiguity_run_store,
        clarification_store=clarification_store,
        reconciliation_store=reconciliation_store,
        provider_manager=provider_manager,
        flight_coordinator=flight_coordinator,
    )


def get_brief_service(
    repository: Annotated[ProjectRepository, Depends(get_project_repository)],
    extraction_run_store: Annotated[ExtractionRunStore, Depends(get_extraction_run_store)],
    ambiguity_run_store: Annotated[AmbiguityRunStore, Depends(get_ambiguity_run_store)],
    clarification_store: Annotated[ClarificationStore, Depends(get_clarification_store)],
    reconciliation_store: Annotated[ReconciliationStore, Depends(get_reconciliation_store)],
    brief_store: Annotated[BriefStore, Depends(get_brief_store)],
    provider_manager: Annotated[AIProviderManager, Depends(get_ai_provider_manager)],
    flight_coordinator: Annotated[BriefFlightCoordinator, Depends(get_brief_flight_coordinator)],
) -> BriefService:
    """Construct BriefService with injected stores, repository, and AIProviderManager."""
    return BriefService(
        repository=repository,
        extraction_run_store=extraction_run_store,
        ambiguity_run_store=ambiguity_run_store,
        clarification_store=clarification_store,
        reconciliation_store=reconciliation_store,
        brief_store=brief_store,
        provider_manager=provider_manager,
        flight_coordinator=flight_coordinator,
    )


def get_workflow_service(
    settings: Annotated[Settings, Depends(get_settings)],
    repository: Annotated[ProjectRepository, Depends(get_project_repository)],
    extraction_run_store: Annotated[ExtractionRunStore, Depends(get_extraction_run_store)],
    ambiguity_run_store: Annotated[AmbiguityRunStore, Depends(get_ambiguity_run_store)],
    clarification_store: Annotated[ClarificationStore, Depends(get_clarification_store)],
    reconciliation_store: Annotated[ReconciliationStore, Depends(get_reconciliation_store)],
    brief_store: Annotated[BriefStore, Depends(get_brief_store)],
    extraction_service: Annotated[ExtractionService, Depends(get_extraction_service)],
    ambiguity_service: Annotated[AmbiguityService, Depends(get_ambiguity_service)],
    clarification_service: Annotated[ClarificationService, Depends(get_clarification_service)],
    brief_service: Annotated[BriefService, Depends(get_brief_service)],
    ledger: Annotated[WorkflowLedger, Depends(get_workflow_ledger)],
) -> WorkflowService:
    """Construct centralized WorkflowService orchestrating Engines 1-4 cleanly."""
    return WorkflowService(
        repository=repository,
        extraction_run_store=extraction_run_store,
        ambiguity_run_store=ambiguity_run_store,
        clarification_store=clarification_store,
        reconciliation_store=reconciliation_store,
        brief_store=brief_store,
        extraction_service=extraction_service,
        ambiguity_service=ambiguity_service,
        clarification_service=clarification_service,
        brief_service=brief_service,
        ledger=ledger,
        settings=settings,
    )


@router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new project",
    description=(
        "Creates an owner-scoped project with validated metadata and optional initial sources. "
        "Rejects the full batch atomically if any source is invalid."
    ),
    responses={
        400: {"model": APIErrorResponse, "description": "Invalid source provenance"},
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        422: {"model": APIErrorResponse, "description": "Validation failure"},
    },
)
async def create_project(
    payload: ProjectCreateRequest,
    service: Annotated[ProjectService, Depends(get_project_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ProjectResponse:
    return await service.create_project(payload, owner_id=current_user.user_id)


@router.get(
    "",
    response_model=ProjectListResponse,
    summary="List projects owned by the authenticated user",
    description=(
        "Returns lightweight project summaries scoped to the verified caller. "
        "In memory mode, listing is restricted to local development/test environments."
    ),
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        403: {"model": APIErrorResponse, "description": "Listing disabled outside local dev"},
    },
)
async def list_projects(
    service: Annotated[ProjectService, Depends(get_project_service)],
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ProjectListResponse:
    if (
        settings.storage_backend == "memory"
        and settings.environment not in {"development", "test"}
    ):
        raise AppError(
            "Unauthenticated project listing is disabled outside local development.",
            code="LISTING_DISABLED",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    storage_mode = (
        "supabase_postgresql"
        if settings.storage_backend == "supabase"
        else "in_memory_development"
    )
    return await service.list_projects(
        owner_id=current_user.user_id,
        storage_mode=storage_mode,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{project_id}",
    response_model=ProjectResponse,
    summary="Retrieve an owned project and its sources",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project not found"},
    },
)
async def get_project(
    project_id: str,
    service: Annotated[ProjectService, Depends(get_project_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ProjectResponse:
    return await service.get_project(project_id, owner_id=current_user.user_id)


@router.patch(
    "/{project_id}",
    response_model=ProjectResponse,
    summary="Update owned project metadata",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project not found"},
        409: {"model": APIErrorResponse, "description": "Project revision conflict"},
        422: {"model": APIErrorResponse, "description": "Validation failure"},
    },
)
async def update_project(
    project_id: str,
    payload: ProjectUpdateRequest,
    service: Annotated[ProjectService, Depends(get_project_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ProjectResponse:
    return await service.update_project(
        project_id, payload, owner_id=current_user.user_id
    )


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an owned project",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project not found"},
    },
)
async def delete_project(
    project_id: str,
    service: Annotated[ProjectService, Depends(get_project_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> Response:
    await service.delete_project(project_id, owner_id=current_user.user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{project_id}/sources",
    response_model=SourceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a client source or meeting note to an owned project",
    responses={
        400: {"model": APIErrorResponse, "description": "Invalid source provenance"},
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project not found"},
        422: {"model": APIErrorResponse, "description": "Validation failure"},
    },
)
async def add_source(
    project_id: str,
    payload: SourceCreateRequest,
    service: Annotated[ProjectService, Depends(get_project_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> SourceResponse:
    return await service.add_source(
        project_id, payload, owner_id=current_user.user_id
    )


@router.get(
    "/{project_id}/sources",
    response_model=list[SourceResponse],
    summary="List sources for an owned project",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project not found"},
    },
)
async def list_sources(
    project_id: str,
    service: Annotated[ProjectService, Depends(get_project_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> list[SourceResponse]:
    return await service.list_sources(project_id, owner_id=current_user.user_id)


@router.patch(
    "/{project_id}/sources/{source_id}",
    response_model=SourceResponse,
    summary="Update an existing project source",
    responses={
        400: {"model": APIErrorResponse, "description": "Invalid provenance transition"},
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project or source not found"},
        409: {"model": APIErrorResponse, "description": "Source revision conflict"},
        422: {"model": APIErrorResponse, "description": "Validation failure"},
    },
)
async def update_source(
    project_id: str,
    source_id: str,
    payload: SourceUpdateRequest,
    service: Annotated[ProjectService, Depends(get_project_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> SourceResponse:
    return await service.update_source(
        project_id, source_id, payload, owner_id=current_user.user_id
    )


@router.delete(
    "/{project_id}/sources/{source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a source from an owned project",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project or source not found"},
    },
)
async def delete_source(
    project_id: str,
    source_id: str,
    service: Annotated[ProjectService, Depends(get_project_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> Response:
    await service.delete_source(
        project_id, source_id, owner_id=current_user.user_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{project_id}/intake/complete",
    response_model=IntakeValidationResponse,
    summary="Validate and complete project intake",
    description=(
        "Checks that the project has a valid title, category, and at least one valid source. "
        "Marks workflow_status as ready_for_analysis without running AI inference."
    ),
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project not found"},
        422: {"model": APIErrorResponse, "description": "Project intake is incomplete"},
    },
)
async def complete_intake(
    project_id: str,
    service: Annotated[ProjectService, Depends(get_project_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> IntakeValidationResponse:
    return await service.complete_intake(project_id, owner_id=current_user.user_id)


@router.post(
    "/{project_id}/extract",
    response_model=ExtractionRunResult,
    summary="Extract evidence-backed candidate requirements (Engine 1)",
    description=(
        "Retrieves authorized sources for the project, runs Engine 1 through the shared AI "
        "provider manager, verifies quoted evidence against original sources, and returns "
        "pending-review candidate requirements."
    ),
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project not found"},
        422: {"model": APIErrorResponse, "description": "No valid sources or invalid AI output"},
        429: {"model": APIErrorResponse, "description": "AI provider rate-limited"},
        503: {"model": APIErrorResponse, "description": "AI provider unavailable"},
    },
)
async def extract_requirements(
    project_id: str,
    workflow: Annotated[WorkflowService, Depends(get_workflow_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ExtractionRunResult:
    return await workflow.execute_direct_stage(  # type: ignore[return-value]
        project_id=project_id,
        owner_id=current_user.user_id,
        stage="extraction",
    )


@router.get(
    "/{project_id}/extract/latest",
    response_model=ExtractionRunResult,
    summary="Retrieve the latest Engine 1 extraction run for a project",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project or extraction run not found"},
    },
)
async def get_latest_extraction(
    project_id: str,
    service: Annotated[ExtractionService, Depends(get_extraction_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ExtractionRunResult:
    return await service.get_latest_extraction(project_id, owner_id=current_user.user_id)


@router.post(
    "/{project_id}/analyze-ambiguity",
    response_model=AmbiguityAnalysisResult,
    summary="Analyze ambiguity, missing decisions, and conflicts (Engine 2)",
    description=(
        "Validates the project's latest current Engine 1 extraction run, applies category "
        "checklists, contextual ambiguity rules, contradiction detection, and priority assignment."
    ),
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project not found"},
        409: {"model": APIErrorResponse, "description": "Stale extraction input"},
        422: {
            "model": APIErrorResponse,
            "description": "Missing extraction or invalid AI output",
        },
        429: {"model": APIErrorResponse, "description": "AI provider rate-limited"},
        503: {"model": APIErrorResponse, "description": "AI provider unavailable"},
    },
)
async def analyze_ambiguity(
    project_id: str,
    workflow: Annotated[WorkflowService, Depends(get_workflow_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> AmbiguityAnalysisResult:
    return await workflow.execute_direct_stage(  # type: ignore[return-value]
        project_id=project_id,
        owner_id=current_user.user_id,
        stage="analysis",
    )


@router.get(
    "/{project_id}/analyze-ambiguity/latest",
    response_model=AmbiguityAnalysisResult,
    summary="Retrieve the latest Engine 2 ambiguity analysis run for a project",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project or analysis run not found"},
    },
)
async def get_latest_ambiguity_analysis(
    project_id: str,
    service: Annotated[AmbiguityService, Depends(get_ambiguity_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> AmbiguityAnalysisResult:
    return await service.get_latest_ambiguity_analysis(project_id, owner_id=current_user.user_id)


@router.post(
    "/{project_id}/clarifications/generate",
    response_model=ClarificationRunResult,
    summary="Generate prioritized clarification questions (Engine 3)",
    description=(
        "Consumes the latest non-stale Engine 2 ambiguity analysis, generates concise "
        "clarification questions via the shared AI provider manager, deduplicates overlapping "
        "questions, enforces limits/priorities, and initializes Decision Ownership records."
    ),
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project not found"},
        409: {"model": APIErrorResponse, "description": "Stale ambiguity analysis input"},
        422: {
            "model": APIErrorResponse,
            "description": "Missing ambiguity analysis or invalid AI output",
        },
        429: {"model": APIErrorResponse, "description": "AI provider rate-limited"},
        503: {"model": APIErrorResponse, "description": "AI provider unavailable"},
    },
)
async def generate_clarifications(
    project_id: str,
    workflow: Annotated[WorkflowService, Depends(get_workflow_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    payload: Annotated[ClarificationGenerateRequest | None, Body()] = None,
) -> ClarificationRunResult:
    req = payload or ClarificationGenerateRequest()
    return await workflow.execute_direct_stage(  # type: ignore[return-value]
        project_id=project_id,
        owner_id=current_user.user_id,
        stage="clarification_generation",
        max_questions=req.max_questions,
        force_regenerate=req.force_regenerate,
    )


@router.get(
    "/{project_id}/clarifications",
    response_model=ClarificationRunResult,
    summary="Retrieve the latest Engine 3 clarification questions for a project",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project or clarifications not found"},
    },
)
async def get_project_clarifications(
    project_id: str,
    service: Annotated[ClarificationService, Depends(get_clarification_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ClarificationRunResult:
    return await service.get_latest_clarifications(project_id, owner_id=current_user.user_id)


@router.get(
    "/{project_id}/clarifications/{question_id}",
    response_model=ClarificationQuestionDetailResponse,
    summary="Inspect a single clarification question, decision record, and response history",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project or question not found"},
    },
)
async def get_clarification_question(
    project_id: str,
    question_id: str,
    service: Annotated[ClarificationService, Depends(get_clarification_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ClarificationQuestionDetailResponse:
    return await service.get_question_detail(
        project_id, question_id, owner_id=current_user.user_id
    )


@router.patch(
    "/{project_id}/clarifications/{question_id}",
    response_model=ClarificationQuestionDetailResponse,
    summary="Update permitted wording, review status, or decision ownership for a question",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project or question not found"},
        422: {"model": APIErrorResponse, "description": "Disallowed update or approval attempt"},
    },
)
async def update_clarification_question(
    project_id: str,
    question_id: str,
    payload: ClarificationQuestionUpdateRequest,
    service: Annotated[ClarificationService, Depends(get_clarification_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ClarificationQuestionDetailResponse:
    return await service.update_question(
        project_id, question_id, payload, owner_id=current_user.user_id
    )


@router.post(
    "/{project_id}/clarifications/{question_id}/responses",
    response_model=ClarificationResponseSubmitResult,
    status_code=status.HTTP_201_CREATED,
    summary="Record a clarification answer or decision ownership selection with provenance",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project or question not found"},
        422: {
            "model": APIErrorResponse,
            "description": "Empty response, disallowed option, or approval attempt",
        },
    },
)
async def submit_clarification_response(
    project_id: str,
    question_id: str,
    payload: ClarificationResponseCreateRequest,
    service: Annotated[ClarificationService, Depends(get_clarification_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ClarificationResponseSubmitResult:
    return await service.submit_response(
        project_id, question_id, payload, owner_id=current_user.user_id
    )


@router.post(
    "/{project_id}/clarifications/{question_id}/reconcile",
    response_model=ReconciliationRunResult,
    summary="Interpret recorded clarification response(s) and generate draft proposals",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project, question, or response missing"},
        409: {"model": APIErrorResponse, "description": "Clarification input is stale"},
        422: {"model": APIErrorResponse, "description": "Missing response or invalid AI output"},
        503: {"model": APIErrorResponse, "description": "AI provider unavailable"},
    },
)
async def reconcile_clarification_question(
    project_id: str,
    question_id: str,
    service: Annotated[ReconciliationService, Depends(get_reconciliation_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    payload: Annotated[ReconcileQuestionRequest | None, Body()] = None,
) -> ReconciliationRunResult:
    req = payload or ReconcileQuestionRequest()
    return await service.reconcile_question(
        project_id, question_id, req, owner_id=current_user.user_id
    )


@router.get(
    "/{project_id}/reconciliation-proposals",
    response_model=ReconciliationProposalsListResponse,
    summary="List reconciliation proposals, working drafts, and revision history",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project not found"},
    },
)
async def list_reconciliation_proposals(
    project_id: str,
    service: Annotated[ReconciliationService, Depends(get_reconciliation_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ReconciliationProposalsListResponse:
    return await service.list_project_proposals(project_id, owner_id=current_user.user_id)


@router.get(
    "/{project_id}/reconciliation-proposals/{proposal_id}",
    response_model=ReconciliationProposal,
    summary="Retrieve a single reconciliation proposal",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project or proposal not found"},
    },
)
async def get_reconciliation_proposal(
    project_id: str,
    proposal_id: str,
    service: Annotated[ReconciliationService, Depends(get_reconciliation_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ReconciliationProposal:
    return await service.get_proposal(project_id, proposal_id, owner_id=current_user.user_id)


@router.post(
    "/{project_id}/reconciliation-proposals/{proposal_id}/review",
    response_model=ProposalReviewResult,
    summary="Accept for working draft, reject, or defer one reconciliation proposal",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project or proposal not found"},
        409: {"model": APIErrorResponse, "description": "Stale proposal or revision conflict"},
        422: {"model": APIErrorResponse, "description": "Invalid review payload"},
    },
)
async def review_reconciliation_proposal(
    project_id: str,
    proposal_id: str,
    payload: ProposalReviewRequest,
    service: Annotated[ReconciliationService, Depends(get_reconciliation_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ProposalReviewResult:
    return await service.review_proposal(
        project_id, proposal_id, payload, owner_id=current_user.user_id
    )


@router.post(
    "/{project_id}/briefs/generate",
    response_model=ProjectBrief,
    summary="Generate an evidence-linked draft Project Brief (Engine 4)",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project not found"},
        409: {"model": APIErrorResponse, "description": "Upstream extraction or analysis stale"},
        422: {
            "model": APIErrorResponse,
            "description": "Missing sources, extraction, or ambiguity analysis",
        },
    },
)
async def generate_project_brief(
    project_id: str,
    workflow: Annotated[WorkflowService, Depends(get_workflow_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    payload: Annotated[BriefGenerateRequest | None, Body()] = None,
) -> ProjectBrief:
    req = payload or BriefGenerateRequest()
    return await workflow.execute_direct_stage(  # type: ignore[return-value]
        project_id=project_id,
        owner_id=current_user.user_id,
        stage="brief_generation",
        force_regenerate=req.force_regenerate,
        use_ai_wording=req.use_ai_wording,
    )


@router.get(
    "/{project_id}/briefs",
    response_model=BriefListResponse,
    summary="List saved Project Brief versions for a project",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project not found"},
    },
)
async def list_project_briefs(
    project_id: str,
    service: Annotated[BriefService, Depends(get_brief_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> BriefListResponse:
    return await service.list_briefs(project_id, owner_id=current_user.user_id)


@router.get(
    "/{project_id}/briefs/compare",
    response_model=BriefVersionComparison,
    summary="Compare two saved Project Brief versions cleanly",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project or version not found"},
        422: {"model": APIErrorResponse, "description": "Fewer than two versions saved"},
    },
)
async def compare_project_brief_versions(
    project_id: str,
    service: Annotated[BriefService, Depends(get_brief_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    base_version: int | None = None,
    target_version: int | None = None,
) -> BriefVersionComparison:
    return await service.compare_versions(
        project_id,
        base_version=base_version,
        target_version=target_version,
        owner_id=current_user.user_id,
    )


@router.get(
    "/{project_id}/briefs/{brief_id}",
    response_model=ProjectBrief,
    summary="Retrieve a specific Project Brief version",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project or brief not found"},
    },
)
async def get_project_brief(
    project_id: str,
    brief_id: str,
    service: Annotated[BriefService, Depends(get_brief_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ProjectBrief:
    return await service.get_brief(project_id, brief_id, owner_id=current_user.user_id)


@router.patch(
    "/{project_id}/briefs/{brief_id}",
    response_model=ProjectBrief,
    summary="Save permitted narrative and section-note edits on a draft Project Brief",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project or brief not found"},
        409: {"model": APIErrorResponse, "description": "Stale brief or revision conflict"},
        422: {
            "model": APIErrorResponse,
            "description": "Invalid edit payload or protected field mutation attempt",
        },
    },
)
async def update_project_brief(
    project_id: str,
    brief_id: str,
    payload: BriefUpdateRequest,
    service: Annotated[BriefService, Depends(get_brief_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ProjectBrief:
    return await service.update_brief(
        project_id, brief_id, payload, owner_id=current_user.user_id
    )


@router.get(
    "/{project_id}/briefs/{brief_id}/quality",
    response_model=BriefQualityReport,
    summary="Inspect deterministic quality & integrity diagnostics for a Project Brief",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project or brief not found"},
    },
)
async def get_project_brief_quality(
    project_id: str,
    brief_id: str,
    service: Annotated[BriefService, Depends(get_brief_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> BriefQualityReport:
    return await service.get_brief_quality_report(
        project_id, brief_id, owner_id=current_user.user_id
    )


@router.get(
    "/{project_id}/workflow",
    response_model=WorkflowStatusResponse,
    summary="Retrieve server-authoritative cross-engine workflow state and next actions",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project not found"},
    },
)
async def get_project_workflow(
    project_id: str,
    workflow: Annotated[WorkflowService, Depends(get_workflow_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> WorkflowStatusResponse:
    return await workflow.evaluate_workflow_status(project_id, owner_id=current_user.user_id)


@router.post(
    "/{project_id}/workflow/run-next",
    response_model=WorkflowRunStepResult,
    summary="Execute a validated workflow stage transition via centralized orchestration",
    responses={
        401: {"model": APIErrorResponse, "description": "Authentication required"},
        404: {"model": APIErrorResponse, "description": "Project not found"},
        409: {"model": APIErrorResponse, "description": "Concurrent, stale, or invalid transition"},
        422: {"model": APIErrorResponse, "description": "Stage prerequisites not satisfied"},
        429: {"model": APIErrorResponse, "description": "AI provider rate-limited"},
        503: {"model": APIErrorResponse, "description": "AI provider unavailable"},
    },
)
async def run_next_workflow_step(
    project_id: str,
    workflow: Annotated[WorkflowService, Depends(get_workflow_service)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    payload: Annotated[WorkflowRunStepRequest | None, Body()] = None,
) -> WorkflowRunStepResult:
    req = payload or WorkflowRunStepRequest()
    return await workflow.run_step(project_id, req, owner_id=current_user.user_id)
