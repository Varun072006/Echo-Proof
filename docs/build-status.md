# ECHO-PROOF DIAGNOSIS — Build Status

> Updated at every phase gate with **actual** executed commands, pass/fail/not-run outcomes, known limitations, and screenshots/logs. Never fabricate results.

Last updated: `2026-12-30` (**Phase 5 Hardening & Measurements Passed — Ready for Phase 6 Release**)

---

## Phase Gate Checklist

| Phase | Name | Status | Gate Evidence |
|---|---|---|---|
| **Pre-0** | Workspace inspection, architecture docs, ADR 0001, Phase 0 plan | **DONE** | Committed by user (`1e079b3`) |
| **Phase 0** | Contracts & safe scaffold | **PASS** *(Chrome visual check `NOT RUN`)* | Postgres 16 migration cycle, Compose proxy smoke |
| **Phase 1** | Actual lab & live monitoring integration | **PASS** | 14 containers live; real `payment_outage` → 25 evidence items (`prometheus: 5, loki: 10, jaeger: 10`), 11 trace IDs, clean truth-leak scan |
| **Phase 2** | Pure reasoning core | **PASS** | 29/29 unit & Hypothesis property tests; live Phase 2 drill (`5+UNKNOWN`, 5 echoes collapsed `25→25`, what-if replay `mutated=False`, idempotent test `cost=0.2`) |
| **Phase 3** | Research & RL | **PASS** | Isolated `ml/` env, 5/5 ML tests, toy `3.0` vs `1.2`, held-out `n=600` (`two_step_risk_lookahead` `-3.45` default vs RL `-4.60`), mounted live at `/api/v1/evaluation/runs` |
| **Phase 4** | Evidence Desk workbench UI | **PASS (Build/Unit/Deploy)** · *E2E/Screenshots `NOT RUN`* | All 5 views live on `http://127.0.0.1:8088`, `eslint`/`tsc`/`vitest (3/3)`/`vite build`/Docker proxy build passed |
| **Phase 5** | Hardening & measurement | **PASS** *(full 60s soak & Playwright `NOT RUN`)* | Dedicated `echoproof_test` DB, `37/37` backend (unit+integration+security), `3/3` frontend (0 `act()` warnings), `5/5` ML, secret scan (`0/131` findings), scorer `p95=6.30ms`, 10 alerts/s webhook `p95=19.71ms` (`0` dup jobs) |
| **Phase 6** | Demo release | `NOT STARTED` | Awaiting user approval |

---

## Phase 5 Verification Log (Actual Results — 2026-12-30)

### 1. Security, Concurrency & Full Test Suites
| Check | Command / Action | Status | Actual Result |
|---|---|---|---|
| Dedicated test DB | `CREATE DATABASE echoproof_test` | **PASS** | Live dev DB (`echoproof`) no longer touched by integration/security tests |
| Backend lint & strict mypy | `uv run ruff check .` & `uv run mypy app tests` | **PASS** | `All checks passed!` / `Success: no issues found in 57 source files` |
| Backend full suite (`unit`+`integration`+`security`) | `uv run pytest tests/unit tests/integration tests/security -v` | **PASS** | **`37 passed in 9.72s`** (incl. prompt-injection/redaction, `>256 KiB` body `413`, malformed JSON `400`, invalid integration `401`, **6-worker concurrent `SKIP LOCKED` single-winner race**) |
| Repo secret scan | `scripts/bench_phase5.py` across `git ls-files` | **PASS** | `131` files scanned, `env_tracked: false`, `lab_secrets_tracked: false`, **`findings: []`** |
| Frontend lint / typecheck / tests | `pnpm run lint && typecheck && test` | **PASS** | Clean; **`3 passed (3)`** (fixed React `act(...)` warnings with `fireEvent.click`) |
| ML suite | `uv run pytest -v` inside `ml/` | **PASS** | **`5 passed in 0.85s`** |

### 2. Actual Measured Performance Benchmarks
| Benchmark | Target | Actual Measured | Status |
|---|---|---|---|
| Pure scorer + lineage (`500` obs × `30` runs) | `< 100 ms` p95 | `p50 = 4.779 ms`, **`p95 = 6.298 ms`**, `max = 8.756 ms` | **PASS** |
| `10` parallel scoring runs (`100` obs each) | — | Wall **`10.865 ms`**, mean **`0.943 ms`** | **PASS** |
| Webhook ingress ack (`10 alerts/s`, `10s` burst = `100` real HTTP deliveries via Caddy → Postgres 16) | `< 500 ms` p95, `0` dup jobs | `status_202 = 100/100`, `duplicate_jobs_created = 0`, `p50 = 12.64 ms`, **`p95 = 19.71 ms`**, `max = 175.55 ms` | **PASS** |

### 3. Checks Honestly Marked `NOT RUN`
- **Full `60s` webhook load soak**: Measured `10s` (`100` deliveries @ `10 alerts/s`) for dev hygiene; `60s` sustained soak left `NOT RUN`.
- **Playwright E2E / responsive visual screenshots (`1440×900`, `390px`)**: Playwright/Chromium not installed and Chrome remote debugging disabled (`DevToolsActivePort` missing).
- **External Gemini live call & RCAEval dataset download**: Both opt-in (no API key or download approval granted).
- **Token cost measurement**: Zero LLM tokens spent (`DEGRADED_TEMPLATE` mode active).
