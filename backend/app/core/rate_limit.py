"""Bounded in-memory sliding-window rate limiter for API and AI abuse protection.

Note: This in-memory limiter protects single-instance deployments (development,
single-worker Uvicorn/Docker/Render). Multi-instance horizontal deployments should
add shared ingress or distributed rate limiting (e.g., Cloudflare/API Gateway/Redis)
in front of ClarifyFlow.
"""

from __future__ import annotations

import asyncio
import math
import time
from collections import OrderedDict, deque
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request, status

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings
from app.core.exceptions import AppError

RATE_LIMIT_BUCKETS = ("ai", "write", "read")


@dataclass(frozen=True, slots=True)
class BucketPolicy:
    """Sliding-window limit policy for one route tier."""

    max_requests: int
    window_seconds: int


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    """Result of checking a single request against a bucket limit."""

    allowed: bool
    limit: int
    remaining: int
    retry_after_seconds: int
    window_seconds: int


class RateLimitExceededError(AppError):
    """HTTP 429 error carrying Retry-After header metadata."""

    def __init__(
        self,
        message: str,
        *,
        retry_after_seconds: int,
        limit: int,
        window_seconds: int,
        bucket: str,
    ) -> None:
        super().__init__(
            message,
            code="RATE_LIMIT_EXCEEDED",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            details={
                "bucket": bucket,
                "limit": limit,
                "window_seconds": window_seconds,
                "retry_after_seconds": retry_after_seconds,
            },
        )
        self.retry_after_seconds = max(1, retry_after_seconds)
        self.limit = limit
        self.window_seconds = window_seconds
        self.bucket = bucket


