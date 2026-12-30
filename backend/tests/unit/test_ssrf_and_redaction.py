"""Unit tests for SSRF protection, secret redaction, and read-only monitoring adapters."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
import pytest

from app.adapters.monitoring import (
    JaegerAdapter,
    LokiAdapter,
    PrometheusAdapter,
    validate_service_name,
)
from app.adapters.redaction import redact_mapping, redact_text
from app.adapters.ssrf import SafeHTTPClient, SSRFBlockedError, validate_outbound_url


def test_ssrf_blocks_metadata_credentials_ports_and_schemes() -> None:
    allowed = ["prometheus", "127.0.0.1"]
    ports = {80, 443, 9090}

    assert (
        validate_outbound_url(
            "http://prometheus:9090/api/v1/query",
            allowed_hosts=allowed,
            allowed_ports=ports,
            resolve_dns=False,
        )
        == "http://prometheus:9090/api/v1/query"
    )

    with pytest.raises(SSRFBlockedError, match="MONITORING_ALLOWED_HOSTS"):
        validate_outbound_url(
            "http://169.254.169.254/latest/meta-data/",
            allowed_hosts=allowed,
            allowed_ports=ports,
            resolve_dns=False,
        )

    # Even if mistakenly allowlisted, link-local metadata IP is ALWAYS blocked.
    with pytest.raises(SSRFBlockedError, match="blocked range"):
        validate_outbound_url(
            "http://169.254.169.254/latest/meta-data/",
            allowed_hosts=["169.254.169.254"],
            allowed_ports={80},
            resolve_dns=False,
        )

    with pytest.raises(SSRFBlockedError, match="credentials"):
        validate_outbound_url(
            "http://user:pass@prometheus:9090/",
            allowed_hosts=allowed,
            allowed_ports=ports,
            resolve_dns=False,
        )

    with pytest.raises(SSRFBlockedError, match="Port"):
        validate_outbound_url(
            "http://prometheus:22/",
            allowed_hosts=allowed,
            allowed_ports=ports,
            resolve_dns=False,
        )

    with pytest.raises(SSRFBlockedError, match="scheme"):
        validate_outbound_url(
            "file:///etc/passwd",
            allowed_hosts=allowed,
            allowed_ports=ports,
            resolve_dns=False,
        )


def test_safe_http_client_rejects_redirects_and_oversized_responses() -> None:
    redirect_transport = httpx.MockTransport(
        lambda _req: httpx.Response(302, headers={"Location": "http://169.254.169.254/"})
    )
    client = SafeHTTPClient(
        allowed_hosts=["prometheus"],
        allowed_ports={9090},
        transport=redirect_transport,
        resolve_dns=False,
    )
    with pytest.raises(SSRFBlockedError, match="Redirect"):
        client.get_json("http://prometheus:9090/api/v1/query")

    big_transport = httpx.MockTransport(
        lambda _req: httpx.Response(200, content=b'{"x":"' + b"a" * 2048 + b'"}')
    )
    small_client = SafeHTTPClient(
        allowed_hosts=["prometheus"],
        allowed_ports={9090},
        max_response_bytes=512,
        transport=big_transport,
        resolve_dns=False,
    )
    with pytest.raises(ValueError, match="max allowed size"):
        small_client.get_json("http://prometheus:9090/api/v1/query")


def test_redaction_strips_secrets_and_emails() -> None:
    raw = (
        "Authorization: Bearer abc.def.ghi password=mysecret123 "
        "token=epw_abcdefghijkl123456 email=user@example.org"
    )
    cleaned = redact_text(raw)
    assert "abc.def.ghi" not in cleaned
    assert "mysecret123" not in cleaned
    assert "epw_abcdefghijkl123456" not in cleaned
    assert "user@example.org" not in cleaned
    assert "[REDACTED]" in cleaned

    nested = redact_mapping({"authorization": "Bearer xyz", "nested": {"api_key": "123"}})
    assert nested["authorization"] == "[REDACTED]"
    assert nested["nested"] == {"api_key": "[REDACTED]"}


def test_monitoring_adapters_reject_injection_and_parse_signals() -> None:
    with pytest.raises(ValueError, match="Invalid service"):
        validate_service_name('gateway"} or vector(1) #')

    now = datetime.now(UTC)
    prom_transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200,
            json={
                "status": "success",
                "data": {"result": [{"value": [now.timestamp(), "0.42"]}]},
            },
        )
    )
    prom = PrometheusAdapter(
        "http://prometheus:9090",
        SafeHTTPClient(
            allowed_hosts=["prometheus"],
            allowed_ports={9090},
            transport=prom_transport,
            resolve_dns=False,
        ),
    )
    obs = prom.query_template(template_id="error_rate_5m", service="gateway", now=now)
    assert obs.measurement_value == pytest.approx(0.42)
    assert obs.is_missing is False
    assert obs.unit == "ratio"

    with pytest.raises(ValueError, match="Unknown Prometheus template"):
        prom.query_template(template_id="up or 1", service="gateway")

    loki_line = json.dumps(
        {
            "msg": "upstream error token=epw_secretvalue12345",
            "trace_id": "0123456789abcdef0123456789abcdef",
            "span_id": "0123456789abcdef",
        }
    )
    loki_transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "result": [
                        {
                            "stream": {"service": "gateway"},
                            "values": [[str(int(now.timestamp() * 1e9)), loki_line]],
                        }
                    ]
                },
            },
        )
    )
    loki = LokiAdapter(
        "http://loki:3100",
        SafeHTTPClient(
            allowed_hosts=["loki"],
            allowed_ports={3100},
            transport=loki_transport,
            resolve_dns=False,
        ),
    )
    logs = loki.fetch_recent_error_logs(service="gateway", limit=5, now=now)
    assert len(logs) == 1
    assert logs[0].trace_id == "0123456789abcdef0123456789abcdef"
    assert "epw_secretvalue12345" not in (logs[0].redacted_snippet or "")

    jaeger_transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200,
            json={
                "data": [
                    {
                        "traceID": "abcdef0123456789",
                        "spans": [
                            {
                                "spanID": "1111222233334444",
                                "operationName": "gateway.handle_order",
                                "startTime": int(now.timestamp() * 1e6),
                                "duration": 152000,
                                "tags": [{"key": "error", "value": "true"}],
                            }
                        ],
                    }
                ]
            },
        )
    )
    jaeger = JaegerAdapter(
        "http://jaeger:16686",
        SafeHTTPClient(
            allowed_hosts=["jaeger"],
            allowed_ports={16686},
            transport=jaeger_transport,
            resolve_dns=False,
        ),
    )
    traces = jaeger.fetch_recent_traces(service="gateway", limit=5)
    assert len(traces) == 1
    assert traces[0].measurement_value == pytest.approx(152.0)
    assert "error=True" in (traces[0].redacted_snippet or "")
