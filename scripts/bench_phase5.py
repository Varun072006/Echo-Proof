"""Phase 5 real measurements: pure scorer latency (500 obs), 10 parallel runs, and secret scan."""

from __future__ import annotations

import json
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from app.domain.belief.scorer import build_default_priors, score_beliefs
from app.domain.contracts import EvidenceClaim, EvidencePolarity, EvidenceRecord
from app.domain.lineage.graph import build_lineage_groups

REPO_ROOT = Path(__file__).resolve().parents[1]

SECRET_PATTERNS = {
    "google_api_key": re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}\b"),
    "openai_key": re.compile(r"\bsk-[0-9A-Za-z_\-]{30,}\b"),
    "webhook_token_literal": re.compile(r"\bepw_[0-9A-Za-z_\-]{30,}\b"),
    "private_key_pem": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
}


def benchmark_scorer_500() -> dict[str, object]:
    base_ts = datetime(2026, 12, 30, 12, 0, 0, tzinfo=UTC)
    h_ids = [uuid4() for _ in range(5)]
    u_id = uuid4()
    priors = build_default_priors(h_ids, u_id)

    ev_items = [
        EvidenceRecord(
            id=uuid4(),
            workspace_id=uuid4(),
            incident_id=uuid4(),
            provider="prometheus",
            source_id=f"src-{i % 10}",
            canonical_hash=f"obs-{i}",
            observed_at=base_ts + timedelta(seconds=i),
            ingested_at=base_ts + timedelta(seconds=i),
            service_id="gateway",
            signal_type="metric:error_rate_5m",
            measurement_value=0.5,
            reliability=0.9,
            provenance_confidence=0.9,
        )
        for i in range(500)
    ]
    claims = [
        EvidenceClaim(
            id=uuid4(),
            hypothesis_id=h_ids[i % 5],
            evidence_id=ev_items[i].id,
            polarity=EvidencePolarity.SUPPORT,
            observed_value_or_quote="0.5",
            likelihood_label="WEAK_SUPPORT",
            rationale="bench",
            tagger_version="bench",
        )
        for i in range(500)
    ]

    latencies_ms: list[float] = []
    for _ in range(30):
        t0 = time.perf_counter()
        groups, _ = build_lineage_groups(ev_items)
        score_beliefs(priors=priors, groups=groups, claims=claims)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    latencies_ms.sort()

    def _run_one(_idx: int) -> float:
        t0 = time.perf_counter()
        groups, _ = build_lineage_groups(ev_items[:100])
        score_beliefs(priors=priors, groups=groups, claims=claims[:100])
        return (time.perf_counter() - t0) * 1000.0

    t_par0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=10) as pool:
        par_ms = list(pool.map(_run_one, range(10)))
    par_wall_ms = (time.perf_counter() - t_par0) * 1000.0

    return {
        "observations": 500,
        "runs": len(latencies_ms),
        "p50_ms": round(latencies_ms[len(latencies_ms) // 2], 3),
        "p95_ms": round(latencies_ms[int(len(latencies_ms) * 0.95) - 1], 3),
        "max_ms": round(latencies_ms[-1], 3),
        "target_under_100ms": latencies_ms[int(len(latencies_ms) * 0.95) - 1] < 100.0,
        "parallel_10_runs_100_obs_wall_ms": round(par_wall_ms, 3),
        "parallel_10_runs_mean_ms": round(sum(par_ms) / len(par_ms), 3),
    }


def scan_tracked_files_for_secrets() -> dict[str, object]:
    out = subprocess.check_output(["git", "ls-files"], cwd=REPO_ROOT, text=True)
    files = [line.strip() for line in out.splitlines() if line.strip()]
    findings: list[dict[str, str]] = []
    for rel in files:
        if rel.endswith((".png", ".jpg", ".ico", ".lock", ".pdf")):
            continue
        p = REPO_ROOT / rel
        if not p.is_file():
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        for label, rx in SECRET_PATTERNS.items():
            if rx.search(text):
                findings.append({"file": rel, "pattern": label})
    return {
        "files_scanned": len(files),
        "env_tracked": ".env" in files,
        "lab_secrets_tracked": any(f.startswith("lab/secrets/") for f in files),
        "findings": findings,
    }


if __name__ == "__main__":
    report = {
        "scorer_benchmark": benchmark_scorer_500(),
        "secret_scan": scan_tracked_files_for_secrets(),
    }
    print(json.dumps(report, indent=2))
