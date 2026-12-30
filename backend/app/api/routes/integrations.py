"""Workspace-scoped monitoring integrations API (Phase 0 safe CRUD + secret masking)."""

from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import urlparse
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.adapters.crypto import KeyRing, generate_opaque_token, hash_token
from app.adapters.monitoring import JaegerAdapter, LokiAdapter, PrometheusAdapter
from app.adapters.ssrf import SafeHTTPClient, SSRFBlockedError
from app.api.errors import APIError
from app.api.schemas import (
    IntegrationCreateRequest,
    IntegrationCreateResponse,
    IntegrationResponse,
    PaginatedIntegrations,
)
from app.auth.security import AuthContext, get_auth_context, require_role
from app.config import Settings, get_settings
from app.db.base import get_db
from app.db.models import AuditEvent, Integration
from app.domain.contracts import IntegrationType, Role

router = APIRouter(prefix="/api/v1/integrations", tags=["integrations"])


def _validate_base_url(base_url: str | None, settings: Settings) -> str | None:
    if base_url is None:
        return None
    cleaned = base_url.strip()
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise APIError(
            status_code=422,
            code="INVALID_INTEGRATION_URL",
            message="Integration URL must use http or https with an explicit hostname.",
        )
    if parsed.username or parsed.password:
        raise APIError(
            status_code=422,
            code="CREDENTIALS_IN_URL_FORBIDDEN",
            message="Do not embed credentials inside integration URLs.",
        )
    if parsed.hostname.lower() not in settings.allowed_monitoring_hosts_list:
        raise APIError(
            status_code=422,
            code="HOST_NOT_ALLOWLISTED",
            message="Integration host is not in MONITORING_ALLOWED_HOSTS.",
        )
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if port not in settings.allowed_monitoring_ports_set:
        raise APIError(
            status_code=422,
            code="PORT_NOT_ALLOWLISTED",
            message="Integration port is not in MONITORING_ALLOWED_PORTS.",
        )
    return cleaned.rstrip("/")


def _to_response(row: Integration) -> IntegrationResponse:
    return IntegrationResponse(
        id=row.id,
        workspace_id=row.workspace_id,
        name=row.name,
        integration_type=IntegrationType(row.integration_type),
        base_url=row.base_url,
        is_enabled=row.is_enabled,
        secret_configured=row.secret_configured,
        webhook_token_prefix=row.webhook_token_prefix,
        health_status=row.health_status,
        last_verified_at=row.last_verified_at,
        created_at=row.created_at,
    )


