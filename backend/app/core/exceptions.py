"""Centralized application exceptions and FastAPI error handlers."""

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class RepositoryError(Exception):
    """Base storage error insulated from backend-specific driver exceptions."""


class RepositoryNotFoundError(RepositoryError):
    """Raised when a requested project or source does not exist or is inaccessible."""


class RepositoryConflictError(RepositoryError):
    """Raised on conflicting state or optimistic concurrency revision mismatch."""


class RepositoryUnavailableError(RepositoryError):
    """Raised when the backing database service cannot be reached or times out."""


logger = logging.getLogger(__name__)


class AppError(Exception):
    """Base application exception with HTTP status code and safe client message."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "app_error",
        status_code: int = status.HTTP_400_BAD_REQUEST,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details or {}


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers on the FastAPI application."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        logger.warning(
            "Handled application error: %s",
            exc.code,
            extra={"path": request.url.path, "status_code": exc.status_code},
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        logger.warning(
            "Request validation failed",
            extra={"path": request.url.path, "status_code": status.HTTP_422_UNPROCESSABLE_ENTITY},
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "Request validation failed.",
                    "details": {"errors": jsonable_encoder(exc.errors())},
                }
            },
        )

    @app.exception_handler(RepositoryError)
    async def handle_repository_error(request: Request, exc: RepositoryError) -> JSONResponse:
        if isinstance(exc, RepositoryNotFoundError):
            http_status = status.HTTP_404_NOT_FOUND
            code = "NOT_FOUND"
            message = "The requested resource was not found."
        elif isinstance(exc, RepositoryConflictError):
            http_status = status.HTTP_409_CONFLICT
            code = "CONFLICT"
            message = "Conflicting update detected. Refresh and retry."
        elif isinstance(exc, RepositoryUnavailableError):
            http_status = status.HTTP_503_SERVICE_UNAVAILABLE
            code = "DATABASE_UNAVAILABLE"
            message = "Database service is temporarily unavailable."
        else:
            http_status = status.HTTP_500_INTERNAL_SERVER_ERROR
            code = "REPOSITORY_ERROR"
            message = "A storage error occurred while processing the request."

        logger.warning(
            "Handled repository error: %s",
            code,
            extra={"path": request.url.path, "status_code": http_status},
        )
        return JSONResponse(
            status_code=http_status,
            content={
                "error": {
                    "code": code,
                    "message": message,
                    "details": {},
                }
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "Unhandled server error",
            exc_info=exc,
            extra={"path": request.url.path, "status_code": status.HTTP_500_INTERNAL_SERVER_ERROR},
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": {
                    "code": "internal_server_error",
                    "message": "An unexpected error occurred.",
                    "details": {},
                }
            },
        )
