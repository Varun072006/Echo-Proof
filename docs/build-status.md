# ECHO-PROOF DIAGNOSIS — Build Status

> Updated at every phase gate with **actual** executed commands, pass/fail/not-run outcomes, known limitations, and screenshots/logs. Never fabricate results.

Last updated: `2026-12-30` (**Phase 2 Acceptance Gate Passed — Ready for Phase 3 Approval**)

---

## Environment Snapshot

| Item | Observed Value | Notes |
|---|---|---|
| OS | Windows 11 Home Single Language 10.0.26300 (64-bit) | PowerShell 5.1 shell |
| Python (project venv) | `3.12.10` via `uv 0.12.7` (`backend/uv.lock`) | Avoid bare `python` (`3.10.11`) |
| Node / pnpm | `v22.21.0` / `11.11.0` (`frontend/pnpm-lock.yaml`) | — |
| Docker / Compose | `29.7.2` / `v5.5.0` | Running (`postgres`, `api`, `worker`, `proxy` + `lab` profile) |
| Local Host Ports | Postgres `127.0.0.1:15432`, Proxy `127.0.0.1:8088`, Lab controller `127.0.0.1:18090` | — |

---

## Phase Gate Checklist

| Phase | Name | Status | Gate Evidence |
|---|---|---|---|
| **Pre-0** | Workspace inspection, architecture docs, ADR 0001, Phase 0 plan | **DONE** | Committed by user (`1e079b3`) |
| **Phase 0** | Contracts & safe scaffold | **PASS** *(Chrome visual check `NOT RUN`)* | Postgres 16 migration cycle, Compose proxy smoke |
| **Phase 1** | Actual lab & live monitoring integration | **PASS** | 14 containers live; real `payment_outage` → Prometheus → Alertmanager → webhook → worker → 25 evidence items (`prometheus: 5, loki: 10, jaeger: 10`, 11 trace IDs); truth-leak scan clean |
| **Phase 2** | Pure reasoning core | **PASS** | 29/29 unit & Hypothesis property tests (deck echo fixture `0.4627249357` vs `0.9785783425`, permutation invariance, DAG cycles, soft `rho`, missing/neutral, divergence, tie/compound/unknown/budget, LLM outage fallback); live Phase 2 drill on real Phase 1 incident (`5+UNKNOWN`, 5 echo copies collapsed `25→25`, what-if replay `mutated=False`, idempotent test `cost=0.2`, `shell_exec` `409`) |
| **Phase 3** | Research & RL | `NOT STARTED` | Awaiting user approval |
| **Phase 4** | Evidence Desk workbench UI | `NOT STARTED` | — |
| **Phase 5** | Hardening & measurement | `NOT STARTED` | — |
| **Phase 6** | Demo release | `NOT STARTED` | — |

---

## Phase 2 Verification Log (Actual Results — 2026-12-30)

| Check | Command / Action | Status | Result |
|---|---|---|---|
| Backend lint & strict mypy | `uv run ruff check .` & `uv run mypy app tests` | **PASS** | `All checks passed!` / `Success: no issues found in 55 source files` |
| Pure domain boundary AST check | `test_domain_boundary.py` | **PASS** | Zero framework/DB/HTTP/LLM imports in `app/domain/` |
| Deck worked echo fixture | `test_deck_worked_echo_fixture_exact_math` | **PASS** | Single `0.4627249357`, naive 5 `0.9785783425`, lineage 5 `0.4627249357` (`<1e-12` drift, computed live) |
| Arrival permutation invariance | Hypothesis 40 permutations (`copy before parent`) | **PASS** | Identical probabilities regardless of arrival order |
| Soft correlation & same exporter | `test_soft_correlation_applied_once_after_exact_collapse_and_same_exporter_independent` | **PASS** | Caught & fixed same-timestamp origin/copy 2-cycle bug in `graph.py`; weight `2/3` (`rho=0.5, n=2`, not `n=3`) |
| DAG cycle, missing/neutral, divergence, gate, LLM outage, registry | `uv run pytest tests/unit -v` | **PASS** | `29 passed in 2.05s` |
| OpenAPI export & frontend build | `25` routes -> `pnpm run gen:api && typecheck && build` | **PASS** | Clean (`dist/` built in `669ms`) |
| Live reasoning drill on real Phase 1 incident | `POST /api/v1/investigations/{run_id}/reason` | **PASS** | 6 active hypotheses (`5+UNKNOWN`), `[DEPENDENCY] payment` led (`18` support, `0` contradict, raw `0.981695`), gate returned `TEST` (`UNCALIBRATED_BELIEF`, `PREPARATORY_TEST_RECOMMENDED`), `DEGRADED_TEMPLATE` flagged |
| Live 5-echo injection test | 5 copies via `POST .../evidence` + re-reason | **PASS** | `independent_groups: 25 -> 25`, `collapsed=5` |
| Live what-if replay | `POST .../replay` excluding origin + 5 echoes | **PASS** | `mutated=False`, `independent_groups=24` |
| Live allowlisted test + idempotency + rejection | `check_provenance_source` (twice) + `shell_exec` | **PASS** | `cost=0.2`, 2nd call `idempotent_replay=True`, `shell_exec` rejected `409` |
| Live Gemini API connectivity | `GeminiAdapter` (no API key configured) | **NOT RUN (Fallback tested)** | External egress disabled by default; outage/missing-key fallback to `DEGRADED_TEMPLATE` unit-tested |

## Known Limitations & Honest Notes

1. **Uncalibrated heuristic factors**: Belief factors `[4, 1.6, 1, 0.6, 0.25]` and `UNKNOWN` prior `0.10` are explicitly uncalibrated heuristics — Phase 3 fits likelihoods and temperature scaling on frozen train/calibration splits.
2. **Gemini API egress**: No API key configured; running cleanly in `DEGRADED_TEMPLATE` mode.
3. **Rule-based claim tagger**: Phase 2 `GeminiAdapter.label_evidence_claims` currently delegates to verified deterministic rules while rejecting hallucinated IDs; LLM-assisted claim tagging can be enabled optionally once API key & prompt-injection evaluation are active.
4. **Integration test DB**: Remember to point `TEST_DATABASE_URL` at a dedicated `echoproof_test` DB when re-running `tests/integration` so live demo incidents remain intact.
5. **Phase 3 needed before calibrated `SELECT`**: Until a validated calibration artifact exists, the gate intentionally blocks `SELECT` with `UNCALIBRATED_BELIEF`.
