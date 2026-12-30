"""Secret & PII redaction helper for untrusted logs, alerts, and evidence snippets."""

from __future__ import annotations

import re

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[A-Za-z0-9._\-+/=]+"), r"\1[REDACTED]"),
    (
        re.compile(r"(?i)(password|passwd|secret|api[_-]?key|token)(\s*[:=]\s*)['\"]?[^\s'\",&}]+"),
        r"\1\2[REDACTED]",
    ),
    (re.compile(r"\bepw_[A-Za-z0-9_\-]{12,}\b"), "[REDACTED_WEBHOOK_TOKEN]"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bsk-[0-9A-Za-z_\-]{20,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
)


def redact_text(text: str, max_length: int = 2000) -> str:
    """Redact common secret/token/email patterns and bound snippet length."""
    result = text
    for pattern, repl in _PATTERNS:
        result = pattern.sub(repl, result)
    if len(result) > max_length:
        return result[:max_length] + "...[TRUNCATED]"
    return result


def redact_mapping(data: dict[str, object]) -> dict[str, object]:
    """Recursively redact values in JSON-compatible dictionaries."""
    sensitive_keys = {
        "password",
        "passwd",
        "secret",
        "token",
        "api_key",
        "authorization",
        "cookie",
        "set-cookie",
        "x-api-key",
    }
    cleaned: dict[str, object] = {}
    for key, value in data.items():
        if key.lower() in sensitive_keys:
            cleaned[key] = "[REDACTED]"
        elif isinstance(value, str):
            cleaned[key] = redact_text(value)
        elif isinstance(value, dict):
            cleaned[key] = redact_mapping(value)
        elif isinstance(value, list):
            cleaned[key] = [
                redact_mapping(item)
                if isinstance(item, dict)
                else (redact_text(item) if isinstance(item, str) else item)
                for item in value
            ]
        else:
            cleaned[key] = value
    return cleaned
