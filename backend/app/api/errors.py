"""Centralized error handling returning stable envelopes with zero tracebacks."""

from __future__ import annotations

import logging
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.domain.contracts import ErrorEnvelope

logger = logging.getLogger("echoproof.api")


class APIError(Exception):
    """Domain/HTTP error mapped cleanly to ErrorEnvelope."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.retryable = retryable


def _request_id(request: Request) -> str:
    rid = getattr(request.state, "request_id", None)
    return str(rid) if rid else str(uuid4())


def _envelope_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    retryable: bool = False,
) -> JSONResponse:
    body = ErrorEnvelope(
        code=code,
        message=message,
        request_id=_request_id(request),
        retryable=retryable,
    )
    return JSONResponse(status_code=status_code, content=body.model_dump())


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(APIError)
    async def handle_api_error(request: Request, exc: APIError) -> JSONResponse:
        return _envelope_response(
            request,
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            retryable=exc.retryable,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Summarize invalid field paths without echoing sensitive submitted values.
        fields: list[str] = []
        for err in exc.errors()[:5]:
            loc = ".".join(str(p) for p in err.get("loc", ()))
            msg = str(err.get("msg", "invalid value"))
            fields.append(f"{loc}: {msg}" if loc else msg)
        detail = "; ".join(fields) if fields else "Request payload validation failed."
        return _envelope_response(
            request,
            status_code=422,
            code="VALIDATION_ERROR",
            message=detail,
            retryable=False,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code_map = {
            400: "BAD_REQUEST",
            401: "AUTH_REQUIRED",
            403: "AUTH_FORBIDDEN",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            409: "CONFLICT",
            429: "RATE_LIMITED",
            503: "SERVICE_UNAVAILABLE",
        }
        return _envelope_response(
            request,
            status_code=exc.status_code,
            code=code_map.get(exc.status_code, "HTTP_ERROR"),
            message=str(exc.detail) if isinstance(exc.detail, str) else "Request failed.",
            retryable=exc.status_code in {429, 503},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        rid = _request_id(request)
        logger.exception("Unhandled exception request_id=%s", rid, exc_info=exc)
        payload: dict[str, Any] = ErrorEnvelope(
            code="INTERNAL_ERROR",
            message="An internal error occurred.",
            request_id=rid,
            retryable=False,
        ).model_dump()
        return JSONResponse(status_code=500, content=payload)
