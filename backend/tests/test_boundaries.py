"""Tests verifying AI engine and provider module boundaries."""

import asyncio

import pytest

from app.engines import (
    AmbiguityDetectionEngine,
    BriefGenerationEngine,
    ClarificationIntelligenceEngine,
    RequirementExtractionEngine,
)
from app.engines.ambiguity import AmbiguityInput
from app.engines.brief import BriefGenerationInput
from app.engines.clarification import ClarificationInput
from app.engines.extraction import ExtractionInput
from app.orchestration import AnalysisPipeline
from app.providers import AIProviderKind, ProviderRequest, ProviderResponse


class DummyProvider:
    """Minimal provider stub used only to verify dependency injection boundaries."""

    kind = AIProviderKind.MOCK

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        return ProviderResponse(
            provider=AIProviderKind.MOCK,
            model="stub",
            content="",
        )


def test_engines_are_isolated_and_not_implemented_in_prompt_1() -> None:
    provider = DummyProvider()
    extraction = RequirementExtractionEngine(provider)
    ambiguity = AmbiguityDetectionEngine(provider)
    clarification = ClarificationIntelligenceEngine(provider)
    brief = BriefGenerationEngine(provider)
    pipeline = AnalysisPipeline(extraction, ambiguity, clarification, brief)

    async def verify() -> None:
        with pytest.raises(NotImplementedError):
            await extraction.run(ExtractionInput(project_id="proj-1"))

        with pytest.raises(NotImplementedError):
            await ambiguity.run(AmbiguityInput(project_id="proj-1"))

        with pytest.raises(NotImplementedError):
            await clarification.run(ClarificationInput(project_id="proj-1"))

        with pytest.raises(NotImplementedError):
            await brief.run(BriefGenerationInput(project_id="proj-1"))

        with pytest.raises(NotImplementedError):
            await pipeline.execute(project_id="proj-1", sources=[])

    asyncio.run(verify())
