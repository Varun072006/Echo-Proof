"""Internal liveness and readiness probe endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.errors import APIError
from app.api.schemas import HealthResponse
from app.db.base import get_db

router = APIRouter(tags=["health"])


@router.get("/health/live", response_model=HealthResponse)
def health_live() -> HealthResponse:
    return HealthResponse(status="ok", component="api")


@router.get("/health/ready", response_model=HealthResponse)
def health_ready(db: Session = Depends(get_db)) -> HealthResponse:  # noqa: B008
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise APIError(
            status_code=503,
            code="DB_UNAVAILABLE",
            message="Database readiness check failed.",
            retryable=True,
        ) from exc
    return HealthResponse(status="ready", component="api")
