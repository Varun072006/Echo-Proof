"""Session lifecycle, CSRF + Origin validation, and RBAC dependencies."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.crypto import generate_opaque_token, hash_token, verify_token
from app.api.errors import APIError
from app.config import Settings, get_settings
from app.db.base import get_db
from app.db.models import AuthSession, Membership, User, Workspace
from app.domain.contracts import Role


@dataclass(frozen=True)
class AuthContext:
    """Server-derived verified caller identity and workspace scope."""

    session_id: UUID
    user_id: UUID
    email: str
    display_name: str
    workspace_id: UUID
    workspace_name: str
    role: Role
    csrf_token_hash: str


def _utcnow() -> datetime:
    return datetime.now(UTC)


def validate_origin(request: Request, settings: Settings) -> None:
    """Reject cross-origin state-changing requests based on the Origin header."""
    origin = request.headers.get("origin")
    if origin is None:
        # Strict check: if Referer is present, ensure it starts with an allowed origin.
        referer = request.headers.get("referer")
        if referer is not None and not any(
            referer.startswith(allowed) for allowed in settings.allowed_origins_list
        ):
            raise APIError(
                status_code=403,
                code="ORIGIN_FORBIDDEN",
                message="Request origin is not permitted.",
            )
        return
    normalized = origin.rstrip("/")
    if normalized not in settings.allowed_origins_list:
        raise APIError(
            status_code=403,
            code="ORIGIN_FORBIDDEN",
            message="Request origin is not permitted.",
        )


def derive_csrf_token(session_id: UUID, raw_session_token: str, csrf_secret: str) -> str:
    """Derive a session-bound CSRF token without storing plaintext CSRF tokens in DB."""
    return hash_token(f"ep-csrf:{session_id}:{raw_session_token}", csrf_secret)


def create_session(
    db: Session,
    *,
    user: User,
    workspace_id: UUID,
    settings: Settings,
) -> tuple[AuthSession, str, str]:
    """Create a fresh opaque session and session-bound CSRF token (stored hashed only)."""
    from uuid import uuid4

    session_id = uuid4()
    raw_token = generate_opaque_token(32)
    pepper = settings.session_pepper.get_secret_value()
    csrf_secret = settings.csrf_secret.get_secret_value()
    raw_csrf = derive_csrf_token(session_id, raw_token, csrf_secret)
    now = _utcnow()
    session_row = AuthSession(
        id=session_id,
        user_id=user.id,
        workspace_id=workspace_id,
        token_hash=hash_token(raw_token, pepper),
        csrf_token_hash=hash_token(raw_csrf, csrf_secret),
        created_at=now,
        expires_at=now + timedelta(seconds=settings.session_ttl_seconds),
    )
    db.add(session_row)
    db.flush()
    return session_row, raw_token, raw_csrf


def revoke_session_by_token(db: Session, raw_token: str | None, settings: Settings) -> None:
    if not raw_token:
        return
    token_hash = hash_token(raw_token, settings.session_pepper.get_secret_value())
    row = db.execute(
        select(AuthSession).where(AuthSession.token_hash == token_hash)
    ).scalar_one_or_none()
    if row is not None and row.revoked_at is None:
        row.revoked_at = _utcnow()
        db.flush()


def set_session_cookie(response: Response, raw_token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def get_auth_context(
    request: Request,
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> AuthContext:
    """Resolve verified user, role, and active workspace from HttpOnly session cookie."""
    raw_token = request.cookies.get(settings.session_cookie_name)
    if not raw_token:
        raise APIError(
            status_code=401,
            code="AUTH_REQUIRED",
            message="Authentication required.",
        )
    token_hash = hash_token(raw_token, settings.session_pepper.get_secret_value())
    now = _utcnow()
    row = db.execute(
        select(AuthSession, User, Workspace, Membership)
        .join(User, User.id == AuthSession.user_id)
        .join(Workspace, Workspace.id == AuthSession.workspace_id)
        .join(
            Membership,
            (Membership.user_id == AuthSession.user_id)
            & (Membership.workspace_id == AuthSession.workspace_id),
        )
        .where(AuthSession.token_hash == token_hash)
    ).first()
    if row is None:
        raise APIError(
            status_code=401,
            code="AUTH_INVALID_SESSION",
            message="Session is invalid.",
        )
    sess, user, workspace, membership = row
    if sess.revoked_at is not None or sess.expires_at <= now or not user.is_active:
        raise APIError(
            status_code=401,
            code="AUTH_SESSION_EXPIRED",
            message="Session has expired or been revoked.",
        )
    return AuthContext(
        session_id=sess.id,
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        workspace_id=workspace.id,
        workspace_name=workspace.name,
        role=Role(membership.role),
        csrf_token_hash=sess.csrf_token_hash,
    )


def require_csrf(
    request: Request,
    ctx: AuthContext = Depends(get_auth_context),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> AuthContext:
    """Validate Origin and synchronizer CSRF token for cookie-authenticated mutations."""
    validate_origin(request, settings)
    csrf_header = request.headers.get("x-csrf-token")
    if not csrf_header:
        raise APIError(
            status_code=403,
            code="CSRF_MISSING",
            message="Missing CSRF token header.",
        )
    if not verify_token(
        csrf_header, ctx.csrf_token_hash, settings.csrf_secret.get_secret_value()
    ):
        raise APIError(
            status_code=403,
            code="CSRF_INVALID",
            message="Invalid CSRF token.",
        )
    return ctx


def require_role(*allowed_roles: Role) -> Callable[[AuthContext], AuthContext]:
    """Dependency enforcing explicit RBAC membership role."""

    def _checker(ctx: AuthContext = Depends(require_csrf)) -> AuthContext:  # noqa: B008
        if ctx.role not in allowed_roles:
            raise APIError(
                status_code=403,
                code="AUTH_FORBIDDEN",
                message="Insufficient role for this action.",
            )
        return ctx

    return _checker
