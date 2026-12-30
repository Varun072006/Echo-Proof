# ECHO-PROOF DIAGNOSIS — Build Status

> Updated at every phase gate with **actual** executed commands, pass/fail/not-run outcomes, known limitations, and screenshots/logs. Never fabricate results.

Last updated: `2026-12-30` (Pre-Phase 0 Inspection & Planning)

---

## Environment Snapshot (Inspected 2026-12-30)

| Item | Observed Value | Notes |
|---|---|---|
| OS | Windows 11 Home Single Language 10.0.26300 (64-bit) | PowerShell 5.1 shell |
| CPU | 13th Gen Intel Core i5-13450HX (16 logical CPUs) | — |
| RAM | 15.71 GB total / **3.27 GB free** at inspection | Memory-tight when running full lab profile + browser + IDE |
| Disk (C:) | 59.1 GB free / 415.62 GB used | Monitor Docker image/volume growth |
| Git | `2.51.1.windows.1` | **No `.git` repo initialized yet** in workspace |
| Python | `py -3.12` -> `3.12.9`; `python3` -> `3.12.10`; `python` -> **`3.10.11`** | Must pin `uv --python 3.12` (do not use bare `python`) |
| `uv` | `0.12.7` | Available for backend env & lockfile |
| Node / npm / pnpm | `v22.21.0` / `10.9.4` / `11.11.0` | Recommend `pnpm` for frontend lockfile |
| Docker / Compose | `29.7.2` / `v5.5.0` | **Daemon STOPPED** (`dockerDesktopLinuxEngine` pipe not found) |
| WSL2 | `docker-desktop` (Stopped), `Ubuntu` (Stopped) | Version 2 |
| Local PostgreSQL | `postgresql-x64-15` **Running**; `postgresql-x64-16` Stopped | Port 5432 likely occupied on host; use loopback `15432` for Compose dev |
| `ruff` / `mypy` / `caddy` | `ruff`: not found; `mypy`: in Anaconda; `caddy`: not found | Pin `ruff`/`mypy` in backend venv; run `caddy` in Compose |

## Source Document Check

| Source | Status |
|---|---|
| `ECHO-PROOF_Master_Build_Plan.md` | **PRESENT** (45,935 bytes, 328 lines) — read in full |
| Original 15-slide PPT & speaker script | **MISSING** — requirements covered via master build plan & prompt |
| `ECHO-PROOF_Antigravity_Build_Prompt.md` | **MISSING** — prompt supplied directly in chat |
| Existing app code / `AGENTS.md` | **NONE** — clean workspace |

---

## Phase Gate Checklist

| Phase | Name | Status | Gate Evidence |
|---|---|---|---|
| **Pre-0** | Workspace inspection, architecture docs, ADR 0001, Phase 0 plan | **IN REVIEW** (awaiting user approval) | Docs created; no code written |
| **Phase 0** | Contracts & safe scaffold (auth, RBAC, CSRF, scoped DB migrations, typed contracts, login UI, Compose, threat model) | `PENDING APPROVAL` | — |
| **Phase 1** | Actual lab & live monitoring integration (sandbox, Prometheus, Alertmanager, Loki/Jaeger/OTel, webhook inbox, worker lease recovery) | `NOT STARTED` | — |
| **Phase 2** | Pure reasoning core (LLM adapter + degraded mode, divergence, lineage DAG, belief scorer, unknown, synthesis, gate, test registry) | `NOT STARTED` | — |
| **Phase 3** | Research & RL (Gymnasium env, datasets/manifests, likelihood fit & calibration, Q-learning, toy + held-out baselines) | `NOT STARTED` | — |
| **Phase 4** | Evidence Desk workbench UI (overview, workbench, lineage graph, audit, lab, evaluation, settings + Playwright E2E) | `NOT STARTED` | — |
| **Phase 5** | Hardening & measurement (security/tenancy/SSRF/injection/race tests, load test, calibration & held-out report) | `NOT STARTED` | — |
| **Phase 6** | Demo release (clean clone smoke, runbooks, HTTPS deploy plan, tag freeze, 6-minute demo rehearsal) | `NOT STARTED` | — |

---

## Test Execution Log

_No application tests executed yet — awaiting Phase 0 plan approval._

## Known Limitations & Open Decisions

1. Docker Desktop daemon is currently stopped; needs to be started for Phase 0 PostgreSQL/Compose verification (or approve temporary use of local PostgreSQL 15 database with isolated credentials).
2. No LLM API key configured; Phase 0–2 default cleanly to `DEGRADED` deterministic template mode unless user approves and configures a provider key in `.env`.
3. Only ~3.27 GB RAM free at inspection; close heavy background apps before running full `lab` Compose profile in Phase 1.
4. Git repository not initialized yet; user manages all `git init`/`git commit` actions (agent notifies with suggested commit messages).
