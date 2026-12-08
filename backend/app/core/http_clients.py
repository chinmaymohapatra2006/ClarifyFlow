"""Shared pooled httpx.AsyncClient lifecycle management for external HTTP APIs."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any

import httpx

_pooled_clients: dict[str, httpx.AsyncClient] = {}


def get_shared_async_client(
    name: str,
    *,
    base_url: str = "",
    timeout_seconds: float = 30.0,
) -> httpx.AsyncClient:
    """Return a shared, connection-pooled httpx.AsyncClient for a named external service."""
    client = _pooled_clients.get(name)
    if client is not None and not client.is_closed:
        return client
    client = httpx.AsyncClient(
        base_url=base_url,
        timeout=timeout_seconds,
        limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
    )
    _pooled_clients[name] = client
    return client


class ScopedRestClient:
    """Per-request header/timeout wrapper around a shared pooled httpx.AsyncClient."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        base_headers: Mapping[str, str],
        timeout_seconds: float,
    ) -> None:
        self._client = client
        self._base_headers = dict(base_headers)
        self._timeout = timeout_seconds

    def _merge_headers(self, headers: Mapping[str, str] | None) -> dict[str, str]:
        if not headers:
            return dict(self._base_headers)
        merged = dict(self._base_headers)
        merged.update(headers)
        return merged

    async def get(self, url: str, **kwargs: Any) -> httpx.Response:
        kwargs["headers"] = self._merge_headers(kwargs.pop("headers", None))
        kwargs.setdefault("timeout", self._timeout)
        return await self._client.get(url, **kwargs)

    async def post(self, url: str, **kwargs: Any) -> httpx.Response:
        kwargs["headers"] = self._merge_headers(kwargs.pop("headers", None))
        kwargs.setdefault("timeout", self._timeout)
        return await self._client.post(url, **kwargs)

    async def patch(self, url: str, **kwargs: Any) -> httpx.Response:
        kwargs["headers"] = self._merge_headers(kwargs.pop("headers", None))
        kwargs.setdefault("timeout", self._timeout)
        return await self._client.patch(url, **kwargs)

    async def delete(self, url: str, **kwargs: Any) -> httpx.Response:
        kwargs["headers"] = self._merge_headers(kwargs.pop("headers", None))
        kwargs.setdefault("timeout", self._timeout)
        return await self._client.delete(url, **kwargs)


@asynccontextmanager
async def open_supabase_rest_client(
    *,
    rest_url: str,
    headers: Mapping[str, str],
    timeout_seconds: float,
    transport: httpx.AsyncBaseTransport | None = None,
) -> AsyncIterator[httpx.AsyncClient | ScopedRestClient]:
    """Yield a transport-isolated test client or a shared pooled PostgREST client."""
    if transport is not None:
        async with httpx.AsyncClient(
            base_url=rest_url,
            headers=headers,
            timeout=timeout_seconds,
            transport=transport,
        ) as client:
            yield client
        return

    shared = get_shared_async_client(
        f"supabase_rest:{rest_url}",
        base_url=rest_url,
        timeout_seconds=timeout_seconds,
    )
    yield ScopedRestClient(shared, base_headers=headers, timeout_seconds=timeout_seconds)


async def close_shared_async_clients() -> None:
    """Close all pooled async HTTP clients cleanly during application shutdown."""
    clients = list(_pooled_clients.values())
    _pooled_clients.clear()
    for client in clients:
        if not client.is_closed:
            await client.aclose()
