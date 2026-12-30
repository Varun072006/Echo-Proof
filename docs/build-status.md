# ECHO-PROOF DIAGNOSIS — Build Status

> Updated at every phase gate with **actual** executed commands, pass/fail/not-run outcomes, known limitations, and screenshots/logs. Never fabricate results.

Last updated: `2026-12-30` (**Phase 0 Complete — Ready for Phase 1 Approval**; browser visual check `NOT RUN` — Chrome remote debugging disabled)

---

## Environment Snapshot (Updated 2026-12-30)

| Item | Observed Value | Notes |
|---|---|---|
| OS | Windows 11 Home Single Language 10.0.26300 (64-bit) | PowerShell 5.1 shell |
| CPU | 13th Gen Intel Core i5-13450HX (16 logical CPUs) | — |
| RAM | 15.71 GB total / **1.42 GB free** with Docker Desktop up | Keep Compose `lab` profile lean in Phase 1 |
| Disk (C:) | 59.1 GB free / 415.62 GB used | Monitor Docker image/volume growth |
| Git | `2.51.1.windows.1` | User manages all commits |
| Python (project venv) | `3.12.10` via `uv 0.12.7` (`backend/uv.lock`) | Avoid bare `python` (`3.10.11`) |
| Node / npm / pnpm | `v22.21.0` / `10.9.4` / `11.11.0` (`frontend/pnpm-lock.yaml`) | `allowBuilds.esbuild` in `frontend/pnpm-workspace.yaml` |
| Docker / Compose | `29.7.2` / `v5.5.0` | **Running** (`MemTotal ~7.6 GiB` allocated) |
| Local Host Ports | `5432` (native PG15) & `8080` occupied | Local `.env` uses Postgres `127.0.0.1:15432` and proxy `127.0.0.1:8088` |

## Tested Key Package Versions

- **Backend (`backend/uv.lock`)**: `fastapi 0.170.5`, `uvicorn 0.58.0`, `pydantic 2.14.4`, `pydantic-settings 2.16.4`, `sqlalchemy 2.1.10`, `alembic 1.20.1`, `psycopg 3.3.11`, `argon2-cffi 23.1.0`, `cryptography 45.0.7`, `httpx 0.29.0`, `pytest 8.4.2`, `hypothesis 6.179.0`, `ruff 0.17.8`, `mypy 1.20.2`.
- **Frontend (`frontend/pnpm-lock.yaml`)**: `react 18.3.1`, `@tanstack/react-query 5.109.0`, `tailwindcss 4.3.5`, `vite 6.4.6`, `typescript 5.6.3`, `vitest 2.1.9`, `eslint 9.39.5`, `openapi-typescript 7.13.0`.

## Source Document Check

| Source | Status |
|---|---|
| `ECHO-PROOF_Master_Build_Plan.md` | **PRESENT** (45,935 bytes, 328 lines) — read in full |
| Original 15-slide PPT & speaker script | **MISSING** — requirements covered via master build plan & prompt |
| `ECHO-PROOF_Antigravity_Build_Prompt.md` | **MISSING** — prompt supplied directly in chat |

---

## Phase Gate Checklist

| Phase | Name | Status | Gate Evidence |
|---|---|---|---|
| **Pre-0** | Workspace inspection, architecture docs, ADR 0001, Phase 0 plan | **DONE** | Committed by user (`1e079b3`) |
| **Phase 0** | Contracts & safe scaffold | **PASS** *(browser visual check `NOT RUN`)* | Live Postgres 16 migration cycle, 20/20 backend tests, 2/2 frontend tests, Compose stack healthy on `127.0.0.1:8088`, live proxy smoke passed |
| **Phase 1** | Actual lab & live monitoring integration | `NOT STARTED` | Awaiting user approval |
| **Phase 2** | Pure reasoning core | `NOT STARTED` | — |
| **Phase 3** | Research & RL | `NOT STARTED` | — |
| **Phase 4** | Evidence Desk workbench UI | `NOT STARTED` | — |
| **Phase 5** | Hardening & measurement | `NOT STARTED` | — |
| **Phase 6** | Demo release | `NOT STARTED` | — |

---

## Phase 0 Verification Log (Actual Results — 2026-12-30)

