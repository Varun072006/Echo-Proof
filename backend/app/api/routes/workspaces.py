"""Workspace listing scoped strictly to verified user memberships."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import WorkspaceSummary
from app.auth.security import AuthContext, get_auth_context
from app.db.base import get_db
from app.db.models import Membership, Workspace
from app.domain.contracts import Role

router = APIRouter(prefix="/api/v1/workspaces", tags=["workspaces"])


@router.get("", response_model=list[WorkspaceSummary])
def list_workspaces(
    ctx: AuthContext = Depends(get_auth_context),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[WorkspaceSummary]:
    rows = db.execute(
        select(Workspace, Membership.role)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .where(Membership.user_id == ctx.user_id)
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
