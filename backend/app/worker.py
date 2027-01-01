"""Separate async-capable worker process executing durable SKIP LOCKED jobs.

Handles:
- Claiming ``PENDING``, due ``RETRY_WAIT``, and expired ``LEASED`` jobs.
- Executing ``COLLECT_INCIDENT_EVIDENCE`` jobs against allowlisted monitoring APIs.
- Marking jobs ``COMPLETED`` or retrying with capped jittered backoff / ``DEAD_LETTER``.
- Clean SIGINT / SIGTERM shutdown without corrupting in-flight transactions.
"""

from __future__ import annotations

import logging
import os
import signal
import socket
import time
from types import FrameType
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.base import get_session_factory
from app.jobs.queue import claim_next_job, complete_job, enqueue_job, fail_job
from app.services.evidence_collector import collect_evidence_for_incident
from app.services.reasoning_pipeline import run_reasoning_for_investigation

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("echoproof.worker")

_shutdown = False


def _handle_signal(signum: int, _frame: FrameType | None) -> None:
    global _shutdown
    logger.info("Received signal %s; shutting down worker gracefully.", signum)
    _shutdown = True


def process_one_job(
    db: Session,
    *,
    worker_id: str,
    settings: Settings,
    lease_seconds: int = 30,
) -> bool:
    """Claim and execute at most one durable job. Returns True if a job was processed."""
    job = claim_next_job(db, worker_id=worker_id, lease_seconds=lease_seconds)
    if job is None:
        return False
    db.commit()  # Persist lease before running external network I/O.

    job_id = job.id
    job_type = job.job_type
    workspace_id = job.workspace_id
    payload = dict(job.payload or {})
    logger.info(
        "Claimed job=%s type=%s workspace=%s attempt=%d/%d worker=%s",
        job_id,
        job_type,
        workspace_id,
        job.attempts,
        job.max_attempts,
        worker_id,
    )

    try:
        if job_type == "COLLECT_INCIDENT_EVIDENCE":
            incident_id = UUID(str(payload["incident_id"]))
            run_id_raw = payload.get("run_id")
            run_id = UUID(str(run_id_raw)) if run_id_raw else None
            result = collect_evidence_for_incident(
                db,
                workspace_id=workspace_id,
                incident_id=incident_id,
                run_id=run_id,
                settings=settings,
            )
            logger.info("Job %s evidence collection result: %s", job_id, result)
            # Automatically and idempotently enqueue reasoning once durable evidence is committed.
            if run_id is not None and result.get("status") == "ok":
                total_ev = result.get("total_evidence", 0)
                added = result.get("added", 0)
                enqueue_job(
                    db,
                    workspace_id=workspace_id,
                    job_type="REASON_INCIDENT",
                    idempotency_key=f"reason:{run_id}:ev:{total_ev}:added:{added}",
                    payload={"incident_id": str(incident_id), "run_id": str(run_id)},
                )
        elif job_type == "REASON_INCIDENT":
            run_id_raw = payload.get("run_id")
            if not run_id_raw:
                raise ValueError("REASON_INCIDENT job missing run_id.")
            run_id = UUID(str(run_id_raw))
            reasoning_result = run_reasoning_for_investigation(
                db,
                workspace_id=workspace_id,
                run_id=run_id,
                settings=settings,
            )
            logger.info("Job %s reasoning result: %s", job_id, reasoning_result)
        else:
            raise ValueError(f"Unsupported job_type '{job_type}'.")

        complete_job(db, job_id=job_id, worker_id=worker_id)
        db.commit()
    except Exception as exc:
        db.rollback()
        new_status = fail_job(
            db,
            job_id=job_id,
            worker_id=worker_id,
            error_message=f"{type(exc).__name__}: {exc}",
        )
        db.commit()
        logger.warning("Job %s failed -> %s: %s", job_id, new_status, exc)
    return True


def main() -> int:
    settings = get_settings()
    logging.getLogger().setLevel(settings.log_level.upper())

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    worker_id = f"{socket.gethostname()}-{os.getpid()}"
    logger.info(
        "Starting ECHO-PROOF worker id=%s (env=%s, llm_provider=%s).",
        worker_id,
        settings.app_env,
        settings.llm_provider,
    )
    session_factory = get_session_factory()

    while not _shutdown:
        try:
            with session_factory() as db:
                did_work = process_one_job(db, worker_id=worker_id, settings=settings)
        except Exception:
            logger.exception("Worker loop error; backing off 3s.")
            did_work = False
            time.sleep(3)

        if not did_work:
            for _ in range(2):
                if _shutdown:
                    break
                time.sleep(0.5)

    logger.info("Worker %s stopped cleanly.", worker_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
