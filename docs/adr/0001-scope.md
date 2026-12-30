# ADR 0001 — Scope, Stack, Priority Split, and Deviations

- **Status**: Proposed (awaiting user approval before Phase 0 code changes)
- **Date**: 2026-12-30
- **Project**: ECHO-PROOF DIAGNOSIS (TECHgium PID TG0921555)

## Context

We are building a reproducible, security-hardened, evidence-grounded incident RCA prototype over a four-week initial scope, targeting a local laptop / WSL2 Docker development environment with one authorized deployment target and an isolated local lab only.

### Source Documents Reviewed
- **Present**: [ECHO-PROOF_Master_Build_Plan.md](file:///c:/Users/varun/Downloads/Echo-Proof/ECHO-PROOF_Master_Build_Plan.md) (used as the primary implementation contract).
- **Not present in workspace**: Original 15-slide shortlisted PPT deck, speaker script, and standalone `ECHO-PROOF_Antigravity_Build_Prompt.md`. All challenge requirements from the user prompt and the master build plan's source-review section are preserved.

## Decisions

### 1. Priority Split (P0 / P1 / P2)
- **P0 (required)**: Durable authenticated webhook inbox + job queue, real monitored sandbox (`lab` profile), read-only telemetry retrieval + evidence lineage DAG, bounded diverse hypotheses + `UNKNOWN`, deterministic scoring + 4-outcome gate, read-only test registry, offline replay, baseline evaluations, Evidence Desk workbench UI, auditable runs, and security controls.
- **P1 (differentiator)**: Genuinely trained and benchmarked RL policy (tabular Q-learning / linear Q), greedy EIG & 2-step risk-lookahead comparison, held-out calibration artifacts, explicit joint causal state synthesis, echo injection controls, evidence contribution what-if replay, and 6-minute reproducible demo.
- **P2 (deferred — out of scope for initial build)**: Kubernetes / Chaos Mesh, Online Boutique expansion, organization SSO, remote distributed workers, additional monitoring providers, learned dependency models, Maskable PPO (only considered if tabular/linear Q baseline is validated and state space justifies it), multi-domain adapters.
- **Explicit non-goals**: Production auto-remediation, arbitrary LLM-generated shell/SQL/PromQL/HTTP tools, broad plugin marketplace, huge RAG/vector DB, LLM fine-tuning/RLHF, public internet hosting without authorization.

### 2. Core Technical Stack & Avoiding Unnecessary Infrastructure
- **Modular monolith + separate worker process** sharing one backend image (`backend/`).
- **PostgreSQL** serves as both relational persistence and durable job queue (`FOR UPDATE SKIP LOCKED` + leases + retry/DLQ). Redis is intentionally omitted to avoid extra moving parts.
- **Python 3.12** managed via `uv` (`uv.lock`), FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, psycopg v3, httpx, NumPy, SciPy, scikit-learn, NetworkX, Gymnasium.
- **React + TypeScript + Vite**, Tailwind CSS, Radix primitives, TanStack Query, React Flow, ECharts, managed via `pnpm` (or `npm`, locked to one package manager — defaulting to `pnpm` v11.11.0 installed locally).
- **Caddy** reverse proxy in Compose for same-origin UI/API routing and HTTPS termination in deployed mode.
- **LLM Adapter**: Gemini structured-output adapter (via current documented SDK, opt-in) + optional OpenAI-compatible local adapter. Default when unconfigured is deterministic template mode explicitly labeled `DEGRADED` — no fabricated AI output.
- **RL Policy**: Seeded finite-horizon tabular Q-learning (or linear Q if discretized state grows too large) evaluated against random, cheap, greedy EIG, and 2-step risk lookahead. If RL underperforms at matched risk/coverage, default remains 2-step risk lookahead and report honestly.

### 3. Local Environment Findings & Deviations
Captured on 2026-12-30 during initial workspace inspection:
1. **OS / Shell**: Windows 11 Home Single Language (64-bit), PowerShell 5.1, WSL2 distros (`docker-desktop`, `Ubuntu`) currently **Stopped**.
2. **Python version hazard**: Bare `python` on PATH resolves to **Python 3.10.11**, whereas `py -3.12` resolves to **Python 3.12.9** and `python3` to 3.12.10. **Decision**: Pin `requires-python = ">=3.11,<3.13"` and explicitly create virtualenvs with `uv --python 3.12`.
3. **RAM constraint**: 15.71 GB total RAM with **~3.27 GB free** at inspection time. **Decision**: Keep default Compose profile minimal (proxy, api, worker, postgres) and isolate full observability stack (Prometheus, Alertmanager, OTel, Loki, Jaeger, lab services) behind the `lab` profile. Start optional Grafana only on explicit opt-in profile.
4. **Port 5432 collision**: Native Windows service `postgresql-x64-15` is **Running** (`StartType: Automatic`), and `postgresql-x64-16` is Stopped. **Decision**: Never bind Docker platform Postgres to host port 5432; keep internal to Compose network and map loopback port `127.0.0.1:15432:5432` only when host dev tooling needs it (and `127.0.0.1:15433:5432` for `lab-postgres` if exposed).
5. **Docker daemon stopped**: Docker CLI `29.7.2` and Compose `v5.5.0` are installed, but the Docker Desktop Linux engine is not running yet. Phase 0 Compose integration tests require starting Docker Desktop (or WSL2 Docker) or explicitly marking Compose checks `NOT RUN` until started.
6. **Version control**: No `.git` directory exists yet. Per user instruction, the agent will **not** run `git commit` and will notify the user with suggested commit messages at each checkpoint.
7. **Tools to install in project venv**: `ruff` is not globally installed; `mypy` exists only under `anaconda3`. Both will be pinned as dev dependencies inside `backend/pyproject.toml` via `uv`.

### 4. Challenge Preservation Notes (from Master Build Plan)
- Preserve 4-axis distinctness weights `[0.35, 0.15, 0.20, 0.30]` and `D >= 0.40` threshold as configurable starting hypotheses.
- Preserve deck worked fixture (`[0.225, 0.225, 0.225, 0.225, 0.1]` and factors `[4, 1.6, 1.6, 1, 1]`) as an automated unit test computed live, never hardcoded.
- Replace naive probability addition (`49% + 50%`) with explicitly scored compound causal states (`SYNTHESIZE`).
- Separate `UNKNOWN` (unlisted/background residual) from insufficient evidence (`ABSTAIN`).
- Treat all slide 11 metrics (ECE <= 0.08, selective >= 90% @ >= 70% coverage, etc.) strictly as **targets**, not achieved results.

### 5. Assumptions Recorded
- Four-week initial development horizon.
- Local laptop / WSL2 development environment; no cloud deployment without explicit approval.
- Single authorized deployment target; local isolated lab only for fault injection.
- No production credentials, real PII, or external accounts connected without explicit approval.
- No external LLM egress enabled by default until user provides/approves key and privacy setting.

## Consequences
- Clean separation of concerns enables fast unit/property testing of pure reasoning logic independent of Docker/DB/LLM.
- Lower memory footprint on a 16 GB Windows laptop when running only default profile vs full `lab` profile.
- Strict fail-closed security posture from Phase 0 avoids costly retroactive refactoring.