@router.get("", response_model=PaginatedIntegrations)
def list_integrations(
    limit: int = Query(default=25, ge=1, le=100),
    ctx: AuthContext = Depends(get_auth_context),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> PaginatedIntegrations:
    rows = (
        db.execute(
            select(Integration)
            .where(Integration.workspace_id == ctx.workspace_id)
            .order_by(Integration.created_at.desc(), Integration.id.asc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return PaginatedIntegrations(items=[_to_response(r) for r in rows], next_cursor=None)


@router.get("/{integration_id}", response_model=IntegrationResponse)
def get_integration(
    integration_id: UUID,
    ctx: AuthContext = Depends(get_auth_context),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> IntegrationResponse:
    row = db.execute(
        select(Integration).where(
            Integration.id == integration_id,
            Integration.workspace_id == ctx.workspace_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise APIError(
            status_code=404,
            code="INTEGRATION_NOT_FOUND",
            message="Integration not found.",
        )
    return _to_response(row)


@router.post("", response_model=IntegrationCreateResponse, status_code=201)
def create_integration(
    payload: IntegrationCreateRequest,
    ctx: AuthContext = Depends(require_role(Role.ADMIN)),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> IntegrationCreateResponse:
    safe_url = _validate_base_url(payload.base_url, settings)

    encrypted_cred: str | None = None
    secret_configured = False
    if payload.api_secret:
        keyring = KeyRing(settings.parsed_encryption_keys(), settings.encryption_active_key_id)
        encrypted_cred = keyring.encrypt(payload.api_secret)
        secret_configured = True

    webhook_plain: str | None = None
    webhook_hash: str | None = None
    webhook_prefix: str | None = None
    if payload.integration_type == IntegrationType.ALERTMANAGER:
        webhook_plain = f"epw_{generate_opaque_token(32)}"
        webhook_hash = hash_token(webhook_plain, settings.session_pepper.get_secret_value())
        webhook_prefix = webhook_plain[:10]

    row = Integration(
        workspace_id=ctx.workspace_id,
        name=payload.name.strip(),
        integration_type=payload.integration_type.value,
        base_url=safe_url,
        is_enabled=True,
        encrypted_credentials=encrypted_cred,
        webhook_token_hash=webhook_hash,
        webhook_token_prefix=webhook_prefix,
        secret_configured=secret_configured,
        health_status="UNVERIFIED",
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise APIError(
            status_code=409,
            code="INTEGRATION_EXISTS",
            message="An integration with this name already exists in the workspace.",
        ) from exc

    db.add(
        AuditEvent(
            workspace_id=ctx.workspace_id,
            actor_user_id=ctx.user_id,
            event_type="INTEGRATION_CREATED",
            resource_type="integration",
            resource_id=str(row.id),
            details_json={
                "integration_type": row.integration_type,
                "secret_configured": secret_configured,
            },
        )
    )
    db.commit()
    db.refresh(row)

    base = _to_response(row)
    return IntegrationCreateResponse(
        **base.model_dump(),
        webhook_bearer_token=webhook_plain,
    )


@router.post("/{integration_id}/verify", response_model=IntegrationResponse)
def verify_integration(
    integration_id: UUID,
    ctx: AuthContext = Depends(require_role(Role.ADMIN)),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> IntegrationResponse:
    """Perform SSRF-safe read-only connectivity check against a workspace integration."""
    row = db.execute(
        select(Integration).where(
            Integration.id == integration_id,
            Integration.workspace_id == ctx.workspace_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise APIError(
            status_code=404,
            code="INTEGRATION_NOT_FOUND",
            message="Integration not found.",
        )

    now = datetime.now(UTC)
    if row.integration_type == IntegrationType.ALERTMANAGER.value:
        row.health_status = "CONFIGURED" if row.webhook_token_hash else "UNVERIFIED"
        row.last_verified_at = now
        db.commit()
        db.refresh(row)
        return _to_response(row)

    if not row.base_url:
        raise APIError(
            status_code=422,
            code="BASE_URL_REQUIRED",
            message="Integration requires a base_url before verification.",
        )

    client = SafeHTTPClient(
        allowed_hosts=settings.allowed_monitoring_hosts_list,
        allowed_ports=settings.allowed_monitoring_ports_set,
        timeout_seconds=float(settings.monitoring_request_timeout_seconds),
        max_response_bytes=512 * 1024,
        resolve_dns=True,
    )
    ok = False
    reason = "unknown"
    try:
        if row.integration_type == IntegrationType.PROMETHEUS.value:
            ok = PrometheusAdapter(row.base_url, client).verify()
        elif row.integration_type == IntegrationType.LOKI.value:
            ok = LokiAdapter(row.base_url, client).verify()
        elif row.integration_type == IntegrationType.JAEGER.value:
            ok = JaegerAdapter(row.base_url, client).verify()
        else:
            ok = True
        reason = "ok" if ok else "unexpected_response"
    except SSRFBlockedError as exc:
        reason = f"ssrf_blocked:{exc}"
    except Exception as exc:
        reason = f"connect_failed:{type(exc).__name__}"

    row.health_status = "HEALTHY" if ok else "UNREACHABLE"
    row.last_verified_at = now
    db.add(
        AuditEvent(
            workspace_id=ctx.workspace_id,
            actor_user_id=ctx.user_id,
            event_type="INTEGRATION_VERIFIED",
            resource_type="integration",
            resource_id=str(row.id),
            details_json={"healthy": ok, "reason": reason[:160]},
        )
    )
    db.commit()
    db.refresh(row)
    return _to_response(row)
