"""Unit tests for the InMemoryProjectRepository implementation."""

import asyncio
from datetime import UTC, datetime

import pytest

from app.db.base import RepositoryConflictError, RepositoryNotFoundError
from app.db.memory import InMemoryProjectRepository
from app.schemas import (
    ClientConfirmationState,
    EvidenceOrigin,
    Project,
    SourceRecord,
    SourceType,
    WorkflowStatus,
)


def test_in_memory_repository_crud_and_isolation() -> None:
    async def run() -> None:
        repo = InMemoryProjectRepository()
        now = datetime.now(UTC)

        src = SourceRecord(
            source_id="src_001",
            project_id="proj_001",
            source_type=SourceType.WRITTEN_MESSAGE,
            content="Build a portfolio site.",
            entered_by="freelancer",
            evidence_origin=EvidenceOrigin.CLIENT_DIRECT,
            client_confirmation=ClientConfirmationState.UNVERIFIED,
            created_at=now,
            updated_at=now,
        )
        proj = Project(
            project_id="proj_001",
            title="Portfolio",
            category="website_development",
            created_at=now,
            updated_at=now,
            workflow_status=WorkflowStatus.INPUT_ADDED,
            sources=[src],
        )

        created = await repo.create_project(proj)
        assert created.project_id == "proj_001"
        assert len(created.sources) == 1

        # Mutating returned copy must not mutate internal repository state
        created.sources[0].content = "MUTATED"
        fetched = await repo.get_project("proj_001")
        assert fetched is not None
        assert fetched.sources[0].content == "Build a portfolio site."

        # Revision conflict detection
        with pytest.raises(RepositoryConflictError):
            await repo.update_source(
                "proj_001",
                src.model_copy(update={"content": "Updated", "revision": 2}),
                expected_revision=99,
            )

        with pytest.raises(RepositoryNotFoundError):
            await repo.update_source(
                "proj_001",
                src.model_copy(update={"source_id": "src_missing"}),
            )

        assert await repo.delete_source("proj_001", "src_001") is True
        assert await repo.delete_source("proj_001", "src_001") is False
        assert await repo.delete_project("proj_001") is True
        assert await repo.delete_project("proj_001") is False

    asyncio.run(run())
