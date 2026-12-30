# ECHO-PROOF DIAGNOSIS — Build Status

> Updated at every phase gate with **actual** executed commands, pass/fail/not-run outcomes, known limitations, and screenshots/logs. Never fabricate results.

Last updated: `2026-12-30` (**Phase 1 Acceptance Gate Passed — Ready for Phase 2 Approval**)

---

## Environment Snapshot (Updated 2026-12-30)

| Item | Observed Value | Notes |
|---|---|---|
| OS | Windows 11 Home Single Language 10.0.26300 (64-bit) | PowerShell 5.1 shell |
| CPU | 13th Gen Intel Core i5-13450HX (16 logical CPUs) | — |
| RAM | 15.71 GB total / **0.97 GB free** with all 14 containers running | Stop `lab` profile when not running live drills |
| Disk (C:) | 59.1 GB free / 415.62 GB used | Monitor Docker image/volume growth |
| Git | `2.51.1.windows.1` | User manages all commits |
| Python (project venv) | `3.12.10` via `uv 0.12.7` (`backend/uv.lock`) | Avoid bare `python` (`3.10.11`) |
| Node / npm / pnpm | `v22.21.0` / `10.9.4` / `11.11.0` (`frontend/pnpm-lock.yaml`) | `allowBuilds.esbuild` in `frontend/pnpm-workspace.yaml` |
| Docker / Compose | `29.7.2` / `v5.5.0` | **Running** (4 platform + 10 lab containers) |
| Local Host Ports | Postgres `127.0.0.1:15432`, Proxy `127.0.0.1:8088`, Lab controller `127.0.0.1:18090` | Host `5432` and `8080` occupied |

## Tested Key Package Versions

- **Backend (`backend/uv.lock`)**: `fastapi 0.170.5`, `uvicorn 0.58.0`, `pydantic 2.14.4`, `pydantic-settings 2.16.4`, `sqlalchemy 2.1.10`, `alembic 1.20.1`, `psycopg 3.3.11`, `argon2-cffi 23.1.0`, `cryptography 45.0.7`, `httpx 0.29.0`, `pytest 8.4.2`, `hypothesis 6.179.0`, `ruff 0.17.8`, `mypy 1.20.2`.
- **Frontend (`frontend/pnpm-lock.yaml`)**: `react 18.3.1`, `@tanstack/react-query 5.109.0`, `tailwindcss 4.3.5`, `vite 6.4.6`, `typescript 5.6.3`, `vitest 2.1.9`, `eslint 9.39.5`, `openapi-typescript 7.13.0`.
- **Lab Observability Images**: `prom/prometheus:v2.55.1`, `prom/alertmanager:v0.27.0`, `otel/opentelemetry-collector:0.114.0`, `jaegertracing/all-in-one:1.63.0`, `grafana/loki:3.3.0`.

---

## Phase Gate Checklist

| Phase | Name | Status | Gate Evidence |
|---|---|---|---|
| **Pre-0** | Workspace inspection, architecture docs, ADR 0001, Phase 0 plan | **DONE** | Committed by user (`1e079b3`) |
| **Phase 0** | Contracts & safe scaffold | **PASS** *(Chrome visual check `NOT RUN`)* | Postgres 16 migration cycle, 20/20 backend tests, 2/2 frontend tests, Compose proxy smoke on `127.0.0.1:8088` |
| **Phase 1** | Actual lab & live monitoring integration | **PASS** | 26/26 backend tests, SSRF/redaction/lease-recovery tests, **all 14 containers live**, real fault → Prometheus → Alertmanager → webhook → worker → 25 evidence items (`prometheus: 5, loki: 10, jaeger: 10`, 11 trace IDs), clean truth-leak scan, internal `/metrics` |
| **Phase 2** | Pure reasoning core | `NOT STARTED` | Awaiting user approval |
| **Phase 3** | Research & RL | `NOT STARTED` | — |
| **Phase 4** | Evidence Desk workbench UI | `NOT STARTED` | — |
| **Phase 5** | Hardening & measurement | `NOT STARTED` | — |
| **Phase 6** | Demo release | `NOT STARTED` | — |

