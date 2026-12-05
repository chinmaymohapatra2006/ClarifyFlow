"""Engine 1 — Requirement Extraction implementation using shared AIProviderManager."""

from datetime import UTC, datetime
from uuid import uuid4

from pydantic import BaseModel, Field

from app.engines.extraction_dedup import (
    deduplicate_candidates,
    flag_possible_duplicates_and_conflicts,
)
from app.engines.extraction_prep import (
    collect_source_revisions,
    compute_source_fingerprint,
    prepare_extraction_sources,
)
from app.engines.extraction_verify import verify_and_normalize_candidates
from app.prompts.base import PromptTemplate
from app.prompts.extraction import EXTRACTION_PROMPT_V2
from app.providers.base import AIProvider, AIProviderKind
from app.providers.manager import AIProviderManager
from app.schemas.extraction import (
    ExtractionCandidate,
    ExtractionRunResult,
    LLMExtractionResponse,
)
from app.schemas.source import SourceRecord


class ExtractionInput(BaseModel):
    """Input payload for Engine 1."""

    project_id: str = Field(..., min_length=1)
    project_category: str = Field(default="general")
    sources: list[SourceRecord] = Field(default_factory=list)


class ExtractionOutput(BaseModel):
    """Output payload produced by Engine 1."""

    project_id: str = Field(..., min_length=1)
    run_id: str = Field(..., min_length=1)
    source_fingerprint: str = Field(..., min_length=1)
    source_revisions: dict[str, int] = Field(default_factory=dict)
    analyzed_source_count: int = Field(default=0, ge=0)
    provider: AIProviderKind
    model: str
    prompt_version: str
    fallback_used: bool = False
    retry_count: int = 0
    candidates: list[ExtractionCandidate] = Field(default_factory=list)
    rejected_candidates: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    created_at: datetime

    def to_run_result(self) -> ExtractionRunResult:
        """Convert engine output into the canonical API ExtractionRunResult."""
        status_val = "completed_with_warnings" if self.warnings else "completed"
        return ExtractionRunResult(
            run_id=self.run_id,
            project_id=self.project_id,
            extraction_status=status_val,
            source_fingerprint=self.source_fingerprint,
            source_revisions=self.source_revisions,
            analyzed_source_count=self.analyzed_source_count,
            is_stale=False,
            provider=self.provider,
            model=self.model,
            prompt_version=self.prompt_version,
            fallback_used=self.fallback_used,
            retry_count=self.retry_count,
            candidates=self.candidates,
            rejected_candidates=self.rejected_candidates,
            warnings=self.warnings,
            created_at=self.created_at,
        )


class RequirementExtractionEngine:
    """Isolated boundary for Engine 1 (Requirement Extraction)."""

    name = "requirement_extraction"

    def __init__(
        self,
        provider: AIProviderManager | AIProvider,
        *,
        prompt_template: PromptTemplate | None = None,
    ) -> None:
        self._provider = provider
        self._prompt_template = prompt_template or EXTRACTION_PROMPT_V2

    async def run(self, payload: ExtractionInput) -> ExtractionOutput:
        """Prepare sources, run structured AI extraction, verify evidence/semantics, and link."""
        if not isinstance(self._provider, AIProviderManager) and not hasattr(
            self._provider, "execute_structured"
        ):
            raise NotImplementedError(
                "RequirementExtractionEngine requires an AIProviderManager instance."
            )

        prepared_sources = prepare_extraction_sources(payload.project_id, payload.sources)
        fingerprint = compute_source_fingerprint(payload.sources)
        source_revisions = collect_source_revisions(payload.sources)
        sources_by_id = {src.source_id: src for src in payload.sources}

        ai_request = self._prompt_template.build_request(
            prepared_sources,
            context_metadata={
                "project_id": payload.project_id,
                "project_category": payload.project_category,
                "source_count": str(len(payload.sources)),
            },
        )

        ai_result = await self._provider.execute_structured(ai_request, LLMExtractionResponse)

        accepted, rejected, verify_warnings = verify_and_normalize_candidates(
            payload.project_id,
            ai_result.data,
            sources_by_id,
        )
        deduped = deduplicate_candidates(accepted)
        linked, link_warnings = flag_possible_duplicates_and_conflicts(deduped)
        all_warnings = list(dict.fromkeys([*verify_warnings, *link_warnings]))

        return ExtractionOutput(
            project_id=payload.project_id,
            run_id=f"ext_{uuid4().hex[:12]}",
            source_fingerprint=fingerprint,
            source_revisions=source_revisions,
            analyzed_source_count=len(payload.sources),
            provider=ai_result.provider,
            model=ai_result.model,
            prompt_version=ai_result.prompt_version,
            fallback_used=ai_result.fallback_used,
            retry_count=ai_result.retry_count,
            candidates=linked,
            rejected_candidates=rejected,
            warnings=all_warnings,
            created_at=datetime.now(UTC),
        )
