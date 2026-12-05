"""Server-side Supabase Auth bearer token verification and user identity dependency."""

import logging
from typing import Annotated

import httpx
from fastapi import Depends, Header, status
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError

logger = logging.getLogger(__name__)


class AuthenticatedUser(BaseModel):
    """Verified caller identity extracted from Supabase Auth or local dev mode."""

    user_id: str = Field(..., min_length=1)
    email: str | None = Field(default=None)
    access_token: str = Field(default="", repr=False)


MAX_BEARER_TOKEN_LENGTH = 8192


def _extract_bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise AppError(
            "Authentication required. Provide a Bearer access token.",
            code="UNAUTHORIZED",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise AppError(
            "Invalid Authorization header format. Expected 'Bearer <token>'.",
            code="UNAUTHORIZED",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    token = parts[1].strip()
    if len(token) > MAX_BEARER_TOKEN_LENGTH or any(
        ch.isspace() or ord(ch) < 32 for ch in token
    ):
        raise AppError(
            "Malformed authentication bearer token.",
            code="UNAUTHORIZED",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return token


async def verify_supabase_access_token(
    token: str,
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> AuthenticatedUser:
    """Verify a Supabase JWT via Supabase Auth /auth/v1/user without trusting client claims."""
    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise AppError(
            "Authentication service is not configured.",
            code="AUTH_NOT_CONFIGURED",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/user"
    headers = {
        "apikey": settings.supabase_publishable_key,
        "Authorization": f"Bearer {token}",
    }

    try:
        async with httpx.AsyncClient(
            timeout=settings.supabase_timeout_seconds,
            transport=transport,
        ) as client:
            response = await client.get(url, headers=headers)
    except httpx.HTTPError as exc:
        logger.warning("Supabase Auth verification request failed: %s", type(exc).__name__)
        raise AppError(
            "Authentication service is temporarily unavailable.",
            code="AUTH_SERVICE_UNAVAILABLE",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc

    if response.status_code != status.HTTP_200_OK:
        raise AppError(
            "Invalid or expired authentication token.",
            code="UNAUTHORIZED",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    payload = response.json()
    user_id = payload.get("id")
    if not isinstance(user_id, str) or not user_id.strip():
        raise AppError(
            "Authenticated user identity is missing from token response.",
            code="UNAUTHORIZED",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    return AuthenticatedUser(
        user_id=user_id,
        email=payload.get("email"),
        access_token=token,
    )


async def get_current_user(
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header()] = None,
) -> AuthenticatedUser:
    """Resolve the current user; require verified JWT in Supabase persistence mode."""
    if settings.storage_backend == "memory":
        if settings.environment in {"production", "staging"}:
            raise AppError(
                "Authentication is required in non-development environments.",
                code="UNAUTHORIZED",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        return AuthenticatedUser(user_id="dev-local-user", access_token="")

    token = _extract_bearer_token(authorization)
    return await verify_supabase_access_token(token, settings)
