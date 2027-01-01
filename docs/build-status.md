# ECHO-PROOF DIAGNOSIS — Build Status (Frozen Release Candidate `v0.1.0-demo`)

> Updated at every phase gate with **actual** executed commands, pass/fail/not-run outcomes, known limitations, and screenshots/logs. Never fabricate results.

Last updated: `2027-01-01` (**npm Migration, Evidence Desk UI Patch Integration & Audit Validation Complete — see [integration-report.md](integration-report.md)**)

---

## Final Phase Gate Matrix

| Phase | Name | Status | Gate Evidence |
|---|---|---|---|
| **Pre-0** | Workspace inspection, architecture docs, ADR 0001, Phase 0 plan | **DONE** | Committed by user (`1e079b3`) |
| **Phase 0** | Contracts & safe scaffold | **PASS** *(Chrome visual check `NOT RUN`)* | Postgres 16 migration cycle, Compose proxy smoke |
| **Phase 1** | Actual lab & live monitoring integration | **PASS** | 14 containers live; real `payment_outage` → 25 evidence items (`prometheus: 5, loki: 10, jaeger: 10`), 11 trace IDs, clean truth-leak scan |
| **Phase 2** | Pure reasoning core | **PASS** | 29/29 unit & Hypothesis property tests; live Phase 2 drill (`5+UNKNOWN`, 5 echoes collapsed `25→25`, what-if replay `mutated=False`, idempotent test `cost=0.2`) |
| **Phase 3** | Research & RL | **PASS** | Isolated `ml/` env, 5/5 ML tests, toy `3.0` vs `1.2`, held-out `n=600` (`two_step_risk_lookahead` `-3.45` default vs RL `-4.60`), mounted live at `/api/v1/evaluation/runs` |
| **Phase 4** | Evidence Desk workbench UI | **PASS (Build/Unit/Deploy)** · *E2E/Screenshots `NOT RUN`* | All 5 views live on `http://127.0.0.1:8088`, `eslint`/`tsc`/`vitest (3/3)`/`vite build`/Docker proxy build passed |
| **Phase 5** | Hardening & measurement | **PASS** *(Playwright `NOT RUN`)* | Dedicated `echoproof_test` DB, `37/37` backend, `3/3` frontend, `5/5` ML, secret scan `0/131`, scorer `p95=6.298ms`, **full 60s soak (`600/600` `202`, `9.92 rps`, `p95=17.70ms`, `p99=25.49ms`, `max=59.31ms`, `0` dup jobs)** |
| **Phase 6** | Demo release | **PASS** | [runbook.md](runbook.md), [demo.md](demo.md), final [README.md](../README.md), frozen release checklist, clean secret/git check |

---

## Final Release Checklist

- [x] One-way pure-domain dependency enforced by automated AST test (`test_domain_boundary.py`)
- [x] All non-negotiable reasoning invariants tested (deck echo fixture `0.4627249357` vs `0.9785783425`, permutation invariance, DAG cycles, soft `rho`, missing/neutral, ties, compound `SYNTHESIZE`, `UNKNOWN`, budgets)
- [x] Security invariants tested (Argon2id, HttpOnly/SameSite/CSRF/Origin, RBAC, 2-workspace isolation + composite FKs, webhook Bearer auth, SSRF/redirects, redaction, prompt injection, concurrent `SKIP LOCKED` race, `0/131` secret scan)
- [x] Real monitored lab pipeline verified live (Prometheus + Alertmanager + OTel Collector + Jaeger + Loki + FastAPI sandbox + isolated `lab-controller`)
- [x] Real RL training, calibration & baseline comparisons executed with SHA-256 manifests and honest default (`two_step_risk_lookahead`)
- [x] Evidence Desk UI live on `http://127.0.0.1:8088` consuming real APIs across all 5 views
- [x] Operational runbook (`docs/runbook.md`) and 6-minute demo guide (`docs/demo.md`) verified
- [ ] **Optional / `NOT RUN`**: Automated Playwright E2E + responsive screenshots (`1440×900`, `390px`), external Gemini live API call, opt-in RCAEval dataset download.
- [x] **Full `60s` sustained webhook soak** (`600` HTTP deliveries @ `9.92 rps`, `600/600` `202`, `0` dup jobs, `p50=11.88ms`, `p95=17.70ms`, `p99=25.49ms`, `max=59.31ms`).

## Known Limitations & Release Notes (`v0.1.0-demo`)

- Running locally in explicit `DEGRADED_TEMPLATE` / `UNCALIBRATED` live mode until an API key and real-telemetry calibration dataset are approved.
- Host port `8080` was occupied on this laptop; local `.env` uses `PUBLIC_PROXY_PORT=8088` and `POSTGRES_HOST_PORT=15432`.
- Stop `lab` profile when idle (`docker compose -f compose.yaml -f compose.lab.yaml --profile lab stop`) to reclaim RAM.
- Generated large/local artifacts (`artifacts/*`, `.env`, `lab/secrets/*`) stay gitignored.
