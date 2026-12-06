"""Workflow orchestration boundary coordinating Engines 1 through 4."""

from app.engines.ambiguity import AmbiguityDetectionEngine
from app.engines.brief import BriefGenerationEngine
from app.engines.clarification import ClarificationIntelligenceEngine
from app.engines.extraction import RequirementExtractionEngine
from app.schemas.brief import ProjectBrief
from app.schemas.source import SourceRecord


class AnalysisPipeline:
    """Coordinates Requirement Extraction -> Ambiguity -> Clarification -> Brief."""

    def __init__(
        self,
        extraction_engine: RequirementExtractionEngine,
        ambiguity_engine: AmbiguityDetectionEngine,
        clarification_engine: ClarificationIntelligenceEngine,
        brief_engine: BriefGenerationEngine,
    ) -> None:
        self._extraction = extraction_engine
        self._ambiguity = ambiguity_engine
        self._clarification = clarification_engine
        self._brief = brief_engine

    async def execute(self, project_id: str, sources: list[SourceRecord]) -> ProjectBrief:
        """Legacy architectural boundary stub; production orchestration uses WorkflowService."""
        raise NotImplementedError(
            "AnalysisPipeline.execute is a Prompt 2 boundary stub; "
            "use WorkflowService.run_step instead."
        )
