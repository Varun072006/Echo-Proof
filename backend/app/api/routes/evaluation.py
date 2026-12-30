"""Evaluation API serving ONLY real computed persisted Phase 3 artifacts (never mocked)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import APIRouter, Depends

from app.auth.security import AuthContext, get_auth_context

router = APIRouter(prefix="/api/v1/evaluation", tags=["evaluation"])


def _artifacts_dir() -> Path:
    configured = os.environ.get("ECHOPROOF_ARTIFACTS_DIR", "").strip()
    if configured:
        return Path(configured)
    # Default relative to backend/ or repo root
    for candidate in (Path("/artifacts"), Path("../artifacts"), Path("artifacts")):
        if candidate.exists():
            return candidate
    return Path("artifacts")


@router.get("/runs")
def list_evaluation_runs(
    ctx: AuthContext = Depends(get_auth_context),  # noqa: B008
) -> dict[str, object]:
    del ctx
    report_path = _artifacts_dir() / "phase3_report.json"
    if not report_path.exists():
        return {"status": "not_run", "runs": []}
    report = json.loads(report_path.read_text(encoding="utf-8"))
    return {
        "status": "available",
        "runs": [
            {
                "id": "phase3-sim-v1",
                "execution_mode": report.get("execution_mode", "SYNTHETIC_SIMULATOR"),
                "manifest_sha256": report.get("manifest_sha256"),
                "recommended_default_planner": report.get("recommended_default_planner"),
                "generated_at": report.get("generated_at"),
                "report": report,
            }
        ],
    }