---

## Phase 1 Verification Log (Actual Results — 2026-12-30)

| Check | Command / Action | Status | Result |
|---|---|---|---|
| Compose lab YAML syntax | `docker compose -f compose.yaml -f compose.lab.yaml --profile lab config --quiet` | **PASS** | Syntax OK |
| Backend lint & strict mypy | `uv run ruff check .` & `uv run mypy app tests` | **PASS** | `All checks passed!` / `Success: no issues found in 41 source files` |
| Backend unit tests (incl. SSRF, redaction, adapters) | `uv run pytest tests/unit -v` | **PASS** | `21 passed` (`test_ssrf_and_redaction.py` blocks metadata `169.254.169.254`, redirects `302`, oversized bodies, embedded creds, PromQL injection) |
| Backend Postgres integration tests | `uv run pytest tests/integration -v` | **PASS** | `5 passed` (webhook auth/URL-secret/dedup, resolved ≠ proof, `SKIP LOCKED` lease recovery, retry→DLQ, 2-workspace isolation on incidents/evidence/events) |
| OpenAPI export & TS codegen | `create_app().openapi()` -> `pnpm run gen:api && typecheck && build` | **PASS** | All 17 routes synced cleanly; `dist/` built in `663ms` |
| Isolated `lab` secrets & gitignore | `.\scripts\setup-lab.ps1` + `git check-ignore -v lab/secrets/webhook_token` | **PASS** | Token written to `lab/secrets/webhook_token` (ignored by `.gitignore:31`) |
| Live integration `/verify` endpoints | `POST /api/v1/integrations/{id}/verify` | **PASS** | `Lab Jaeger: HEALTHY`, `Lab Loki: HEALTHY`, `Lab Prometheus: HEALTHY` |
| Live fault → alert → webhook → worker → evidence drill | `payment_outage` via `http://127.0.0.1:18090/runs` | **PASS** | `truth_hidden: True`; `GatewayHighErrorRate` fired; `Alert deliveries=1`, `Unique evidence=25` (`prometheus: 5, loki: 10, jaeger: 10`), `11` distinct trace IDs, events `['ALERT_INGESTED', 'EVIDENCE_COLLECTED']`, truth-leak scan CLEAN, reset & controller-only reveal (`dependency:payment_5xx`) verified |
| Internal `/metrics` probe | `docker compose exec -T api` -> `http://127.0.0.1:8000/metrics` | **PASS** | `alerts_ingested=1`, `incidents=1`, `evidence=25`, `jobs{status="COMPLETED"}=1` (not exposed via Caddy proxy) |
| Chrome visual check | Browser subagent | **NOT RUN** | Chrome remote debugging disabled (`DevToolsActivePort` missing) |

## Known Limitations & Honest Notes

1. **Test DB isolation reminder**: `tests/integration` currently truncates the DB specified by `TEST_DATABASE_URL`; running it against the live dev DB wiped seeded users (re-bootstrapped immediately). In Phase 2/5 use a separate `echoproof_test` database.
2. **Lab controller truth store**: Currently stored in isolated container memory inside `lab-controller` (private `lab` network, unreachable from `api`/`worker`, protected by `LAB_CONTROLLER_TOKEN`); durable separate `lab-postgres` persistence is deferred until Phase 3 dataset generation.
3. **Low host free RAM (~0.97 GB)** with all 14 containers up; stop the `lab` profile with `docker compose -f compose.yaml -f compose.lab.yaml --profile lab down` when not actively testing live telemetry.
4. **Phase 1 scope**: Evidence collection and ingestion are complete; hypothesis generation, lineage DAG deduplication scoring, belief updates, and decision gates are **Phase 2**.
5. **Starlette deprecation warning**: `fastapi.testclient` suggests `httpx2`; non-blocking.
