"""Server-side Supabase Auth bearer token verification and user identity dependency."""

import asyncio
import base64
import hashlib
import json
import logging
import time
from collections import OrderedDict
from typing import Annotated

import httpx
from fastapi import Depends, Header, status
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.core.http_clients import get_shared_async_client

logger = logging.getLogger(__name__)


class AuthenticatedUser(BaseModel):
    """Verified caller identity extracted from Supabase Auth or local dev mode."""

    user_id: str = Field(..., min_length=1)
    email: str | None = Field(default=None)
    access_token: str = Field(default="", repr=False)


MAX_BEARER_TOKEN_LENGTH = 8192
_TOKEN_CACHE_TTL_SECONDS = 30.0
_TOKEN_CACHE_MAX_ENTRIES = 2048
_token_cache_lock = asyncio.Lock()
_token_cache: OrderedDict[str, tuple[AuthenticatedUser, float]] = OrderedDict()


def _extract_jwt_expiry(token: str) -> float | None:
    """Decode unverified JWT exp solely to bound local cache TTL after server verification."""
    parts = token.split(".")
    if len(parts) != 3:
        return None
    try:
        payload_b64 = parts[1] + ("=" * ((4 - len(parts[1]) % 4) % 4))
        payload = json.loads(base64.urlsafe_b64decode(payload_b64.encode("ascii")))
        exp = payload.get("exp")
        return float(exp) if isinstance(exp, int | float) else None
    except Exception:
        return None


def _token_cache_key(supabase_url: str, token: str) -> str:
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    return f"{supabase_url.rstrip('/')}:{digest}"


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

    cache_key = _token_cache_key(settings.supabase_url, token)
    if transport is None:
        now = time.time()
        async with _token_cache_lock:
            cached = _token_cache.get(cache_key)
            if cached is not None:
                user, expires_at = cached
                if expires_at > now:
                    _token_cache.move_to_end(cache_key)
                    return user
                _token_cache.pop(cache_key, None)

    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/user"
    headers = {
        "apikey": settings.supabase_publishable_key,
        "Authorization": f"Bearer {token}",
    }

    try:
        if transport is not None:
            async with httpx.AsyncClient(
                timeout=settings.supabase_timeout_seconds,
                transport=transport,
            ) as client:
                response = await client.get(url, headers=headers)
        else:
            client = get_shared_async_client(
                "supabase_auth",
                timeout_seconds=settings.supabase_timeout_seconds,
            )
            response = await client.get(
                url,
                headers=headers,
                timeout=settings.supabase_timeout_seconds,
            )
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

    verified_user = AuthenticatedUser(
        user_id=user_id,
        email=payload.get("email"),
        access_token=token,
    )

    if transport is None:
        now = time.time()
        ttl_deadline = now + _TOKEN_CACHE_TTL_SECONDS
        jwt_exp = _extract_jwt_expiry(token)
        if jwt_exp is not None:
            ttl_deadline = min(ttl_deadline, jwt_exp)
        if ttl_deadline > now:
            async with _token_cache_lock:
                _token_cache[cache_key] = (verified_user, ttl_deadline)
                _token_cache.move_to_end(cache_key)
                while len(_token_cache) > _TOKEN_CACHE_MAX_ENTRIES:
                    _token_cache.popitem(last=False)

    return verified_user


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
