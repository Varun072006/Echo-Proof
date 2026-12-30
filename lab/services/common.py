"""Shared telemetry helpers for ECHO-PROOF isolated sandbox services.

Security invariant: NEVER emit true fault IDs, fault names, or lab-controller labels
in logs, Prometheus metrics, OTel spans, or HTTP response headers.
"""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import UTC, datetime
from typing import Any

import httpx
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import Counter, Gauge, Histogram

REQUEST_COUNTER = Counter(
    "http_requests_total",
    "Total HTTP requests handled",
    ["service", "endpoint", "status"],
)
REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["service", "endpoint"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)
DB_POOL_IN_USE = Gauge(
    "db_pool_connections_in_use",
    "Active simulated/actual DB pool connections held",
    ["service"],
)


def init_tracer(service_name: str) -> trace.Tracer:
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "").strip()
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    if endpoint:
        exporter = OTLPSpanExporter(endpoint=endpoint, timeout=5)
        provider.add_span_processor(BatchSpanProcessor(exporter, schedule_delay_millis=2000))
    trace.set_tracer_provider(provider)
    return trace.get_tracer(service_name)


def emit_log(service_name: str, level: str, message: str, **extra: Any) -> None:
    """Write structured JSON log to stdout and fire-and-forget push to Loki."""
    span_ctx = trace.get_current_span().get_span_context()
    trace_id = format(span_ctx.trace_id, "032x") if span_ctx and span_ctx.trace_id else ""
    span_id = format(span_ctx.span_id, "016x") if span_ctx and span_ctx.span_id else ""
    record: dict[str, Any] = {
        "ts": datetime.now(UTC).isoformat(),
        "service": service_name,
        "level": level,
        "msg": message,
        "trace_id": trace_id,
        "span_id": span_id,
    }
    record.update(extra)
    line = json.dumps(record, separators=(",", ":"))
    print(line, flush=True)

    loki_url = os.environ.get("LOKI_PUSH_URL", "").strip()
    if loki_url:
        ts_ns = str(time.time_ns())
        payload = {
            "streams": [
                {
                    "stream": {"service": service_name, "level": level},
                    "values": [[ts_ns, line]],
                }
            ]
        }

        def _push() -> None:
            try:
                httpx.post(loki_url, json=payload, timeout=2.0)
            except Exception:  # noqa: S110
                pass

        threading.Thread(target=_push, daemon=True).start()