| Check | Command / Action | Status | Result |
|---|---|---|---|
| Compose YAML syntax | `docker compose --env-file .env.example config --quiet` & `-f compose.lab.yaml` | **PASS** | Both valid |
| Local `.env` bootstrap | `.\scripts\bootstrap.ps1` + `git check-ignore -v .env` | **PASS** | Generated random secrets; ignored by `.gitignore:25:.env` (fixed PS 5.1 3-arg `Replace` bug) |
| Backend lint & strict mypy | `uv run ruff check .` & `uv run mypy app tests` | **PASS** | `All checks passed!` / `Success: no issues found in 32 source files` |
| Backend unit tests (incl. AST domain boundary) | `uv run pytest tests/unit -v` | **PASS** | `17 passed` |
| Alembic migration cycle (real Postgres 16) | `downgrade base -> upgrade head -> downgrade base -> upgrade head` | **PASS** | All 28 tables + composite FKs migrated & rolled back cleanly |
| Backend Postgres integration tests | `uv run pytest tests/integration -v` | **PASS** | `3 passed` (login/logout/rotation/expiry, CSRF/Origin `403`, rate limit `429`, `VIEWER` `403`, secret masking, 2-workspace isolation `404`, DB composite FK rejection). Fixed `.local` email validation in `LoginRequest`. |
| OpenAPI export & TS codegen | `create_app().openapi()` -> `pnpm run gen:api` | **PASS** | All 8 routes + `ErrorEnvelope` exported & compiled |
| Frontend lint / typecheck / test / build | `pnpm run lint && typecheck && test && build` | **PASS** | `eslint` clean, `tsc` clean, `2 passed` Vitest, `dist/` built in `625ms` |
| Full Compose stack build & startup | `docker compose up --build -d` | **PASS** | `postgres` (healthy), `api` (healthy), `worker` (up, idle scaffold), `proxy` (Caddy up on `127.0.0.1:8088`). Added `.dockerignore` and copied `frontend/pnpm-workspace.yaml` into Dockerfile. |
| CLI admin bootstrap | `docker compose exec -T api alembic upgrade head` + `bootstrap-admin` | **PASS** | Created workspace `Default Operations` + `admin@echoproof.local` (`ADMIN`) |
| Live proxy end-to-end HTTP smoke (`127.0.0.1:8088`) | Python `httpx` check against Caddy proxy | **PASS** | `/health/live`, `/health/ready`, CSP/`X-Frame-Options: DENY`/`nosniff`/`Referrer-Policy`, `401` unauth, `HttpOnly`+`SameSite=Lax` login, `/me`, `/integrations`, CSRF `403`, logout, revoked `401` |
| Browser visual check (`127.0.0.1:8088`) | Browser subagent | **NOT RUN** | Chrome `DevToolsActivePort` not found (remote debugging disabled). Enable at `chrome://inspect/#remote-debugging` if you want live browser screenshot checks. |

## Known Limitations & Fixes Applied During Gate

1. **Fixes applied during live verification**:
   - `scripts/bootstrap.ps1`: replaced .NET Core 3-arg `String.Replace` with line-by-line prefix matching for Windows PowerShell 5.1 compatibility.
   - `backend/app/api/schemas.py`: replaced `EmailStr` (which rejected RFC 2606 `.local` TLD like `admin@echoproof.local`) with explicit email format validation permitting `.local` internal domains.
   - `backend/alembic.ini`: added `path_separator = os` to clear Alembic deprecation warning.
   - `frontend/Dockerfile` + root `.dockerignore`: copied `frontend/pnpm-workspace.yaml` so pnpm v11 `allowBuilds.esbuild` applies cleanly inside Docker, and excluded host `node_modules`/`.venv` from build context.
2. **Host port conflict handled cleanly**: host port `8080` was occupied, so local `.env` sets `PUBLIC_PROXY_PORT=8088` and matching `ALLOWED_ORIGINS`. `.env.example` retains default `8080` with override variable documented.
3. **Low host free RAM (~1.42 GB)** with Docker Desktop running; Phase 1 `lab` stack should be memory-tuned (lightweight single-worker Uvicorn services, minimal retention on Prometheus/Loki/Jaeger, optional Grafana in separate profile).
4. **Starlette deprecation warning**: `fastapi.testclient` suggests `httpx2` with `starlette 1.11.2`; non-blocking.
5. **In-process login rate limiter & RLS**: Single-replica rate limiter; tenant isolation enforced via server-derived `workspace_id` + scoped queries + DB composite FKs (RLS not claimed).
