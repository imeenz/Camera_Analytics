"""Centralized domain exceptions and FastAPI exception handlers."""

from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..utils.logging_config import get_logger
from ..utils.security import sanitize_error_message
from .schemas.common import ErrorResponse

logger = get_logger(__name__)


class AppError(Exception):
    """Base application exception mapped cleanly to HTTP JSON errors."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        error: str = "application_error",
    ) -> None:
        self.message = sanitize_error_message(message)
        self.status_code = status_code
        self.error = error
        super().__init__(self.message)


class NotFoundError(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=status.HTTP_404_NOT_FOUND, error="not_found")


class ConflictError(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=status.HTTP_409_CONFLICT, error="conflict")


class PayloadTooLargeError(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            status_code=413,
            error="payload_too_large",
        )


class ValidationAppError(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=status.HTTP_400_BAD_REQUEST, error="validation_error")


def register_exception_handlers(app: FastAPI) -> None:
    """Attach consistent JSON exception handlers to the FastAPI app."""

    @app.exception_handler(AppError)
    async def _handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        payload = ErrorResponse(
            error=exc.error,
            detail=exc.message,
            status_code=exc.status_code,
        )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump())

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        safe_errors = [
            {
                "loc": err.get("loc"),
                "msg": sanitize_error_message(str(err.get("msg", ""))),
                "type": err.get("type"),
            }
            for err in exc.errors()
        ]
        payload = ErrorResponse(
            error="validation_error",
            detail="Request validation failed.",
            status_code=422,
            details=safe_errors,
        )
        return JSONResponse(status_code=422, content=payload.model_dump())

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        payload = ErrorResponse(
            error="http_error",
            detail=sanitize_error_message(str(exc.detail)),
            status_code=exc.status_code,
        )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump())

    @app.exception_handler(Exception)
    async def _handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        safe_detail = sanitize_error_message(str(exc))
        logger.exception("Unhandled server exception: %s", safe_detail)
        payload = ErrorResponse(
            error="internal_server_error",
            detail="An unexpected internal error occurred.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=payload.model_dump(),
        )
