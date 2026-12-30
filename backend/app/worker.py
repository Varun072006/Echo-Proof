"""Separate worker process entrypoint (Phase 0 health/idle scaffold).

Phase 1 wires durable PostgreSQL ``FOR UPDATE SKIP LOCKED`` job claiming,
lease renewal/recovery, retries with jitter, and DLQ handling in this process.
"""

from __future__ import annotations

import logging
import signal
import time
from types import FrameType

from sqlalchemy import text

from app.config import get_settings
from app.db.base import get_engine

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


def main() -> int:
    settings = get_settings()
    logging.getLogger().setLevel(settings.log_level.upper())

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    logger.info(
        "Starting ECHO-PROOF worker (phase-0 idle scaffold, env=%s, llm_provider=%s).",
        settings.app_env,
        settings.llm_provider,
    )
    engine = get_engine()

    while not _shutdown:
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            logger.debug("Worker DB heartbeat ok (no job consumers registered in Phase 0).")
        except Exception:
            logger.exception("Worker DB heartbeat failed; retrying in 5s.")
        for _ in range(5):
            if _shutdown:
                break
            time.sleep(1)

    logger.info("Worker stopped cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
