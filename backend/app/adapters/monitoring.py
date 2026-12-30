"""Read-only monitoring adapters using fixed allowlisted query templates.

No arbitrary PromQL, LogQL, SQL, or shell commands are accepted from external callers or LLMs.
All outbound HTTP traffic passes through ``SafeHTTPClient``.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from app.adapters.redaction import redact_text
from app.adapters.ssrf import SafeHTTPClient

_SAFE_SERVICE_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._\-]{0,63}$")

# Fixed allowlisted Prometheus query templates (typed service parameter only).
PROMETHEUS_TEMPLATES: dict[str, str] = {
    "error_rate_5m": (
        'sum(rate(http_requests_total{{service="{service}",status=~"5.."}}[5m])) '
        '/ clamp_min(sum(rate(http_requests_total{{service="{service}"}}[5m])), 1e-6)'
    ),
    "request_rate_1m": (
        'sum(rate(http_requests_total{{service="{service}"}}[1m]))'
    ),
    "latency_p95_seconds_5m": (
        'histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket'
        '{{service="{service}"}}[5m])) by (le))'
    ),
    "db_pool_in_use": (
        'avg(db_pool_connections_in_use{{service="{service}"}})'
    ),
    "service_up": (
        'max(up{{service="{service}"}})'
    ),
}


def validate_service_name(service: str) -> str:
    cleaned = service.strip()
    if not _SAFE_SERVICE_RE.match(cleaned):
        raise ValueError(f"Invalid service identifier '{service}'.")
    return cleaned


def compute_canonical_hash(
    *,
    provider: str,
    signal_type: str,
    service_id: str,
    query_ref: str,
    window_start: datetime | None,
    window_end: datetime | None,
    measurement_value: float | None,
    snippet: str | None,
) -> str:
    """Deterministic SHA-256 fingerprint for semantic evidence observation identity."""
    ws = window_start.astimezone(UTC).isoformat() if window_start else ""
    we = window_end.astimezone(UTC).isoformat() if window_end else ""
    val = f"{measurement_value:.6f}" if measurement_value is not None else ""
    raw = "|".join([provider, signal_type, service_id, query_ref, ws, we, val, snippet or ""])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CollectedObservation:
    provider: str
    source_id: str
    signal_type: str
    service_id: str
    observed_at: datetime
    window_start: datetime | None
    window_end: datetime | None
    measurement_value: float | None
    unit: str | None
    redacted_snippet: str | None
    query_ref: str
    trace_id: str | None
    span_id: str | None
    reliability: float
    provenance_confidence: float
    provenance_reason: str
    is_missing: bool
    is_stale: bool

    @property
    def canonical_hash(self) -> str:
        return compute_canonical_hash(
            provider=self.provider,
            signal_type=self.signal_type,
            service_id=self.service_id,
            query_ref=self.query_ref,
            window_start=self.window_start,
            window_end=self.window_end,
            measurement_value=self.measurement_value,
            snippet=self.redacted_snippet,
        )


class PrometheusAdapter:
    """Read-only Prometheus HTTP API adapter (fixed templates only)."""

    def __init__(self, base_url: str, http_client: SafeHTTPClient) -> None:
        self._base_url = base_url.rstrip("/")
        self._client = http_client

    def verify(self) -> bool:
        data = self._client.get_json(f"{self._base_url}/api/v1/status/buildinfo")
        return data.get("status") == "success"

    def query_template(
        self,
        *,
        template_id: str,
        service: str,
        now: datetime | None = None,
    ) -> CollectedObservation:
        if template_id not in PROMETHEUS_TEMPLATES:
            raise ValueError(f"Unknown Prometheus template '{template_id}'.")
        safe_service = validate_service_name(service)
        expr = PROMETHEUS_TEMPLATES[template_id].format(service=safe_service)
        ts = now or datetime.now(UTC)

        data = self._client.get_json(
            f"{self._base_url}/api/v1/query",
            params={"query": expr},
        )
        result_block = data.get("data")
        results = result_block.get("result", []) if isinstance(result_block, dict) else []
        if not isinstance(results, list) or not results:
            return CollectedObservation(
                provider="prometheus",
                source_id=f"prom:{template_id}:{safe_service}",
                signal_type=f"metric:{template_id}",
                service_id=safe_service,
                observed_at=ts,
                window_start=None,
                window_end=ts,
                measurement_value=None,
                unit=_template_unit(template_id),
                redacted_snippet="No series returned for bounded query.",
                query_ref=f"template:{template_id}(service={safe_service})",
                trace_id=None,
                span_id=None,
                reliability=0.9,
                provenance_confidence=0.95,
                provenance_reason="Direct Prometheus API query returned empty vector.",
                is_missing=True,
                is_stale=False,
            )

        first = results[0]
        val_pair = first.get("value", []) if isinstance(first, dict) else []
        raw_val = float(val_pair[1]) if isinstance(val_pair, list) and len(val_pair) >= 2 else None
        sample_ts = (
            datetime.fromtimestamp(float(val_pair[0]), tz=UTC)
            if isinstance(val_pair, list) and len(val_pair) >= 2
            else ts
        )
        is_stale = (ts - sample_ts).total_seconds() > 300
        return CollectedObservation(
            provider="prometheus",
            source_id=f"prom:{template_id}:{safe_service}",
            signal_type=f"metric:{template_id}",
            service_id=safe_service,
            observed_at=sample_ts,
            window_start=None,
            window_end=sample_ts,
            measurement_value=raw_val if raw_val is not None and raw_val == raw_val else None,
            unit=_template_unit(template_id),
            redacted_snippet=None,
            query_ref=f"template:{template_id}(service={safe_service})",
            trace_id=None,
            span_id=None,
            reliability=0.92,
            provenance_confidence=0.95,
            provenance_reason="Direct read-only Prometheus instant query template.",
            is_missing=raw_val is None or raw_val != raw_val,
            is_stale=is_stale,
        )


def _template_unit(template_id: str) -> str:
    if "latency" in template_id:
        return "seconds"
    if "rate" in template_id:
        return "ratio" if "error" in template_id else "req/s"
    if "pool" in template_id:
        return "connections"
    return "scalar"


class LokiAdapter:
    """Read-only Loki HTTP API adapter (bounded LogQL template only)."""

    def __init__(self, base_url: str, http_client: SafeHTTPClient) -> None:
        self._base_url = base_url.rstrip("/")
        self._client = http_client

    def verify(self) -> bool:
        # Loki returns plain text "ready" on /ready, so verify buildinfo JSON cleanly.
        data = self._client.get_json(f"{self._base_url}/loki/api/v1/labels")
        return data.get("status") == "success"

    def fetch_recent_error_logs(
        self,
        *,
        service: str,
        limit: int = 10,
        now: datetime | None = None,
        lookback_seconds: int = 600,
    ) -> list[CollectedObservation]:
        safe_service = validate_service_name(service)
        bounded_limit = max(1, min(limit, 50))
        end_dt = now or datetime.now(UTC)
        start_ns = int((end_dt.timestamp() - max(60, min(lookback_seconds, 1800))) * 1e9)
        end_ns = int(end_dt.timestamp() * 1e9)
        expr = f'{{service="{safe_service}"}}'
        data = self._client.get_json(
            f"{self._base_url}/loki/api/v1/query_range",
            params={
                "query": expr,
                "start": str(start_ns),
                "end": str(end_ns),
                "limit": bounded_limit,
                "direction": "BACKWARD",
            },
        )
        result_block = data.get("data")
        streams = result_block.get("result", []) if isinstance(result_block, dict) else []
        observations: list[CollectedObservation] = []
        if isinstance(streams, list):
            for stream in streams:
                if not isinstance(stream, dict):
                    continue
                values = stream.get("values", [])
                if not isinstance(values, list):
                    continue
                for entry in values:
                    if not isinstance(entry, list) or len(entry) < 2:
                        continue
                    ts_ns, raw_line = str(entry[0]), str(entry[1])
                    obs_dt = datetime.fromtimestamp(int(ts_ns) / 1e9, tz=UTC)
                    trace_id, span_id = _extract_trace_ids(raw_line)
                    observations.append(
                        CollectedObservation(
                            provider="loki",
                            source_id=f"loki:{safe_service}:{ts_ns}",
                            signal_type="log",
                            service_id=safe_service,
                            observed_at=obs_dt,
                            window_start=datetime.fromtimestamp(start_ns / 1e9, tz=UTC),
                            window_end=end_dt,
                            measurement_value=None,
                            unit="log_line",
                            redacted_snippet=redact_text(raw_line, max_length=600),
                            query_ref=f"loki_recent(service={safe_service},limit={bounded_limit})",
                            trace_id=trace_id,
                            span_id=span_id,
                            reliability=0.8,
                            provenance_confidence=0.85,
                            provenance_reason="Direct read-only Loki bounded query_range.",
                            is_missing=False,
                            is_stale=False,
                        )
                    )
        return observations[:bounded_limit]


def _extract_trace_ids(line: str) -> tuple[str | None, str | None]:
    trace_match = re.search(r'"trace_id"\s*:\s*"([0-9a-fA-F]{16,32})"', line)
    span_match = re.search(r'"span_id"\s*:\s*"([0-9a-fA-F]{8,16})"', line)
    return (
        trace_match.group(1) if trace_match else None,
        span_match.group(1) if span_match else None,
    )


class JaegerAdapter:
    """Read-only Jaeger HTTP query API adapter."""

    def __init__(self, base_url: str, http_client: SafeHTTPClient) -> None:
        self._base_url = base_url.rstrip("/")
        self._client = http_client

    def verify(self) -> bool:
        data = self._client.get_json(f"{self._base_url}/api/services")
        return "data" in data

    def fetch_recent_traces(
        self,
        *,
        service: str,
        limit: int = 10,
        lookback: str = "15m",
    ) -> list[CollectedObservation]:
        safe_service = validate_service_name(service)
        bounded_limit = max(1, min(limit, 25))
        data = self._client.get_json(
            f"{self._base_url}/api/traces",
            params={"service": safe_service, "limit": bounded_limit, "lookback": lookback},
        )
        traces = data.get("data", [])
        observations: list[CollectedObservation] = []
        if isinstance(traces, list):
            for trace in traces[:bounded_limit]:
                if not isinstance(trace, dict):
                    continue
                trace_id = str(trace.get("traceID", "")) or None
                spans = trace.get("spans", [])
                if not isinstance(spans, list) or not spans:
                    continue
                root_span = spans[0] if isinstance(spans[0], dict) else {}
                span_id = str(root_span.get("spanID", "")) or None
                start_us = float(root_span.get("startTime", 0) or 0)
                dur_us = float(root_span.get("duration", 0) or 0)
                obs_dt = (
                    datetime.fromtimestamp(start_us / 1e6, tz=UTC)
                    if start_us > 0
                    else datetime.now(UTC)
                )
                op_name = redact_text(str(root_span.get("operationName", "unknown")), 120)
                has_error = any(
                    isinstance(t, dict)
                    and t.get("key") == "error"
                    and str(t.get("value")).lower() == "true"
                    for s in spans
                    if isinstance(s, dict)
                    for t in (s.get("tags") or [])
                )
                observations.append(
                    CollectedObservation(
                        provider="jaeger",
                        source_id=f"jaeger:{safe_service}:{trace_id or span_id}",
                        signal_type="trace",
                        service_id=safe_service,
                        observed_at=obs_dt,
                        window_start=None,
                        window_end=obs_dt,
                        measurement_value=dur_us / 1000.0,
                        unit="ms",
                        redacted_snippet=f"op={op_name} spans={len(spans)} error={has_error}",
                        query_ref=f"jaeger_traces(service={safe_service},lookback={lookback})",
                        trace_id=trace_id,
                        span_id=span_id,
                        reliability=0.88,
                        provenance_confidence=0.9,
                        provenance_reason="Direct read-only Jaeger trace query.",
                        is_missing=False,
                        is_stale=False,
                    )
                )
        return observations
