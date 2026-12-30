"""Typed request/response DTOs for API v1."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.contracts import IntegrationType, Role


class StrictDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginRequest(StrictDTO):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=256)
    workspace_id: UUID | None = None

    @field_validator("email")
    @classmethod
    def validate_email_format(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if " " in cleaned or cleaned.count("@") != 1:
            raise ValueError("Invalid email address format.")
        local, domain = cleaned.split("@", 1)
        if (
            not local
            or not domain
            or "." not in domain
            or domain.startswith(".")
            or domain.endswith(".")
        ):
            raise ValueError("Invalid email address format.")
        return cleaned


class WorkspaceSummary(StrictDTO):
    id: UUID
    name: str
    slug: str
    role: Role
    is_sensitive: bool


class AuthUserResponse(StrictDTO):
    user_id: UUID
    email: str
    display_name: str
    workspace_id: UUID
    workspace_name: str
    role: Role
    csrf_token: str
    available_workspaces: list[WorkspaceSummary]


class HealthResponse(StrictDTO):
    status: str
    component: str
    phase: str = "phase-0"


class IntegrationCreateRequest(StrictDTO):
    name: str = Field(min_length=2, max_length=120)
    integration_type: IntegrationType
    base_url: str | None = Field(default=None, max_length=512)
    api_secret: str | None = Field(default=None, max_length=4096)


class IntegrationResponse(StrictDTO):
    id: UUID
    workspace_id: UUID
    name: str
    integration_type: IntegrationType
    base_url: str | None
    is_enabled: bool
    secret_configured: bool
    webhook_token_prefix: str | None
    health_status: str
    last_verified_at: datetime | None
    created_at: datetime


class IntegrationCreateResponse(IntegrationResponse):
    """Returned ONCE on creation; ``webhook_bearer_token`` is never retrievable again."""

    webhook_bearer_token: str | None = None


class PaginatedIntegrations(StrictDTO):
    items: list[IntegrationResponse]
    next_cursor: str | None = None
