"""Authentication routes: login (with rotation & rate limit), logout, me."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.errors import APIError
from app.api.schemas import AuthUserResponse, LoginRequest, WorkspaceSummary
from app.auth.passwords import verify_password
from app.auth.rate_limit import SlidingWindowRateLimiter
from app.auth.security import (
    AuthContext,
    clear_session_cookie,
    create_session,
    derive_csrf_token,
    get_auth_context,
    require_csrf,
    revoke_session_by_token,
    set_session_cookie,
    validate_origin,
)
from app.config import Settings, get_settings
from app.db.base import get_db
from app.db.models import AuditEvent, Membership, User, Workspace
from app.domain.contracts import Role

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

_rate_limiter_cache: dict[tuple[int, int], SlidingWindowRateLimiter] = {}


def get_login_rate_limiter(settings: Settings = Depends(get_settings)) -> SlidingWindowRateLimiter:  # noqa: B008
    key = (settings.login_rate_limit_max_attempts, settings.login_rate_limit_window_seconds)
    limiter = _rate_limiter_cache.get(key)
    if limiter is None:
        limiter = SlidingWindowRateLimiter(max_attempts=key[0], window_seconds=key[1])
        _rate_limiter_cache[key] = limiter
    return limiter


def _load_user_workspaces(db: Session, user_id: object) -> list[WorkspaceSummary]:
    rows = db.execute(
        select(Workspace, Membership.role)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .where(Membership.user_id == user_id)
        .order_by(Workspace.name.asc())
    ).all()
    return [
        WorkspaceSummary(
            id=ws.id,
            name=ws.name,
            slug=ws.slug,
            role=Role(role),
            is_sensitive=ws.is_sensitive,
        )
        for ws, role in rows
    ]


@router.post("/login", response_model=AuthUserResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
    limiter: SlidingWindowRateLimiter = Depends(get_login_rate_limiter),  # noqa: B008
) -> AuthUserResponse:
    validate_origin(request, settings)
    client_ip = request.client.host if request.client else "unknown"
    normalized_email = str(payload.email).strip().lower()
    rate_key = f"{client_ip}:{normalized_email}"

    if limiter.is_limited(rate_key):
        raise APIError(
            status_code=429,
            code="RATE_LIMITED",
            message="Too many failed login attempts. Try again later.",
            retryable=True,
        )

    user = db.execute(select(User).where(User.email == normalized_email)).scalar_one_or_none()
    if (
        user is None
        or not user.is_active
        or not verify_password(payload.password, user.password_hash)
    ):
        limiter.record_failure(rate_key)
        raise APIError(
            status_code=401,
            code="INVALID_CREDENTIALS",
            message="Invalid email or password.",
        )

    workspaces = _load_user_workspaces(db, user.id)
    if not workspaces:
        raise APIError(
            status_code=403,
            code="NO_WORKSPACE_MEMBERSHIP",
            message="User is not assigned to any workspace.",
        )

    selected: WorkspaceSummary | None = None
    if payload.workspace_id is not None:
        selected = next((w for w in workspaces if w.id == payload.workspace_id), None)
        if selected is None:
            raise APIError(
                status_code=403,
                code="WORKSPACE_FORBIDDEN",
                message="User does not belong to the requested workspace.",
            )
    else:
        selected = workspaces[0]

    # Rotate any prior session cookie presented on login.
    prior_token = request.cookies.get(settings.session_cookie_name)
    if prior_token:
        revoke_session_by_token(db, prior_token, settings)

    _, raw_token, raw_csrf = create_session(
        db, user=user, workspace_id=selected.id, settings=settings
    )
    db.add(
        AuditEvent(
            workspace_id=selected.id,
            actor_user_id=user.id,
            event_type="AUTH_LOGIN",
            resource_type="session",
            resource_id=None,
            details_json={"role": selected.role.value},
        )
    )
    db.commit()
    limiter.reset(rate_key)
    set_session_cookie(response, raw_token, settings)

    return AuthUserResponse(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        workspace_id=selected.id,
        workspace_name=selected.name,
        role=selected.role,
        csrf_token=raw_csrf,
        available_workspaces=workspaces,
    )


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    ctx: AuthContext = Depends(require_csrf),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, str]:
    raw_token = request.cookies.get(settings.session_cookie_name)
    revoke_session_by_token(db, raw_token, settings)
    db.add(
        AuditEvent(
            workspace_id=ctx.workspace_id,
            actor_user_id=ctx.user_id,
            event_type="AUTH_LOGOUT",
            resource_type="session",
            resource_id=str(ctx.session_id),
            details_json={},
        )
    )
    db.commit()
    clear_session_cookie(response, settings)
    return {"status": "logged_out"}


@router.get("/me", response_model=AuthUserResponse)
def me(
    request: Request,
    ctx: AuthContext = Depends(get_auth_context),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> AuthUserResponse:
    raw_token = request.cookies.get(settings.session_cookie_name, "")
    csrf_token = derive_csrf_token(
        ctx.session_id, raw_token, settings.csrf_secret.get_secret_value()
    )
    workspaces = _load_user_workspaces(db, ctx.user_id)
    return AuthUserResponse(
        user_id=ctx.user_id,
        email=ctx.email,
        display_name=ctx.display_name,
        workspace_id=ctx.workspace_id,
        workspace_name=ctx.workspace_name,
        role=ctx.role,
        csrf_token=csrf_token,
        available_workspaces=workspaces,
    )
