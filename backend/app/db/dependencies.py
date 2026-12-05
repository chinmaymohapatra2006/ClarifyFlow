"""Dependency providers for replaceable repository implementations."""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.db.base import ProjectRepository
from app.db.memory import InMemoryProjectRepository
from app.db.supabase_repo import SupabaseProjectRepository


@lru_cache
def _get_in_memory_repository() -> InMemoryProjectRepository:
    return InMemoryProjectRepository()


def get_project_repository(
    settings: Annotated[Settings, Depends(get_settings)],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ProjectRepository:
    """Return the configured ProjectRepository scoped to the verified caller."""
    if settings.storage_backend == "memory":
        return _get_in_memory_repository()

    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise RuntimeError("Supabase persistence configuration is incomplete.")

    return SupabaseProjectRepository(
        supabase_url=settings.supabase_url,
        publishable_key=settings.supabase_publishable_key,
        access_token=current_user.access_token,
        timeout_seconds=settings.supabase_timeout_seconds,
    )
