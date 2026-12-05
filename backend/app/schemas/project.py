"""Project aggregate schema representing one client engagement."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.brief import ProjectBrief
from app.schemas.clarification import ClarificationQuestion
from app.schemas.decision import DecisionRecord
from app.schemas.enums import WorkflowStatus
from app.schemas.evidence import EvidenceRecord
from app.schemas.requirement import RequirementRecord
from app.schemas.source import SourceRecord


class Project(BaseModel):
    """Top-level client engagement container designed for Supabase PostgreSQL persistence."""

    project_id: str = Field(..., min_length=1)
    owner_id: str | None = Field(default=None)
    title: str = Field(..., min_length=1)
    description: str = Field(default="")
    category: str = Field(default="general_software")
    created_at: datetime
    updated_at: datetime
    workflow_status: WorkflowStatus = Field(default=WorkflowStatus.NEW_PROJECT)
    revision: int = Field(default=1, ge=1)
    analysis_stale: bool = Field(default=False)
    sources: list[SourceRecord] = Field(default_factory=list)
    requirements: list[RequirementRecord] = Field(default_factory=list)
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    decisions: list[DecisionRecord] = Field(default_factory=list)
    brief: ProjectBrief | None = Field(default=None)
