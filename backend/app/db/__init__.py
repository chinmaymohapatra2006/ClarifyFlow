"""Database access abstraction layer."""

from app.db.base import (
    ProjectRepository,
    RepositoryConflictError,
    RepositoryError,
    RepositoryNotFoundError,
    RepositoryUnavailableError,
)
from app.db.dependencies import get_project_repository
from app.db.memory import InMemoryProjectRepository
from app.db.supabase_repo import SupabaseProjectRepository

__all__ = [
    "InMemoryProjectRepository",
    "ProjectRepository",
    "RepositoryConflictError",
    "RepositoryError",
    "RepositoryNotFoundError",
    "RepositoryUnavailableError",
    "SupabaseProjectRepository",
    "get_project_repository",
]
