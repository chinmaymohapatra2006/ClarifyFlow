"""Canonical workflow orchestration, dependency graph, and state contracts (Prompt 16)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.enums import ApprovalState, WorkflowStatus

WorkflowStageId = Literal[
    "intake",
    "extraction",
    "analysis",
    "clarification_generation",
    "clarification_responses",
    "brief_generation",
    "brief_review",
]

ExecutableWorkflowStageId = Literal[
    "extraction",
    "analysis",
    "clarification_generation",
    "brief_generation",
]

WorkflowStageStatus = Literal[
    "not_started",
    "ready",
    "running",
    "completed",
    "failed",
    "stale",
    "blocked",
]

WORKFLOW_STAGE_ORDER: tuple[WorkflowStageId, ...] = (
    "intake",
    "extraction",
    "analysis",
    "clarification_generation",
    "clarification_responses",
    "brief_generation",
    "brief_review",
)

STAGE_LABELS: dict[WorkflowStageId, str] = {
    "intake": "Project Intake",
    "extraction": "Requirement Extraction",
    "analysis": "Ambiguity Analysis",
    "clarification_generation": "Clarification Questions",
    "clarification_responses": "Responses & Review",
    "brief_generation": "Project Brief Draft",
    "brief_review": "Brief Review & Edits",
}

# Declarative dependency graph separating blocking prerequisites from optional enrichment.
# Note: Initial draft brief generation requires Extraction + Analysis, NOT all answered questions.
STAGE_DEPENDENCY_GRAPH: dict[WorkflowStageId, list[WorkflowStageId]] = {
    "intake": [],
    "extraction": ["intake"],
    "analysis": ["extraction"],
    "clarification_generation": ["analysis"],
    "clarification_responses": ["clarification_generation"],
    "brief_generation": ["extraction", "analysis"],
    "brief_review": ["brief_generation"],
}

# Centralized downstream invalidation matrix (never deletes historical user edits/answers).
INVALIDATION_MAP: dict[str, list[WorkflowStageId]] = {
    "source_changed": [
        "extraction",
        "analysis",
        "clarification_generation",
        "clarification_responses",
        "brief_generation",
        "brief_review",
    ],
    "extraction_changed": [
        "analysis",
        "clarification_generation",
        "clarification_responses",
        "brief_generation",
        "brief_review",
    ],
    "analysis_changed": [
        "clarification_generation",
        "clarification_responses",
        "brief_generation",
        "brief_review",
    ],
    "clarification_or_draft_changed": [
        "brief_generation",
        "brief_review",
    ],
    "brief_text_edited": [],
}

VALID_STAGE_TRANSITIONS: dict[WorkflowStageStatus, frozenset[WorkflowStageStatus]] = {
    "not_started": frozenset({"not_started", "ready", "blocked", "completed"}),
    "ready": frozenset({"ready", "running", "completed", "blocked", "stale"}),
    "running": frozenset({"running", "completed", "failed", "stale"}),
    "completed": frozenset({"completed", "stale", "running", "ready"}),
    "failed": frozenset({"failed", "ready", "running", "blocked", "stale"}),
    "stale": frozenset({"stale", "running", "ready", "blocked"}),
    "blocked": frozenset({"blocked", "ready", "not_started"}),
}


class WorkflowNextAction(BaseModel):
    """Contextual user action suggested for the current workflow state."""

    action_id: str = Field(..., min_length=1)
    label: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    target_stage: WorkflowStageId
    tab_id: Literal["capture", "review", "extract", "ambiguity", "clarifications", "brief"]
    endpoint: str | None = None
    method: Literal["GET", "POST", "PATCH"] | None = None
    requires_ai: bool = False
    is_recommended: bool = False


class WorkflowRunRecord(BaseModel):
    """Lightweight audit record of one stage execution or failure (never stores raw sources)."""

    run_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    stage: WorkflowStageId
    status: Literal["running", "completed", "failed", "stale"]
    source_fingerprint: str = Field(default="")
    upstream_run_id: str | None = None
    provider: str | None = None
    model: str | None = None
    prompt_version: str | None = None
    started_at: datetime
    completed_at: datetime | None = None
    duration_ms: int | None = Field(default=None, ge=0)
    error_code: str | None = None
    error_message: str | None = None
    is_current: bool = False


class WorkflowStageState(BaseModel):
    """Authoritative server status for one workflow stage."""

    stage: WorkflowStageId
    label: str
    status: WorkflowStageStatus
    ready: bool
    is_running: bool = False
    is_stale: bool = False
    current_run_id: str | None = None
    latest_attempt_status: str | None = None
    blocked_reasons: list[str] = Field(default_factory=list)
    prerequisite_stages: list[WorkflowStageId] = Field(default_factory=list)
    prerequisite_run_ids: dict[str, str] = Field(default_factory=dict)
    last_error_code: str | None = None
    last_error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    item_count: int = Field(default=0, ge=0)
    notes: list[str] = Field(default_factory=list)
    next_actions: list[WorkflowNextAction] = Field(default_factory=list)


class WorkflowStatusResponse(BaseModel):
    """Server-authoritative workflow snapshot returned by GET /api/projects/{id}/workflow."""

    project_id: str
    project_title: str
    workflow_version: int = 1
    project_workflow_status: WorkflowStatus
    current_stage: WorkflowStageId
    source_count: int = Field(..., ge=0)
    source_fingerprint: str = Field(default="")
    has_active_operation: bool = False
    active_stage: WorkflowStageId | None = None
    zero_issues_outcome: bool = False
    brief_approval_state: ApprovalState = ApprovalState.NOT_APPROVED
    stages: list[WorkflowStageState] = Field(default_factory=list)
    recent_runs: list[WorkflowRunRecord] = Field(default_factory=list)
    next_actions: list[WorkflowNextAction] = Field(default_factory=list)
    dependency_graph: dict[str, list[str]] = Field(default_factory=dict)
    invalidation_rules: dict[str, list[str]] = Field(default_factory=dict)
    evaluated_at: datetime


class WorkflowRunStepRequest(BaseModel):
    """Explicit user-initiated workflow step execution request."""

    model_config = ConfigDict(extra="forbid")

    target_stage: ExecutableWorkflowStageId | None = None
    force_regenerate: bool = False
    use_ai_wording: bool = False


class WorkflowRunStepResult(BaseModel):
    """Result returned by orchestrated stage execution without bypassing domain safeguards."""

    executed_stage: ExecutableWorkflowStageId
    reused_existing: bool = False
    run_id: str | None = None
    message: str
    workflow: WorkflowStatusResponse
