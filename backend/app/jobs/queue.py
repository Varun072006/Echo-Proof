"""PostgreSQL durable job queue using FOR UPDATE SKIP LOCKED with lease recovery."""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.db.models import Job
from app.domain.contracts import JobStatus


def _utcnow() -> datetime:
    return datetime.now(UTC)


def enqueue_job(
    db: Session,
    *,
    workspace_id: UUID,
    job_type: str,
    idempotency_key: str,
    payload: dict[str, Any],
    max_attempts: int = 5,
    available_at: datetime | None = None,
) -> tuple[Job | None, bool]:
    """Idempotently insert a durable job inside the caller's DB transaction.

    Returns ``(job, created)``. When ``idempotency_key`` already exists for the
    workspace, returns ``(None, False)`` without duplicating the job.
    """
    now = _utcnow()
    stmt = (
        pg_insert(Job)
        .values(
            workspace_id=workspace_id,
            job_type=job_type,
            idempotency_key=idempotency_key,
            payload=payload,
            status=JobStatus.PENDING.value,
            attempts=0,
            max_attempts=max_attempts,
            available_at=available_at or now,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(constraint="uq_jobs_ws_idempotency")
        .returning(Job)
    )
    row = db.execute(stmt).scalar_one_or_none()
    if row is None:
        return None, False
    return row, True


def claim_next_job(
    db: Session,
    *,
    worker_id: str,
    lease_seconds: int = 30,
    now: datetime | None = None,
) -> Job | None:
    """Atomically claim one eligible job, recovering expired leases via SKIP LOCKED."""
    ts = now or _utcnow()
    claimable = or_(
        and_(
            Job.status.in_([JobStatus.PENDING.value, JobStatus.RETRY_WAIT.value]),
            Job.available_at <= ts,
        ),
        and_(Job.status == JobStatus.LEASED.value, Job.lease_until <= ts),
    )
    stmt = (
        select(Job)
        .where(claimable)
        .order_by(Job.available_at.asc(), Job.created_at.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    job = db.execute(stmt).scalar_one_or_none()
    if job is None:
        return None

    job.status = JobStatus.LEASED.value
    job.locked_by = worker_id
    job.lease_until = ts + timedelta(seconds=lease_seconds)
    job.attempts += 1
    job.updated_at = ts
    db.flush()
    return job


def complete_job(db: Session, *, job_id: UUID, worker_id: str) -> bool:
    """Mark a leased job COMPLETED only if this worker still holds its lease."""
    job = db.execute(
        select(Job).where(Job.id == job_id, Job.locked_by == worker_id)
    ).scalar_one_or_none()
    if job is None:
        return False
    job.status = JobStatus.COMPLETED.value
    job.lease_until = None
    job.updated_at = _utcnow()
    db.flush()
    return True


def fail_job(
    db: Session,
    *,
    job_id: UUID,
    worker_id: str,
    error_message: str,
    base_backoff_seconds: float = 2.0,
    max_backoff_seconds: float = 60.0,
) -> str:
    """Retry with capped exponential backoff + jitter, or move to DEAD_LETTER."""
    job = db.execute(
        select(Job).where(Job.id == job_id, Job.locked_by == worker_id)
    ).scalar_one_or_none()
    if job is None:
        return "LEASE_LOST"
    now = _utcnow()
    job.last_error = error_message[:1000]
    job.lease_until = None
    job.locked_by = None
    job.updated_at = now
    if job.attempts >= job.max_attempts:
        job.status = JobStatus.DEAD_LETTER.value
    else:
        exp = min(max_backoff_seconds, base_backoff_seconds * (2 ** max(0, job.attempts - 1)))
        jitter = random.uniform(0.0, min(1.0, exp * 0.25))  # noqa: S311
        job.status = JobStatus.RETRY_WAIT.value
        job.available_at = now + timedelta(seconds=exp + jitter)
    db.flush()
    return job.status
