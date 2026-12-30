"""Typed application exceptions and standardized safe HTTP error responses."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import request_id_ctx

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Base exception for expected, client-facing application errors."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or []
        self.headers = headers or {}


class DatabaseUnavailableError(AppError):
    """Raised when PostgreSQL cannot serve a request (never exposes DSN or driver internals)."""

    def __init__(self, message: str = "Database is currently unavailable.") -> None:
        super().__init__(code="DATABASE_UNAVAILABLE", message=message, status_code=503)


class ResourceNotFoundError(AppError):
    """Raised when a requested resource does not exist."""

    def __init__(self, message: str = "Requested resource was not found.") -> None:
        super().__init__(code="NOT_FOUND", message=message, status_code=404)


class ValidationAppError(AppError):
    """Raised for domain-level validation failures."""

    def __init__(
        self,
        message: str = "Request validation failed.",
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(code="VALIDATION_ERROR", message=message, status_code=422, details=details)


class ConflictError(AppError):
    """Raised when an operation conflicts with existing state."""

    def __init__(self, message: str = "Resource conflict.", code: str = "CONFLICT") -> None:
        super().__init__(code=code, message=message, status_code=409)


class UnauthorizedError(AppError):
    """Raised when authentication fails or credentials/tokens are invalid."""

    def __init__(
        self,
        message: str = "Authentication required.",
        code: str = "UNAUTHORIZED",
    ) -> None:
        super().__init__(code=code, message=message, status_code=401)


class ForbiddenError(AppError):
    """Raised when an authenticated principal lacks required role/permission or membership."""

    def __init__(
        self,
        message: str = "You do not have permission to perform this action.",
        code: str = "FORBIDDEN",
    ) -> None:
        super().__init__(code=code, message=message, status_code=403)


class RateLimitExceededError(AppError):
    """Raised when a caller exceeds an endpoint rate-limit policy."""

    def __init__(
        self,
        *,
        retry_after_seconds: int,
        message: str = "Too many requests. Please try again later.",
    ) -> None:
        safe_retry = max(1, retry_after_seconds)
        super().__init__(
            code="RATE_LIMIT_EXCEEDED",
            message=message,
            status_code=429,
            headers={"Retry-After": str(safe_retry)},
        )
        self.retry_after_seconds = safe_retry


def build_error_response(
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Construct the canonical Phase 0 JSON error envelope."""
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or [],
                "request_id": request_id_ctx.get(),
            }
        },
        headers=headers,
    )


_HTTP_STATUS_CODES: dict[int, str] = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
    429: "TOO_MANY_REQUESTS",
    503: "SERVICE_UNAVAILABLE",
}


def register_exception_handlers(app: FastAPI) -> None:
    """Register centralized exception handlers ensuring no stack traces leak to clients."""

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        if exc.status_code >= 500:
            logger.error("Application error", extra={"error_code": exc.code})
        return build_error_response(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            details=exc.details,
            headers=exc.headers or None,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_STATUS_CODES.get(exc.status_code, "HTTP_ERROR")
        message = str(exc.detail) if exc.status_code < 500 else "An unexpected error occurred."
        return build_error_response(
            status_code=exc.status_code,
            code=code,
            message=message,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        safe_details = [
            {
                "loc": [str(part) for part in err.get("loc", ())],
                "message": str(err.get("msg", "Invalid value")),
                "type": str(err.get("type", "validation_error")),
            }
            for err in exc.errors()
        ]
        return build_error_response(
            status_code=422,
            code="VALIDATION_ERROR",
            message="Request validation failed.",
            details=safe_details,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled server exception",
            extra={"method": request.method, "path": request.url.path},
            exc_info=exc,
        )
        response = build_error_response(
            status_code=500,
            code="INTERNAL_SERVER_ERROR",
            message="An internal server error occurred.",
        )
        # Starlette's ServerErrorMiddleware executes outside user middleware; apply headers here
        # so unhandled 500 JSON responses still carry SEC-002 security headers.
        settings = getattr(request.app.state, "settings", None)
        if settings is not None:
            from starlette.datastructures import MutableHeaders

            from app.core.middleware import apply_security_headers

            apply_security_headers(
                MutableHeaders(raw=response.raw_headers),
                settings=settings,
                path=request.url.path,
            )
        return response
