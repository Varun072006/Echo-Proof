# ECHO-PROOF DIAGNOSIS — Build Status

> Updated at every phase gate with **actual** executed commands, pass/fail/not-run outcomes, known limitations, and screenshots/logs. Never fabricate results.

Last updated: `2026-12-30` (**Phase 4 Built & Deployed Live on `http://127.0.0.1:8088`** — Playwright/Chrome visual screenshots `NOT RUN`)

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
| **Phase 5** | Hardening & measurement | `NOT STARTED` | Awaiting user approval |
| **Phase 6** | Demo release | `NOT STARTED` | — |

---

## Phase 4 Verification Log (Actual Results — 2026-12-30)

| Check | Command / Action | Status | Result |
|---|---|---|---|
| Evidence Desk routes implemented | `frontend/src/features/{OverviewView,WorkbenchView,LineageGraphView,AuditTimelineView,EvaluationView,SettingsView,DashboardShell,LoginView}.tsx` | **PASS** | All priority views consuming real `/api/v1` endpoints (zero fake incidents or charts) |
| Frontend lint & typecheck | `pnpm run lint` & `pnpm run typecheck` | **PASS** | Clean (`0` errors, `0` warnings) |
| Frontend unit tests | `pnpm run test` (`Vitest 2.1.9`) | **PASS** | `3 passed (3)` (`401` login gate, `VIEWER` disabled Settings mutation, Evaluation honest `not_run` state) |
| Production build | `pnpm run build` (`vite 6.4.6`) | **PASS** | `dist/` built in `781ms` (`229.53 kB` JS / `19.10 kB` CSS) |
| Docker proxy deploy | `docker compose up --build -d proxy` | **PASS** | `echoproof-proxy-1` serving live Evidence Desk SPA at `http://127.0.0.1:8088` |
| Playwright E2E + 1440×900 & 390px screenshots | — | **NOT RUN** | Playwright/Chromium not installed yet (large download over slow link); Chrome remote debugging disabled (`DevToolsActivePort` missing). Enable Chrome debugging or approve `playwright` install for automated visual/E2E checks. |

## Known Limitations & Honest Notes

1. **Test `act(...)` warning**: `tests/App.test.tsx` logs React `act(...)` warnings on tab click (non-failing; can wrap clicks in `userEvent`/`fireEvent` + `act` in Phase 5 cleanup).
2. **Lineage Graph**: Implemented as crisp dependency-free interactive SVG with pan/zoom/fit (`50%–200%`), keyboard-focusable clickable nodes opening the redacted Evidence Drawer, and accessible HTML edge-table parity (`<details>`).
3. **Audit SSE stream**: Uses native `EventSource` against `/api/v1/investigations/{run_id}/events` with automatic polling fallback every `5s` on disconnect, plus scoped JSON export download.