class SlidingWindowRateLimiter:
    """Async-safe sliding-window rate limiter with LRU key eviction."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        policies: dict[str, BucketPolicy] | None = None,
        max_tracked_keys: int = 10_000,
    ) -> None:
        self._enabled = enabled
        self._policies = policies or {
            "ai": BucketPolicy(max_requests=20, window_seconds=60),
            "write": BucketPolicy(max_requests=60, window_seconds=60),
            "read": BucketPolicy(max_requests=180, window_seconds=60),
        }
        self._max_tracked_keys = max(100, max_tracked_keys)
        self._lock = asyncio.Lock()
        self._windows: OrderedDict[str, deque[float]] = OrderedDict()

    @classmethod
    def from_settings(cls, settings: Settings) -> SlidingWindowRateLimiter:
        """Build a rate limiter directly from validated backend Settings."""
        return cls(
            enabled=settings.rate_limit_enabled,
            policies={
                "ai": BucketPolicy(
                    max_requests=settings.ai_rate_limit_max_requests,
                    window_seconds=settings.ai_rate_limit_window_seconds,
                ),
                "write": BucketPolicy(
                    max_requests=settings.write_rate_limit_max_requests,
                    window_seconds=settings.write_rate_limit_window_seconds,
                ),
                "read": BucketPolicy(
                    max_requests=settings.read_rate_limit_max_requests,
                    window_seconds=settings.read_rate_limit_window_seconds,
                ),
            },
        )

    async def check(self, bucket: str, subject_key: str) -> RateLimitDecision:
        """Record a hit if under budget or return the exact retry-after window."""
        policy = self._policies.get(bucket)
        if not self._enabled or policy is None:
            limit = policy.max_requests if policy else 0
            window = policy.window_seconds if policy else 60
            return RateLimitDecision(
                allowed=True,
                limit=limit,
                remaining=limit,
                retry_after_seconds=0,
                window_seconds=window,
            )

        now = time.monotonic()
        cutoff = now - policy.window_seconds
        composite_key = f"{bucket}:{subject_key}"

        async with self._lock:
            timestamps = self._windows.get(composite_key)
            if timestamps is None:
                timestamps = deque()
                self._windows[composite_key] = timestamps
                while len(self._windows) > self._max_tracked_keys:
                    self._windows.popitem(last=False)
            else:
                self._windows.move_to_end(composite_key)

            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()

            if len(timestamps) >= policy.max_requests:
                oldest = timestamps[0]
                retry_after = max(1, math.ceil(oldest + policy.window_seconds - now))
                return RateLimitDecision(
                    allowed=False,
                    limit=policy.max_requests,
                    remaining=0,
                    retry_after_seconds=retry_after,
                    window_seconds=policy.window_seconds,
                )

            timestamps.append(now)
            remaining = max(0, policy.max_requests - len(timestamps))
            return RateLimitDecision(
                allowed=True,
                limit=policy.max_requests,
                remaining=remaining,
                retry_after_seconds=0,
                window_seconds=policy.window_seconds,
            )


def _get_limiter_from_request(request: Request) -> SlidingWindowRateLimiter | None:
    return getattr(request.app.state, "rate_limiter", None)


async def _enforce_bucket(
    bucket: str,
    request: Request,
    current_user: AuthenticatedUser,
) -> None:
    limiter = _get_limiter_from_request(request)
    if limiter is None:
        return

    # Always key by authenticated user identity so header spoofing cannot evade quotas.
    subject_key = current_user.user_id
    decision = await limiter.check(bucket, subject_key)
    request.state.rate_limit_decision = decision

    if not decision.allowed:
        label = (
            "AI inference"
            if bucket == "ai"
            else ("write" if bucket == "write" else "API")
        )
        raise RateLimitExceededError(
            f"Too many {label} requests. Please wait {decision.retry_after_seconds}s and retry.",
            retry_after_seconds=decision.retry_after_seconds,
            limit=decision.limit,
            window_seconds=decision.window_seconds,
            bucket=bucket,
        )


_AI_PATH_SUFFIXES = (
    "/extract",
    "/analyze-ambiguity",
    "/clarifications/generate",
    "/reconcile",
    "/briefs/generate",
    "/workflow/run-next",
)


def classify_rate_limit_bucket(method: str, path: str) -> str:
    """Classify an authenticated API request into ai, write, or read rate-limit tier."""
    normalized_method = method.upper()
    normalized_path = path.rstrip("/")
    if normalized_method == "POST" and normalized_path.endswith(_AI_PATH_SUFFIXES):
        return "ai"
    if normalized_method in {"POST", "PUT", "PATCH", "DELETE"}:
        return "write"
    return "read"


async def enforce_request_rate_limit(
    request: Request,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> None:
    """Router dependency enforcing per-user sliding-window limits after authentication."""
    bucket = classify_rate_limit_bucket(request.method, request.url.path)
    await _enforce_bucket(bucket, request, current_user)


async def require_ai_rate_limit(
    request: Request,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> None:
    """Enforce per-user rate limit on expensive AI generation/inference endpoints."""
    await _enforce_bucket("ai", request, current_user)


async def require_write_rate_limit(
    request: Request,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> None:
    """Enforce per-user rate limit on state-changing API mutations."""
    await _enforce_bucket("write", request, current_user)


async def require_read_rate_limit(
    request: Request,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> None:
    """Enforce per-user rate limit on project/workflow read endpoints."""
    await _enforce_bucket("read", request, current_user)


async def enforce_public_read_rate_limit(request: Request) -> None:
    """Enforce IP-keyed read rate limit on diagnostic endpoints usable without JWT in dev."""
    limiter = _get_limiter_from_request(request)
    if limiter is None:
        return
    client_host = request.client.host if request.client is not None else "unknown"
    decision = await limiter.check("read", f"public:{client_host}")
    request.state.rate_limit_decision = decision
    if not decision.allowed:
        raise RateLimitExceededError(
            f"Too many diagnostic requests. Please wait {decision.retry_after_seconds}s and retry.",
            retry_after_seconds=decision.retry_after_seconds,
            limit=decision.limit,
            window_seconds=decision.window_seconds,
            bucket="read",
        )
