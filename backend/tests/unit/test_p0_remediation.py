"""P0 remediation unit tests: Gemini header transport, structured predictions/falsifiers,
and credential-safe error logging."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch
from uuid import uuid4

from cryptography.fernet import Fernet

from app.adapters.llm import GeminiAdapter
from app.config import Settings
from app.domain.contracts import EvidenceRecord, GenerationMode


def _gemini_settings() -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="test",
        database_url="postgresql+psycopg://u:p@127.0.0.1:15432/t",  # type: ignore[arg-type]
        session_pepper="a" * 64,  # type: ignore[arg-type]
        csrf_secret="b" * 64,  # type: ignore[arg-type]
        encryption_keys=f"v1:{Fernet.generate_key().decode()}",  # type: ignore[arg-type]
        encryption_active_key_id="v1",
        llm_provider="gemini",
        llm_allow_external_egress=True,
        gemini_api_key="AIzaTestHeaderOnlyKey1234567890",  # type: ignore[arg-type]
    )


def test_gemini_uses_header_not_query_param_and_parses_predictions_falsifiers() -> None:
    payload_text = json.dumps(
        {
            "hypotheses": [
                {
                    "causal_class": "DEPENDENCY",
                    "component": "payment",
                    "mechanism": "Downstream payment gateway 503 timeout",
                    "mechanism_atoms": ["payment_503", "timeout"],
                    "assumptions": ["retries_enabled"],
                    "required_evidence": ["trace"],
                    "predictions": [
                        {
                            "signal": "metric:error_rate_5m",
                            "scope": "payment",
                            "comparator": ">",
                            "direction": "up",
                            "window_seconds": 300,
                        }
                    ],
                    "falsifiers": ["payment_traces_all_200"],
                }
            ]
        }
    )
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": payload_text}]}}]
    }

    mock_client = MagicMock()
    mock_client.post.return_value = mock_resp
    mock_client.__enter__.return_value = mock_client
    mock_client.__exit__.return_value = False

    ev = EvidenceRecord(
        id=uuid4(),
        workspace_id=uuid4(),
        incident_id=uuid4(),
        provider="prometheus",
        source_id="p1",
        canonical_hash="h1",
        observed_at=datetime.now(UTC),
        ingested_at=datetime.now(UTC),
        service_id="payment",
        signal_type="metric:error_rate_5m",
        measurement_value=0.6,
        reliability=0.9,
        provenance_confidence=0.9,
    )

    with patch("app.adapters.llm.httpx.Client", return_value=mock_client):
        batch = GeminiAdapter(_gemini_settings()).generate_hypotheses(
            incident_title="Payment 5xx",
            service="payment",
            evidence=[ev],
        )

    assert batch.generation_mode == GenerationMode.LLM
    assert len(batch.proposals) == 1
    prop = batch.proposals[0]
    assert len(prop.predictions) == 1
    assert prop.predictions[0].signal == "metric:error_rate_5m"
    assert prop.predictions[0].window_seconds == 300
    assert prop.falsifiers == ("payment_traces_all_200",)

    # Verify API key sent via header ONLY — never in query params or URL!
    call_args = mock_client.post.call_args
    assert "params" not in call_args.kwargs
    assert "key=" not in call_args.args[0]
    assert call_args.kwargs["headers"]["x-goog-api-key"] == "AIzaTestHeaderOnlyKey1234567890"


def test_gemini_error_log_does_not_leak_credentials(caplog: object) -> None:
    secret = "AIzaTestHeaderOnlyKey1234567890"
    mock_client = MagicMock()
    mock_client.post.side_effect = RuntimeError(f"boom with {secret} in URL")
    mock_client.__enter__.return_value = mock_client
    mock_client.__exit__.return_value = False

    with (
        patch("app.adapters.llm.httpx.Client", return_value=mock_client),
        caplog.at_level(logging.WARNING, logger="echoproof.llm"),  # type: ignore[attr-defined]
    ):
        batch = GeminiAdapter(_gemini_settings()).generate_hypotheses(
            incident_title="Outage",
            service="gateway",
            evidence=[],
        )

    assert batch.generation_mode == GenerationMode.DEGRADED_TEMPLATE
    assert batch.fallback_reason == "llm_fallback:RuntimeError"
    assert secret not in caplog.text  # type: ignore[attr-defined]
