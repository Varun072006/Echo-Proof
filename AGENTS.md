# ECHO-PROOF DIAGNOSIS — Repository Agent & Developer Guidelines

> **TECHgium PID TG0921555** · Bannari Amman Institute of Technology  
> Read [ECHO-PROOF_Master_Build_Plan.md](ECHO-PROOF_Master_Build_Plan.md), [docs/architecture.md](docs/architecture.md), [docs/adr/0001-scope.md](docs/adr/0001-scope.md), and [docs/build-status.md](docs/build-status.md) before modifying code.

---

## Core Invariants (Non-Negotiable)

1. **One-way dependency rule**: Pure domain modules under `backend/app/domain/` **never** import `fastapi`, `sqlalchemy`, `psycopg`, `httpx`, LLM SDKs, UI code, or ground-truth stores. Automated import boundary tests enforce this.
2. **Evidence & reasoning integrity**:
   - LLM proposes and labels; deterministic scoring judges; RL investigates (never assigns confidence or truth).
   - Bounded hypotheses: max 10 proposed across initial + 1 regeneration, max 5 active substantive states (incl. compound) + explicit `UNKNOWN`.
   - Exact/derived echo copies contribute zero new likelihood weight; soft correlation discount `1 / (1 + rho * (n - 1))` applied once after exact collapse.
   - Missing evidence never updates negatively; equal factor across hypotheses never changes ranking.
   - Never sum `P(H1) + P(H2)` for joint probability; score explicit mutually exclusive compound states.
   - Ties never `SELECT`. Resolved alerts never prove root cause.
3. **Security & privacy**:
   - Fail closed on missing auth/crypto config (`DEV_INSECURE_LOCALHOST_COOKIES=true` is localhost-dev only).
   - Argon2id password hashes; opaque DB-hashed HttpOnly SameSite cookies; CSRF + `Origin` check on all cookie-authenticated mutations; login rate limiting.
   - Separate machine auth for webhooks (hashed integration-scoped bearer token, constant-time compare, body/rate limits, never in URLs).
   - Server-derived `workspace_id` everywhere; compound foreign keys `(workspace_id, <entity_id>)`; never trust body/query workspace IDs.
   - Retrievable integration credentials encrypted at app layer (versioned Fernet key); verification keys hashed; no secrets in logs, errors, client storage, URLs, or git.
   - No arbitrary LLM shell/HTTP/SQL/PromQL; allowlisted query templates and typed args only; SSRF host/IP allowlist + redirect rejection.
   - Ground-truth store/credentials isolated from worker, API, UI investigator role, telemetry, prompts, and RL observations.
4. **Honesty & verification**:
   - Never fabricate telemetry, benchmarks, dataset scores, RL training, provider connectivity, or green test results.
   - Distinguish `LIVE`, `LAB`, and `REPLAY`; flag `DEGRADED` when running template hypotheses and `UNCALIBRATED` without a validated calibration artifact.
   - Never mark a phase complete unless required checks were actually run and passed; mark unexecuted checks `NOT RUN` with exact reason.
5. **Version control**:
   - Agents must **not** run `git commit` or `git push`. Notify the user with a suggested commit message at each checkpoint.
6. **Scope discipline**:
   - Stay inside the project directory. Ask before privilege escalation, destructive resets, remote deploys, external accounts, or sending real sensitive telemetry to an LLM.
   - Keep Compose services internal/loopback only. Demo faults belong exclusively in the isolated `lab` profile.

---

## Environment & Commands (Windows PowerShell 5.1 / WSL2)

> **Python trap**: Bare `python` on this host resolves to Python `3.10.11`. Always use `uv` pinned to Python `3.12` (`uv run ...` inside `backend/`).

### Backend (`backend/`)
```powershell
cd backend
uv sync --python 3.12
uv run ruff check .
uv run mypy app tests
uv run pytest tests/unit
uv run pytest tests/integration   # requires PostgreSQL (DATABASE_URL)
uv run alembic upgrade head
uv run python -m app.cli bootstrap-admin --email admin@example.local --workspace "Default Workspace"
```

### Frontend (`frontend/`)
```powershell
cd frontend
pnpm install
pnpm run lint
pnpm run typecheck
pnpm run test
pnpm run build
```

### Docker Compose (Default Profile)
```powershell
docker compose config
docker compose up --build -d
docker compose logs -f api worker proxy
docker compose down
```

### Generate Local `.env` (Never Committed)
```powershell
.\scripts\bootstrap.ps1   # Windows PowerShell
# or: bash scripts/bootstrap.sh
```

---

## Module Ownership

| Path | Responsibility |
|---|---|
| `backend/app/domain/` | Pure schemas, invariants, reasoning algorithms (Phase 0 contracts; Phase 2 logic) |
| `backend/app/auth/` | Argon2id hashing, opaque sessions, CSRF/Origin validation, RBAC, rate limiting |
| `backend/app/db/` | SQLAlchemy 2 engine, scoped models, compound FKs, Alembic migrations |
| `backend/app/api/` | Versioned `/api/v1` routes, health probes, error envelope, middleware |
| `backend/app/jobs/` | Transactional inbox + `SKIP LOCKED` job queue (wired in Phase 1) |
| `backend/app/adapters/` | Monitoring, LLM, crypto/secret vault, test executor adapters |
| `backend/app/services/` | Transactional orchestration across DB, auth, and domain |
| `backend/app/worker.py` | Separate async worker process entrypoint (same backend image) |
| `frontend/src/` | Evidence Desk React/TS UI consuming OpenAPI-generated types |
| `lab/` | Isolated sandbox services, loadgen, controller, observability configs (Phase 1) |
| `ml/` | Gymnasium env, calibration, baselines, RL training & evaluation (Phase 3) |
| `docs/` | Architecture, ADRs, threat model, API contracts, runbook, build status |

---

## Phase Gates

- **Phase 0**: Clean fresh Postgres migration, login/logout/rotation/expiry/rate-limit, `VIEWER` blocked `403`, two-workspace isolation, health probes, pure-domain import check, lint/typecheck/build.
- **Phase 1**: Real lab fault fires Prometheus alert -> Alertmanager webhook -> durable inbox/job -> dedup -> live evidence + traces/logs -> worker lease recovery -> SSRF tests.
- **Phase 2**: Divergence, lineage DAG, exact-echo fixture (`0.4627249357` vs `0.9785783425`), permutation invariance, tie/unknown/compound/budget/outage.
- **Phase 3**: Seeded Q-learning, hidden truth isolation, masks/budgets, toy (`3.0` vs `1.2`) + held-out baseline report.
- **Phase 4**: Full Evidence Desk routes, Playwright E2E, SSE reconnect, 1440×900 & 390px screenshots, a11y/keyboard.
- **Phase 5**: Security suite, concurrency/race drills, load test (10 runs / 10 alerts/s 60s), held-out calibration report.
- **Phase 6**: Clean clone smoke, runbooks, HTTPS deploy plan, frozen release, 6-minute demo rehearsal.
