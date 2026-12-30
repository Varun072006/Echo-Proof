# ECHO-PROOF DIAGNOSIS

> **TECHgium PID TG0921555** · Bannari Amman Institute of Technology  
> Lineage-aware incident root-cause investigation engine with bounded RL-guided diagnostic planning.

**LLM proposes, mathematics judges, RL investigates.**

Status: **Phases 0–6 Implemented (v0.1.0-demo)** — see [docs/build-status.md](docs/build-status.md) for every **actual** passed and `NOT RUN` check. No fabricated benchmarks, telemetry, or provider claims.

---

## Architecture Overview

- **Modular monolith + separate async worker** sharing one Python 3.12 backend image (`backend/`).
- **PostgreSQL 16** provides ACID multi-tenant persistence (compound FKs `(workspace_id, <entity_id>)`) AND the durable `FOR UPDATE SKIP LOCKED` job queue (lease recovery, jittered retry, DLQ).
- **Pure reasoning core** (`backend/app/domain/`): AST-enforced one-way dependency rule (zero FastAPI, SQLAlchemy, HTTP, or LLM imports).
- **Evidence Desk UI** (`frontend/`): React 18 + TypeScript + Vite + Tailwind v4 consuming OpenAPI-generated types, served same-origin behind **Caddy**.
- **Isolated `lab` profile** (`compose.lab.yaml`): instrumented FastAPI `gateway`, `checkout`, `payment`, `loadgen`, hidden-truth `lab-controller`, `otel-collector`, `jaeger`, `loki`, `prometheus`, and `alertmanager`.
- **Isolated `ml/` research env** (`ml/uv.lock`): Gymnasium environments, seeded tabular Q-learning, temperature scaling calibration, and fair baseline comparisons.

## Documentation

- [Architecture & Sequence Diagrams](docs/architecture.md)
- [ADR 0001 — Scope, Stack & Deviations](docs/adr/0001-scope.md)
- [ADR 0002 — Auth, Sessions & Multi-Tenant Isolation](docs/adr/0002-auth-and-tenancy.md)
- [Threat Model & Security Design](docs/security.md)
- [API v1 Contract](docs/contracts/api-v1.md)
- [Operations & Deployment Runbook](docs/runbook.md)
- [6-Minute Judge Demo Script](docs/demo.md)
- [Build Status & Actual Verification Log](docs/build-status.md)
- [Agent Guidelines](AGENTS.md)

## Quick Start

```powershell
# 1. Generate local gitignored .env with random secrets
.\scripts\bootstrap.ps1

# 2. Start default platform stack (Postgres 127.0.0.1:15432, API, Worker, Caddy proxy)
docker compose up --build -d

# 3. Migrate DB & bootstrap initial ADMIN (reads credentials from .env)
docker compose exec -T api alembic upgrade head
$envMap = @{}; Get-Content .env | ForEach-Object { if ($_ -match '^([^#][^=]*)=(.*)$') { $envMap[$matches[1].Trim()] = $matches[2].Trim() } }
docker compose exec -T -e BOOTSTRAP_ADMIN_PASSWORD="$($envMap['BOOTSTRAP_ADMIN_PASSWORD'])" api `
  python -m app.cli bootstrap-admin --email "$($envMap['BOOTSTRAP_ADMIN_EMAIL'])" --workspace "$($envMap['BOOTSTRAP_WORKSPACE_NAME'])"

# 4. Optional: start isolated live telemetry lab (10 containers)
.\scripts\setup-lab.ps1
docker compose -f compose.yaml -f compose.lab.yaml --profile lab up --build -d
```

Open `http://127.0.0.1:8080` (or `PUBLIC_PROXY_PORT` in `.env` — local verified dev used `8088`). Stop everything cleanly with:
```powershell
docker compose -f compose.yaml -f compose.lab.yaml --profile lab down
```

## Actual Measured Results (Not Targets)

| Measurement | Actual Result | Context |
|---|---|---|
| Live Phase 1 E2E fault drill (`payment_outage`) | `25` unique evidence rows (`prometheus: 5, loki: 10, jaeger: 10`), `11` trace IDs, clean truth-leak scan | Real Docker lab → Alertmanager webhook → worker |
| Deck 5-echo ablation (computed live) | Single `0.4627249357`, B3 naive 5 `0.9785783425` (drift `+0.5159`), lineage 5 `0.4627249357` (**drift `0.0`**) | Unit test + `ml/baselines.py` |
| Toy preparatory-context check (horizon 2, 300 ep) | Greedy EIG cost `3.0` vs Q-learning cost **`1.2`** (`100%` acc) | Synthetic toy, NOT hardware |
| Held-out baselines (`n=600`, `sim-split-v1.json`) | `two_step_risk_lookahead` **`-3.45`** (default, `90.8%` cov, `92.5%` sel acc) vs `greedy_eig` `-4.35`, `rl_tabular_q` `-4.60`, `random` `-6.37`, `cheapest` `-7.84` | Synthetic `IncidentRCASimEnv` |
| Held-out calibration (`n=600`, fitted on `n=400`) | `T=1.0065`, raw `ECE=0.0257`, cal `ECE=0.0384` | Synthetic simulator |
| Pure scorer + lineage (`500` obs × `30` runs) | `p50=4.779 ms`, **`p95=6.298 ms`**, `10` parallel (`100` obs) wall `10.865 ms` | Python 3.12 laptop |
| Webhook ingress ack (`10 alerts/s`, `10s` = `100` HTTP) | `100/100` `202`, `0` dup jobs, `p50=12.64 ms`, **`p95=19.71 ms`** | Live Caddy → FastAPI → Postgres 16 |
| Automated tests & secret scan | Backend **`37/37`** (`unit`+`integration`+`security`), Frontend **`3/3`**, ML **`5/5`**, secret scan **`0/131`** findings | Dedicated `echoproof_test` DB |

### Explicitly `NOT RUN` / Known Limitations
- **External Gemini API & RCAEval download**: disabled/opt-in by default (`LLM_PROVIDER=disabled`, `LLM_ALLOW_EXTERNAL_EGRESS=false`). System runs cleanly in explicit `DEGRADED_TEMPLATE` / `UNCALIBRATED` mode.
- **Playwright E2E / automated Chrome screenshots (`1440×900`, `390px`)**: Playwright/Chromium not installed and Chrome remote debugging disabled (`DevToolsActivePort` missing).
- **Full `60s` sustained webhook soak**: measured `10s` (`100` deliveries @ `10 alerts/s`).
- **`lab-controller` truth store**: currently isolated in-memory inside the `lab-controller` container (separate network, `LAB_CONTROLLER_TOKEN`); durable separate DB storage planned as P2 improvement.
- **Single-replica login rate limiter & RLS**: in-process limiter; tenant isolation enforced via server-derived `workspace_id` + scoped queries + DB composite FKs (PostgreSQL RLS not claimed).

## Privacy & Security Defaults

- Zero bundled passwords; initial admin created via CLI/env secret.
- Argon2id hashes, opaque DB-hashed `HttpOnly` `SameSite=Lax` cookies, synchronizer CSRF + `Origin` checks.
- Retrievable integration secrets encrypted via versioned Fernet (`ENCRYPTION_KEYS`); webhook bearer tokens HMAC-hashed and constant-time verified.
- Strict SSRF host/port/IP allowlists + redirect rejection; fixed allowlisted query templates only (zero LLM shell/SQL/PromQL).
- Ground truth strictly excluded from platform DB, telemetry, prompts, RL observations, and investigator UI.
