# ECHO-PROOF DIAGNOSIS

> **TECHgium PID TG0921555** · Bannari Amman Institute of Technology  
> Lineage-aware incident root-cause investigation engine with bounded RL-guided diagnostic planning.

**LLM proposes, mathematics judges, RL investigates.**

> **Current Status**: **Phase 0 (Contracts & Safe Scaffold)** in progress — see [docs/build-status.md](docs/build-status.md) for actual verified checks and limitations. Telemetry integration (Phase 1), reasoning core (Phase 2), RL training/evaluation (Phase 3), and full workbench UI (Phase 4) are **not implemented yet**.

---

## Documentation

- [Master Build Plan](ECHO-PROOF_Master_Build_Plan.md)
- [Architecture](docs/architecture.md)
- [ADR 0001 — Scope, Stack & Deviations](docs/adr/0001-scope.md)
- [ADR 0002 — Auth, Sessions & Multi-Tenant Isolation](docs/adr/0002-auth-and-tenancy.md)
- [Threat Model & Security Design](docs/security.md)
- [API v1 Contract](docs/contracts/api-v1.md)
- [Build Status & Test Log](docs/build-status.md)
- [Agent Guidelines](AGENTS.md)

## Prerequisites

- **Python 3.12** managed via [`uv`](https://docs.astral.sh/uv/) (note: avoid bare `python` if it maps to 3.10)
- **Node.js 22+** and **pnpm 11+**
- **PostgreSQL 16** (recommended via Docker Compose; avoid colliding with host port `5432`)
- **Docker Desktop / WSL2** with Compose v2+

## Quick Start (Phase 0)

1. Generate a local `.env` with random secrets (never committed):
   ```powershell
   .\scripts\bootstrap.ps1
   ```
   *(Linux/WSL2: `bash scripts/bootstrap.sh`)*

2. Start the default Compose profile (PostgreSQL, API, Worker, Caddy proxy on `http://127.0.0.1:8080`):
   ```powershell
   docker compose up --build -d
   docker compose exec api alembic upgrade head
   docker compose exec api python -m app.cli bootstrap-admin --email admin@echoproof.local --workspace "Default Operations"
   ```
   *(Password is read from `BOOTSTRAP_ADMIN_PASSWORD` in `.env` or prompted interactively — never hardcoded.)*

3. Stop services:
   ```powershell
   docker compose down
   ```

## Local Development Without Docker Proxy

Backend (`backend/`):
```powershell
cd backend
uv sync --python 3.12
uv run ruff check .
uv run mypy app tests
uv run pytest tests/unit
```

Frontend (`frontend/`):
```powershell
cd frontend
pnpm install
pnpm run lint
pnpm run typecheck
pnpm run test
pnpm run build
```

## Privacy & Provider Configuration

- **External LLM egress is OFF by default** (`LLM_PROVIDER=disabled`, `LLM_ALLOW_EXTERNAL_EGRESS=false`). When disabled, Phase 2+ runs in explicit `DEGRADED` deterministic template mode with `UNCALIBRATED` beliefs.
- Retrievable integration credentials are encrypted at the application layer with versioned Fernet keys (`ENCRYPTION_KEYS`).
- Ground truth / fault-injection controls live strictly in the isolated `lab` profile (Phase 1) with separate credentials and database.
