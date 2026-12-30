"""Instrumented FastAPI sandbox services: gateway, checkout, and payment.

Select module via SERVICE_NAME env var. Physical fault behaviors are toggled via an
internal authenticated endpoint called ONLY by ``lab-controller`` on the private lab net.
No fault labels or ground-truth identifiers ever appear in telemetry or responses.
"""

from __future__ import annotations

import hmac
import os
import random
import threading
import time
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Response
from opentelemetry.trace import Status, StatusCode
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel

from services.common import (
    DB_POOL_IN_USE,
    REQUEST_COUNTER,
    REQUEST_LATENCY,
    emit_log,
    init_tracer,
)

SERVICE_NAME = os.environ.get("SERVICE_NAME", "gateway")
CHECKOUT_URL = os.environ.get("CHECKOUT_URL", "http://checkout:8002")
PAYMENT_URL = os.environ.get("PAYMENT_URL", "http://payment:8003")
CONTROL_TOKEN = os.environ.get("LAB_INTERNAL_CONTROL_TOKEN", "")

tracer = init_tracer(SERVICE_NAME)
app = FastAPI(title=f"ECHO-PROOF Lab {SERVICE_NAME}")

# Physical fault parameters (NO truth/fault IDs stored in service state!)
_state_lock = threading.Lock()
_behavior: dict[str, Any] = {
    "extra_latency_ms": 0,
    "error_rate": 0.0,
    "pool_connections_held": 1,
    "expires_at": 0.0,
}


class BehaviorUpdate(BaseModel):
    extra_latency_ms: int = 0
    error_rate: float = 0.0
    pool_connections_held: int = 1
    ttl_seconds: int = 120


def _active_behavior() -> dict[str, Any]:
    with _state_lock:
        if _behavior["expires_at"] > 0 and time.time() > _behavior["expires_at"]:
            _behavior.update(
                {
                    "extra_latency_ms": 0,
                    "error_rate": 0.0,
                    "pool_connections_held": 1,
                    "expires_at": 0.0,
                }
            )
        return dict(_behavior)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": SERVICE_NAME}


@app.get("/metrics")
def metrics() -> Response:
    b = _active_behavior()
    DB_POOL_IN_USE.labels(service=SERVICE_NAME).set(float(b["pool_connections_held"]))
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/_internal/behavior")
def update_behavior(
    payload: BehaviorUpdate,
    x_lab_internal_token: str = Header(default=""),
) -> dict[str, str]:
    if not CONTROL_TOKEN or not hmac.compare_digest(x_lab_internal_token, CONTROL_TOKEN):
        raise HTTPException(status_code=403, detail="Forbidden")
    ttl = max(5, min(payload.ttl_seconds, 600))
    with _state_lock:
        _behavior["extra_latency_ms"] = max(0, min(payload.extra_latency_ms, 5000))
        _behavior["error_rate"] = max(0.0, min(payload.error_rate, 1.0))
        _behavior["pool_connections_held"] = max(0, min(payload.pool_connections_held, 50))
        _behavior["expires_at"] = time.time() + ttl
    DB_POOL_IN_USE.labels(service=SERVICE_NAME).set(float(_behavior["pool_connections_held"]))
    return {"status": "updated"}


@app.post("/_internal/reset")
def reset_behavior(x_lab_internal_token: str = Header(default="")) -> dict[str, str]:
    if not CONTROL_TOKEN or not hmac.compare_digest(x_lab_internal_token, CONTROL_TOKEN):
        raise HTTPException(status_code=403, detail="Forbidden")
    with _state_lock:
        _behavior.update(
            {
                "extra_latency_ms": 0,
                "error_rate": 0.0,
                "pool_connections_held": 1,
                "expires_at": 0.0,
            }
        )
    DB_POOL_IN_USE.labels(service=SERVICE_NAME).set(1.0)
    return {"status": "reset"}


@app.get("/api/order")
def handle_order() -> dict[str, Any]:
    start = time.perf_counter()
    status_code = 200
    b = _active_behavior()
    DB_POOL_IN_USE.labels(service=SERVICE_NAME).set(float(b["pool_connections_held"]))

    with tracer.start_as_current_span(f"{SERVICE_NAME}.handle_order") as span:
        try:
            if b["extra_latency_ms"] > 0:
                time.sleep(b["extra_latency_ms"] / 1000.0)

            if b["error_rate"] > 0 and random.random() < b["error_rate"]:  # noqa: S311
                status_code = 503
                span.set_status(Status(StatusCode.ERROR, "upstream_or_local_failure"))
                span.set_attribute("error", True)
                emit_log(SERVICE_NAME, "ERROR", "order_processing_failed", status=503)
                raise HTTPException(status_code=503, detail="Service temporarily unavailable")

            if SERVICE_NAME == "gateway":
                with httpx.Client(timeout=4.0) as client:
                    resp = client.get(f"{CHECKOUT_URL}/api/order")
                status_code = resp.status_code
                if resp.status_code >= 500:
                    span.set_status(Status(StatusCode.ERROR, "checkout_error"))
                    span.set_attribute("error", True)
                    emit_log(SERVICE_NAME, "ERROR", "downstream_checkout_5xx", status=status_code)
                    raise HTTPException(status_code=503, detail="Checkout unavailable")
                emit_log(SERVICE_NAME, "INFO", "order_ok", status=200)
                return {"service": SERVICE_NAME, "result": resp.json()}

            if SERVICE_NAME == "checkout":
                with httpx.Client(timeout=3.0) as client:
                    resp = client.get(f"{PAYMENT_URL}/api/order")
                status_code = resp.status_code
                if resp.status_code >= 500:
                    span.set_status(Status(StatusCode.ERROR, "payment_error"))
                    span.set_attribute("error", True)
                    emit_log(SERVICE_NAME, "ERROR", "downstream_payment_5xx", status=status_code)
                    raise HTTPException(status_code=503, detail="Payment unavailable")
                emit_log(SERVICE_NAME, "INFO", "checkout_ok", status=200)
                return {"service": SERVICE_NAME, "pool_in_use": b["pool_connections_held"]}

            emit_log(SERVICE_NAME, "INFO", "payment_ok", status=200)
            return {"service": SERVICE_NAME, "approved": True}
        except HTTPException:
            raise
        except Exception as exc:
            status_code = 502
            span.set_status(Status(StatusCode.ERROR, type(exc).__name__))
            span.set_attribute("error", True)
            emit_log(SERVICE_NAME, "ERROR", "request_exception", error=type(exc).__name__)
            raise HTTPException(status_code=502, detail="Downstream request failed") from exc
        finally:
            dur = time.perf_counter() - start
            REQUEST_COUNTER.labels(
                service=SERVICE_NAME, endpoint="/api/order", status=str(status_code)
            ).inc()
            REQUEST_LATENCY.labels(service=SERVICE_NAME, endpoint="/api/order").observe(dur)
