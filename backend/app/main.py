"""FastAPI application factory with security headers, strict CORS, and error envelopes."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.errors import register_exception_handlers
from app.api.routes import (
    auth,
    evaluation,
    health,
    incidents,
    integrations,
    reasoning,
    webhooks,
    workspaces,
)
from app.config import Settings, get_settings
from app.domain.contracts import ErrorEnvelope


def create_app(settings_override: Settings | None = None) -> FastAPI:
    settings = settings_override or get_settings()

    app = FastAPI(
        title="ECHO-PROOF DIAGNOSIS API",
        version="0.1.0",
        docs_url="/api/docs" if settings.app_env != "production" else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if settings.app_env != "production" else None,
    )

    if settings_override is not None:
        app.dependency_overrides[get_settings] = lambda: settings_override

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Idempotency-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def request_id_and_security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        incoming_rid = request.headers.get("x-request-id")
        rid = incoming_rid if incoming_rid and len(incoming_rid) <= 64 else str(uuid4())
        request.state.request_id = rid
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Cache-Control"] = "no-store"
        return response

    register_exception_handlers(app)

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(workspaces.router)
    app.include_router(integrations.router)
    app.include_router(webhooks.router)
    app.include_router(incidents.router)
    app.include_router(reasoning.router)
    app.include_router(evaluation.router)

    default_openapi = app.openapi

    def custom_openapi() -> dict[str, object]:
        schema = default_openapi()
        components = schema.setdefault("components", {})
        if isinstance(components, dict):
            schemas = components.setdefault("schemas", {})
            if isinstance(schemas, dict):
                schemas.setdefault("ErrorEnvelope", ErrorEnvelope.model_json_schema())
        return schema

    app.openapi = custom_openapi  # type: ignore[method-assign]

    return app

