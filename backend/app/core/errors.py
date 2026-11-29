"""Standard error classes and FastAPI exception handlers."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError


class AppError(Exception):
    """Application-level error with an HTTP status code and error code."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: dict | None = None,
    ) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}
        super().__init__(message)


def _error_body(code: str, message: str, details: dict | None = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details or {}}}


def register_error_handlers(app: FastAPI) -> None:
    """Attach all exception handlers to the FastAPI application."""

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_body(exc.code, exc.message, exc.details),
        )

    @app.exception_handler(ValidationError)
    async def validation_error_handler(request: Request, exc: ValidationError) -> JSONResponse:
        details = {e["loc"][-1]: e["msg"] for e in exc.errors()}
        return JSONResponse(
            status_code=422,
            content=_error_body("VALIDATION_ERROR", "Validation failed", details),
        )

    @app.exception_handler(Exception)
    async def generic_error_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "unknown")
        import structlog

        structlog.get_logger().error(
            "unhandled_exception",
            exc=repr(exc),
            request_id=request_id,
        )
        return JSONResponse(
            status_code=500,
            content=_error_body(
                "SERVER_ERROR",
                "An unexpected error occurred.",
                {"request_id": request_id},
            ),
        )
