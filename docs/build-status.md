# ECHO-PROOF DIAGNOSIS — Build Status

> Updated at every phase gate with **actual** executed commands, pass/fail/not-run outcomes, known limitations, and screenshots/logs. Never fabricate results.

Last updated: `2026-12-30` (Phase 0 Scaffold Complete — Pending Live Postgres & Browser Gate Checks)

---

## Environment Snapshot (Inspected 2026-12-30)

| Item | Observed Value | Notes |
|---|---|---|
| OS | Windows 11 Home Single Language 10.0.26300 (64-bit) | PowerShell 5.1 shell |
| CPU | 13th Gen Intel Core i5-13450HX (16 logical CPUs) | — |
| RAM | 15.71 GB total / **3.27 GB free** at inspection | Memory-tight when running full lab profile + browser + IDE |
| Disk (C:) | 59.1 GB free / 415.62 GB used | Monitor Docker image/volume growth |
| Git | `2.51.1.windows.1` | Initialized by user (`main` @ `1e079b3`) |
| Python (project venv) | `3.12.10` via `uv 0.12.7` (`backend/uv.lock`) | Avoid bare `python` (`3.10.11`) |
| Node / npm / pnpm | `v22.21.0` / `10.9.4` / `11.11.0` (`frontend/pnpm-lock.yaml`) | `esbuild` approved in `frontend/pnpm-workspace.yaml` |
| Docker / Compose | `29.7.2` / `v5.5.0` | **Daemon STOPPED** (`dockerDesktopLinuxEngine` pipe not found) |
| Local PostgreSQL | `postgresql-x64-15` **Running**; `postgresql-x64-16` Stopped | Port `5432` occupied on host; Compose maps `127.0.0.1:15432` |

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
| **Phase 0** | Contracts & safe scaffold | **PARTIAL — BLOCKED ON POSTGRES** | All static/unit/build checks passed; DB migration, integration tests, Compose up, and browser smoke `NOT RUN` (Docker daemon stopped) |
| **Phase 1** | Actual lab & live monitoring integration | `NOT STARTED` | — |
| **Phase 2** | Pure reasoning core | `NOT STARTED` | — |
| **Phase 3** | Research & RL | `NOT STARTED` | — |
| **Phase 4** | Evidence Desk workbench UI | `NOT STARTED` | — |
| **Phase 5** | Hardening & measurement | `NOT STARTED` | — |
| **Phase 6** | Demo release | `NOT STARTED` | — |

---

## Phase 0 Verification Log (Actual Results — 2026-12-30)

| Check | Command | Status | Result |
|---|---|---|---|
| Compose YAML syntax | `docker compose --env-file .env.example config --quiet` & `-f compose.lab.yaml` | **PASS** | Both `compose.yaml` and `compose.lab.yaml` syntax OK |
| Bootstrap script parse | PowerShell `Language.Parser::ParseFile` on `scripts/bootstrap.ps1` | **PASS** | Syntax OK (not executed yet to avoid writing `.env` before DB choice) |
| Backend lint | `uv run ruff check .` | **PASS** | `All checks passed!` |
| Backend strict typecheck | `uv run mypy app tests` | **PASS** | `Success: no issues found in 32 source files` |
| Backend unit tests (incl. domain boundary) | `uv run pytest tests/unit -v` | **PASS** | `17 passed, 1 warning in 0.96s` (`test_domain_boundary.py`, `test_contracts.py`, `test_config.py`, `test_security_primitives.py`, `test_api_unit.py`) |
| OpenAPI export | `create_app(...).openapi()` -> `frontend/src/api/openapi.json` | **PASS** | All 8 Phase 0 routes + `ErrorEnvelope` exported |
| Frontend TS typegen | `pnpm run gen:api` | **PASS** | `src/api/openapi.json → src/api/schema.d.ts [46.8ms]` |
| Frontend lint | `pnpm run lint` | **PASS** | Clean (0 errors, 0 warnings) |
| Frontend typecheck | `pnpm run typecheck` | **PASS** | Clean (`tsc --noEmit`) |
| Frontend unit tests | `pnpm run test` | **PASS** | `2 passed (2)` (`tests/App.test.tsx`) |
| Frontend production build | `pnpm run build` | **PASS** | `dist/` built in `625ms` (`196.23 kB` JS / `14.02 kB` CSS) |
| Backend DB integration tests | `uv run pytest tests/integration -v` | **NOT RUN (SKIPPED)** | 3 skipped — `DATABASE_URL/TEST_DATABASE_URL not set` (Docker daemon stopped) |
| Clean fresh Alembic migration | `alembic upgrade head / downgrade base / upgrade head` | **NOT RUN** | Blocked on live PostgreSQL instance (Docker daemon stopped) |
| Docker Compose runtime (`up --build`) | `docker compose up --build -d` | **NOT RUN** | Blocked — Docker Desktop Linux engine is stopped |
| Live browser login/logout verification | Browser subagent / manual check | **NOT RUN** | Blocked — API + PostgreSQL stack not started yet |

## Known Limitations & Warnings

1. **Starlette deprecation warning**: `fastapi.testclient` logs a deprecation warning recommending `httpx2` with `starlette 1.11.2`; non-blocking for Phase 0.
2. **pnpm deprecated devDependency notices**: `eslint 9.39.5` and `@testing-library/jest-dom 6.10.0` logged npm deprecation warnings during install; revisit upgrades if needed in Phase 4.
3. **In-process login rate limiter**: Phase 0 uses a thread-safe in-process sliding-window limiter (single API replica); multi-replica rate limiting will be addressed in Phase 5.
4. **PostgreSQL RLS**: Intentionally **not** claimed yet. Isolation currently relies on server-derived `workspace_id`, scoped queries, and DB-level composite foreign keys `(workspace_id, <entity_id>)`.
5. **No `.env` generated yet**: Run `.\scripts\bootstrap.ps1` once PostgreSQL target is chosen.
6. **Phase 0 gate cannot be closed** until live PostgreSQL migration + integration tests (`tests/integration/test_postgres_phase0.py`) and Compose/browser login smoke are actually executed and pass.
