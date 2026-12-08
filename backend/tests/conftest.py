"""Shared pytest fixtures for ClarifyFlow backend tests."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.brief_store import (
    BriefFlightCoordinator,
    InMemoryBriefStore,
    get_brief_flight_coordinator,
    get_brief_store,
    get_in_memory_brief_store,
)
from app.db.clarification_store import (
    ClarificationFlightCoordinator,
    InMemoryClarificationStore,
    get_clarification_flight_coordinator,
    get_clarification_store,
)
from app.db.dependencies import get_project_repository
from app.db.memory import InMemoryProjectRepository
from app.db.reconciliation_store import (
    InMemoryReconciliationStore,
    ReconciliationFlightCoordinator,
    get_in_memory_reconciliation_store,
    get_reconciliation_flight_coordinator,
    get_reconciliation_store,
)
from app.main import create_app
from app.services.ambiguity_service import (
    InMemoryAmbiguityRunStore,
    get_ambiguity_run_store,
)
from app.services.extraction_service import (
    InMemoryExtractionRunStore,
    get_extraction_run_store,
)


@pytest.fixture(autouse=True, scope="session")
def _isolate_settings_from_local_dotenv() -> Iterator[None]:
    """Prevent a developer's local backend/.env from polluting deterministic unit tests."""
    from app.core.config import get_settings

    original_env_file = Settings.model_config.get("env_file")
    Settings.model_config["env_file"] = None
    get_settings.cache_clear()
    try:
        yield
    finally:
        Settings.model_config["env_file"] = original_env_file
        get_settings.cache_clear()


@pytest.fixture
def test_settings() -> Settings:
    """Return isolated test settings without requiring external credentials."""
    return Settings(
        app_name="clarifyflow-backend",
        app_version="0.1.0",
        environment="test",
        cors_origins=["http://localhost:5173"],
        gemini_api_key="super-secret-gemini-key-should-never-leak",
        groq_api_key="super-secret-groq-key-should-never-leak",
        supabase_service_role_key="super-secret-supabase-key",
        database_url="postgresql://user:password@localhost:5432/clarifyflow",
    )


@pytest.fixture
def repository() -> InMemoryProjectRepository:
    """Provide an isolated in-memory repository per test."""
    return InMemoryProjectRepository()


@pytest.fixture
def extraction_run_store() -> InMemoryExtractionRunStore:
    """Provide an isolated in-memory extraction run store per test."""
    return InMemoryExtractionRunStore()


@pytest.fixture
def ambiguity_run_store() -> InMemoryAmbiguityRunStore:
    """Provide an isolated in-memory ambiguity run store per test."""
    return InMemoryAmbiguityRunStore()


@pytest.fixture
def clarification_store() -> InMemoryClarificationStore:
    """Provide an isolated in-memory Engine 3 store per test."""
    return InMemoryClarificationStore()


@pytest.fixture
def clarification_flights() -> ClarificationFlightCoordinator:
    """Provide an isolated single-flight coordinator per test."""
    return ClarificationFlightCoordinator()


@pytest.fixture
def reconciliation_store() -> InMemoryReconciliationStore:
    """Provide an isolated in-memory reconciliation store per test."""
    return InMemoryReconciliationStore()


@pytest.fixture
def reconciliation_flights() -> ReconciliationFlightCoordinator:
    """Provide an isolated reconciliation flight coordinator per test."""
    return ReconciliationFlightCoordinator()


@pytest.fixture
def brief_store() -> InMemoryBriefStore:
    """Provide an isolated in-memory Engine 4 brief store per test."""
    return InMemoryBriefStore()


@pytest.fixture
def brief_flights() -> BriefFlightCoordinator:
    """Provide an isolated single-flight coordinator for briefs per test."""
    return BriefFlightCoordinator()


@pytest.fixture
def client(
    test_settings: Settings,
    repository: InMemoryProjectRepository,
    extraction_run_store: InMemoryExtractionRunStore,
    ambiguity_run_store: InMemoryAmbiguityRunStore,
    clarification_store: InMemoryClarificationStore,
    clarification_flights: ClarificationFlightCoordinator,
    reconciliation_store: InMemoryReconciliationStore,
    reconciliation_flights: ReconciliationFlightCoordinator,
    brief_store: InMemoryBriefStore,
    brief_flights: BriefFlightCoordinator,
) -> TestClient:
    """Return a FastAPI TestClient configured with isolated settings and repository."""
    from app.core.config import get_settings

    application = create_app(test_settings)
    application.dependency_overrides[get_settings] = lambda: test_settings
    application.dependency_overrides[get_project_repository] = lambda: repository
    application.dependency_overrides[get_extraction_run_store] = lambda: extraction_run_store
    application.dependency_overrides[get_ambiguity_run_store] = lambda: ambiguity_run_store
    application.dependency_overrides[get_clarification_store] = lambda: clarification_store
    application.dependency_overrides[get_clarification_flight_coordinator] = (
        lambda: clarification_flights
    )
    application.dependency_overrides[get_reconciliation_store] = lambda: reconciliation_store
    application.dependency_overrides[get_in_memory_reconciliation_store] = (
        lambda: reconciliation_store
    )
    application.dependency_overrides[get_reconciliation_flight_coordinator] = (
        lambda: reconciliation_flights
    )
    application.dependency_overrides[get_brief_store] = lambda: brief_store
    application.dependency_overrides[get_in_memory_brief_store] = lambda: brief_store
    application.dependency_overrides[get_brief_flight_coordinator] = lambda: brief_flights
    return TestClient(application, raise_server_exceptions=False)
