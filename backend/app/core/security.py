"""ASGI security headers, request ID sanitization, and payload size enforcement."""

from __future__ import annotations

import json
import re
from uuid import uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send

_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SAFE_RESOURCE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_METHODS_WITH_BODY = frozenset({"POST", "PUT", "PATCH"})


def _has_unsafe_project_path_segment(path: str) -> str | None:
    """Validate identifier segments under /api/projects/ against injection/traversal."""
    if not path.startswith("/api/projects/"):
        return None
    remainder = path.removeprefix("/api/projects/")
    if not remainder:
        return None
    for segment in remainder.split("/"):
        if not segment:
            continue
        if not _SAFE_RESOURCE_SEGMENT_RE.match(segment):
            return segment
    return None


def _sanitize_request_id(raw_value: bytes | None) -> str:
    if raw_value is not None:
        decoded = raw_value.decode("latin-1", errors="ignore").strip()
        if _SAFE_REQUEST_ID_RE.match(decoded):
            return decoded
    return f"req_{uuid4().hex[:12]}"


class SecurityHardeningMiddleware:
    """Pure ASGI middleware enforcing body size caps, request IDs, and security headers."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        environment: str,
        max_body_bytes: int,
    ) -> None:
        self.app = app
        self._environment = environment
        self._max_body_bytes = max(1024, max_body_bytes)

    def _security_headers(self, path: str) -> list[tuple[bytes, bytes]]:
        headers: list[tuple[bytes, bytes]] = [
            (b"x-content-type-options", b"nosniff"),
            (b"x-frame-options", b"DENY"),
            (b"referrer-policy", b"strict-origin-when-cross-origin"),
            (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
            (b"x-permitted-cross-domain-policies", b"none"),
        ]
        if path.startswith("/api/"):
            headers.append((b"cache-control", b"no-store"))
            headers.append(
                (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'")
            )
        if self._environment in {"production", "staging"}:
            headers.append(
                (b"strict-transport-security", b"max-age=31536000; includeSubDomains")
            )
        return headers

    async def _send_json_error(
        self,
        send: Send,
        *,
        status_code: int,
        code: str,
        message: str,
        request_id: str,
        path: str,
        details: dict[str, object] | None = None,
    ) -> None:
        body = json.dumps(
            {
                "error": {
                    "code": code,
                    "message": message,
                    "details": details or {},
                }
            }
        ).encode("utf-8")
        headers: list[tuple[bytes, bytes]] = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
            (b"x-request-id", request_id.encode("ascii")),
            *self._security_headers(path),
        ]
        await send(
            {
                "type": "http.response.start",
                "status": status_code,
                "headers": headers,
            }
        )
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path: str = scope.get("path", "")
        method: str = str(scope.get("method", "GET")).upper()
        raw_headers = dict(scope.get("headers", []))
        request_id = _sanitize_request_id(raw_headers.get(b"x-request-id"))

        bad_segment = _has_unsafe_project_path_segment(path)
        if bad_segment is not None:
            await self._send_json_error(
                send,
                status_code=422,
                code="INVALID_RESOURCE_IDENTIFIER",
                message="Invalid resource identifier format in URL path.",
                request_id=request_id,
                path=path,
            )
            return

        # Validate declared Content-Length up front before reading request body.
        content_length_raw = raw_headers.get(b"content-length")
        if content_length_raw is not None:
            try:
                content_length = int(content_length_raw.decode("ascii"))
            except ValueError:
                await self._send_json_error(
                    send,
                    status_code=400,
                    code="INVALID_CONTENT_LENGTH",
                    message="Malformed Content-Length header.",
                    request_id=request_id,
                    path=path,
                )
                return
            if content_length < 0:
                await self._send_json_error(
                    send,
                    status_code=400,
                    code="INVALID_CONTENT_LENGTH",
                    message="Malformed Content-Length header.",
                    request_id=request_id,
                    path=path,
                )
                return
            if content_length > self._max_body_bytes:
                await self._send_json_error(
                    send,
                    status_code=413,
                    code="PAYLOAD_TOO_LARGE",
                    message=(
                        f"Request payload exceeds the maximum allowed size "
                        f"({self._max_body_bytes} bytes)."
                    ),
                    request_id=request_id,
                    path=path,
                    details={"max_bytes": self._max_body_bytes},
                )
                return

        replay_receive = receive
        if method in _METHODS_WITH_BODY:
            buffered_messages: list[Message] = []
            received_bytes = 0
            while True:
                msg = await receive()
                if msg["type"] == "http.disconnect":
                    return
                if msg["type"] != "http.request":
                    buffered_messages.append(msg)
                    continue
                chunk = msg.get("body", b"")
                received_bytes += len(chunk)
                if received_bytes > self._max_body_bytes:
                    await self._send_json_error(
                        send,
                        status_code=413,
                        code="PAYLOAD_TOO_LARGE",
                        message=(
                            f"Request payload exceeds the maximum allowed size "
                            f"({self._max_body_bytes} bytes)."
                        ),
                        request_id=request_id,
                        path=path,
                        details={"max_bytes": self._max_body_bytes},
                    )
                    return
                buffered_messages.append(msg)
                if not msg.get("more_body", False):
                    break

            idx = 0

            async def _replay_receive() -> Message:
                nonlocal idx
                if idx < len(buffered_messages):
                    item = buffered_messages[idx]
                    idx += 1
                    return item
                return {"type": "http.request", "body": b"", "more_body": False}

            replay_receive = _replay_receive

        async def send_with_security_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                existing_names = {name.lower() for name, _ in headers}
                if b"x-request-id" not in existing_names:
                    headers.append((b"x-request-id", request_id.encode("ascii")))
                for hdr_name, hdr_val in self._security_headers(path):
                    if hdr_name not in existing_names:
                        headers.append((hdr_name, hdr_val))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, replay_receive, send_with_security_headers)
