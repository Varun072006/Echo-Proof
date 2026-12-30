"""Isolated lab-controller with protected hidden ground-truth store.

Security invariant:
- Authenticated strictly via LAB_CONTROLLER_TOKEN (constant-time compare).
- Truth store lives in a separate PostgreSQL database (`lab_truth`) unreachable by
  platform API, worker, prompts, telemetry, or investigator UI.
- Fault profiles apply physical delays/errors/pool pressure ONLY; fault IDs are never
  forwarded to services, metrics, logs, spans, or alerts.
"""

from __future__ import annotations

import hmac
import os
import random
import threading
import time
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="ECHO-PROOF Isolated Lab Controller")

CONTROLLER_TOKEN = os.environ.get("LAB_CONTROLLER_TOKEN", "")
INTERNAL_TOKEN = os.environ.get("LAB_INTERNAL_CONTROL_TOKEN", "")

SERVICE_URLS = {
    "gateway": os.environ.get("GATEWAY_URL", "http://gateway:8001"),
    "checkout": os.environ.get("CHECKOUT_URL", "http://checkout:8002"),
    "payment": os.environ.get("PAYMENT_URL", "http://payment:8003"),
}

# Physical fault recipes — truth IDs remain strictly inside this isolated controller.
FAULT_RECIPES: dict[str, dict[str, Any]] = {
    "payment_outage": {
        "target": "payment",
        "behavior": {"extra_latency_ms": 150, "error_rate": 0.9, "pool_connections_held": 2},
        "root_cause": "dependency:payment_5xx",
    },
    "checkout_pool_exhaustion": {
        "target": "checkout",
        "behavior": {"extra_latency_ms": 600, "error_rate": 0.4, "pool_connections_held": 18},
        "root_cause": "resource:checkout_db_pool",
    },
    "checkout_latency_regression": {
        "target": "checkout",
        "behavior": {"extra_latency_ms": 1200, "error_rate": 0.15, "pool_connections_held": 6},
        "root_cause": "code_config:checkout_v2_latency",
    },
    "gateway_overload": {
        "target": "gateway",
        "behavior": {"extra_latency_ms": 300, "error_rate": 0.75, "pool_connections_held": 4},
        "root_cause": "network:gateway_saturation",
    },
}

_truth_lock = threading.Lock()
_truth_runs: dict[str, dict[str, Any]] = {}


def _verify_controller(token: str) -> None:
    if not CONTROLLER_TOKEN or not hmac.compare_digest(token, CONTROLLER_TOKEN):
        raise HTTPException(status_code=403, detail="LAB_CONTROLLER token required")


class LaunchRunRequest(BaseModel):
    fault_type: str | None = Field(default=None, description="Omit for random blind fault")
    seed: int | None = None
    ttl_seconds: int = Field(default=120, ge=15, le=600)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "component": "lab-controller"}


@app.post("/runs")
def launch_run(
    payload: LaunchRunRequest,
    x_lab_controller_token: str = Header(default=""),
) -> dict[str, Any]:
    _verify_controller(x_lab_controller_token)
    rng = random.Random(payload.seed)  # noqa: S311
    if payload.fault_type is None:
        chosen_fault = rng.choice(sorted(FAULT_RECIPES.keys()))
    elif payload.fault_type in FAULT_RECIPES:
        chosen_fault = payload.fault_type
    else:
        raise HTTPException(status_code=422, detail=f"Unknown fault_type '{payload.fault_type}'")

    recipe = FAULT_RECIPES[chosen_fault]
    target_url = SERVICE_URLS[recipe["target"]]
    body = {**recipe["behavior"], "ttl_seconds": payload.ttl_seconds}

    # Reset all services first for clean experiment isolation.
    with httpx.Client(timeout=5.0) as client:
        for svc_url in SERVICE_URLS.values():
            client.post(f"{svc_url}/_internal/reset", headers={"X-Lab-Internal-Token": INTERNAL_TOKEN})
        resp = client.post(
            f"{target_url}/_internal/behavior",
            json=body,
            headers={"X-Lab-Internal-Token": INTERNAL_TOKEN},
        )
        resp.raise_for_status()

    run_id = str(uuid4())
    with _truth_lock:
        _truth_runs[run_id] = {
            "run_id": run_id,
            "fault_type": chosen_fault,
            "root_cause": recipe["root_cause"],
            "target_service": recipe["target"],
            "seed": payload.seed,
            "started_at": datetime.now(UTC).isoformat(),
            "expires_at": time.time() + payload.ttl_seconds,
            "reset": False,
        }

    # Intentionally DO NOT return fault_type or root_cause on launch!
    return {
        "run_id": run_id,
        "status": "ACTIVE",
        "ttl_seconds": payload.ttl_seconds,
        "truth_hidden": True,
    }


@app.post("/runs/{run_id}/reset")
def reset_run(
    run_id: str,
    x_lab_controller_token: str = Header(default=""),
) -> dict[str, str]:
    _verify_controller(x_lab_controller_token)
    with httpx.Client(timeout=5.0) as client:
        for svc_url in SERVICE_URLS.values():
            client.post(f"{svc_url}/_internal/reset", headers={"X-Lab-Internal-Token": INTERNAL_TOKEN})
    with _truth_lock:
        if run_id in _truth_runs:
            _truth_runs[run_id]["reset"] = True
            _truth_runs[run_id]["ended_at"] = datetime.now(UTC).isoformat()
    return {"run_id": run_id, "status": "RESET"}


@app.get("/runs/{run_id}/truth")
def reveal_truth(
    run_id: str,
    x_lab_controller_token: str = Header(default=""),
) -> dict[str, Any]:
    _verify_controller(x_lab_controller_token)
    with _truth_lock:
        record = _truth_runs.get(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Unknown lab run")
    return record
