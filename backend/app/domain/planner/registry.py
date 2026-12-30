"""Fixed allowlisted read-only diagnostic test registry (pure domain)."""

from __future__ import annotations

from app.domain.contracts import Role, TestDefinitionRecord

ALLOWLISTED_TESTS: dict[str, TestDefinitionRecord] = {
    "check_service_error_rate": TestDefinitionRecord(
        test_id="check_service_error_rate",
        action_type="prometheus_template",
        arg_schema={"template_id": "error_rate_5m", "service": "str"},
        applicable_components=("gateway", "checkout", "payment"),
        read_only=True,
        cost_units=0.5,
        timeout_seconds=10,
        required_role=Role.ANALYST,
    ),
    "check_service_latency_p95": TestDefinitionRecord(
        test_id="check_service_latency_p95",
        action_type="prometheus_template",
        arg_schema={"template_id": "latency_p95_seconds_5m", "service": "str"},
        applicable_components=("gateway", "checkout", "payment"),
        read_only=True,
        cost_units=0.5,
        timeout_seconds=10,
        required_role=Role.ANALYST,
    ),
    "check_db_pool_usage": TestDefinitionRecord(
        test_id="check_db_pool_usage",
        action_type="prometheus_template",
        arg_schema={"template_id": "db_pool_in_use", "service": "str"},
        applicable_components=("checkout", "gateway"),
        read_only=True,
        cost_units=0.8,
        timeout_seconds=10,
        required_role=Role.ANALYST,
    ),
    "check_recent_error_logs": TestDefinitionRecord(
        test_id="check_recent_error_logs",
        action_type="loki_recent_logs",
        arg_schema={"service": "str", "limit": "int"},
        applicable_components=("gateway", "checkout", "payment"),
        read_only=True,
        cost_units=1.0,
        timeout_seconds=15,
        required_role=Role.ANALYST,
    ),
    "check_recent_traces": TestDefinitionRecord(
        test_id="check_recent_traces",
        action_type="jaeger_recent_traces",
        arg_schema={"service": "str", "limit": "int"},
        applicable_components=("gateway", "checkout", "payment"),
        read_only=True,
        cost_units=1.2,
        timeout_seconds=15,
        required_role=Role.ANALYST,
    ),
    "check_provenance_source": TestDefinitionRecord(
        test_id="check_provenance_source",
        action_type="lineage_audit",
        arg_schema={"service": "str"},
        applicable_components=("gateway", "checkout", "payment"),
        read_only=True,
        cost_units=0.2,
        timeout_seconds=5,
        required_role=Role.ANALYST,
    ),
}


def get_test_definition(test_id: str) -> TestDefinitionRecord:
    spec = ALLOWLISTED_TESTS.get(test_id)
    if spec is None:
        raise ValueError(f"Test '{test_id}' is not in the allowlisted read-only registry.")
    return spec
