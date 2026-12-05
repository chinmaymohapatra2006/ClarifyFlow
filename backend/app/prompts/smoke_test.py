"""Minimal structured-output smoke-test task for AI infrastructure verification."""

from pydantic import BaseModel, ConfigDict, Field

from app.prompts.base import PromptTemplate
from app.providers.contracts import EngineName


class SmokeTestExtractionResult(BaseModel):
    """Minimal schema used strictly for provider infrastructure smoke testing."""

    model_config = ConfigDict(extra="forbid")

    project_category: str = Field(
        ...,
        min_length=1,
        description="Inferred category identifier or label from the request.",
    )
    stated_platform: str = Field(
        ...,
        min_length=1,
        description="Explicitly stated target platform (e.g. Android, Web, or unknown).",
    )
    evidence_phrase: str = Field(
        ...,
        min_length=1,
        description="Exact verbatim phrase from the request supporting the platform.",
    )


SMOKE_TEST_PROMPT = PromptTemplate(
    engine_name=EngineName.SMOKE_TEST,
    task_name="infrastructure_smoke_test",
    prompt_version="smoke-v1",
    task_instructions=(
        "Extract the project category, the explicitly stated platform, and the exact "
        "supporting evidence phrase from the short client request."
    ),
    temperature=0.0,
    max_output_tokens=512,
)
