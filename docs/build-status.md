# ECHO-PROOF DIAGNOSIS — Build Status

> Updated at every phase gate with **actual** executed commands, pass/fail/not-run outcomes, known limitations, and screenshots/logs. Never fabricate results.

Last updated: `2026-12-30` (**Phase 3 Acceptance Gate Passed — Ready for Phase 4 Approval**)

---

## Phase Gate Checklist

| Phase | Name | Status | Gate Evidence |
|---|---|---|---|
| **Pre-0** | Workspace inspection, architecture docs, ADR 0001, Phase 0 plan | **DONE** | Committed by user (`1e079b3`) |
| **Phase 0** | Contracts & safe scaffold | **PASS** *(Chrome visual check `NOT RUN`)* | Postgres 16 migration cycle, Compose proxy smoke |
| **Phase 1** | Actual lab & live monitoring integration | **PASS** | 14 containers live; real `payment_outage` → 25 evidence items (`prometheus: 5, loki: 10, jaeger: 10`), 11 trace IDs, clean truth-leak scan |
| **Phase 2** | Pure reasoning core | **PASS** | 29/29 unit & Hypothesis property tests; live Phase 2 drill (`5+UNKNOWN`, 5 echoes collapsed `25→25`, what-if replay `mutated=False`, idempotent test `cost=0.2`) |
| **Phase 3** | Research & RL | **PASS** | Isolated `ml/` env (`ml/uv.lock`), 5/5 ML tests (truth isolation, masks, seed determinism, toy `3.0` vs `1.2`, calibration), 3-seed Q-learning + held-out `n=600` baseline report (`two_step_risk_lookahead` won `-3.45` vs RL `-4.60` → honestly set as default!), artifacts mounted live to `/api/v1/evaluation/runs` |
| **Phase 4** | Evidence Desk workbench UI | `NOT STARTED` | Awaiting user approval |
| **Phase 5** | Hardening & measurement | `NOT STARTED` | — |
| **Phase 6** | Demo release | `NOT STARTED` | — |

---

## Phase 3 Verification Log (Actual Results — 2026-12-30)

- **Environment**: `ml/.venv` (`numpy 2.6.0`, `scipy 1.18.1`, `gymnasium 1.4.0`, `pytest 8.4.2`, `ruff 0.17.8`).
- **Frozen manifest**: `datasets/manifests/sim-split-v1.json` (`SHA-256: 9b1a728751a8ce9278bc78028e5695d814b89a3f36605523c346f441e5834869`; train seeds `42, 1337, 2026` × `12,000` ep each, calibration `n=400`, held-out test `n=600`, disjoint seed ranges).
- **Policy artifact**: `artifacts/q_policy_v1.json` (`SHA-256: 67232e975d9fbf6bfffab7dc3cb7f6a5278f29492c17fa366af62b8b86727d70`, gitignored).
- **Calibration artifact**: `artifacts/calibration_v1.json` (`SHA-256: aacb501b994c53e96224cec4c45108368a701e0b45d3ec70915c27837dc616b1`, gitignored).
- **Evaluation report**: `artifacts/phase3_report.json` (served live via `GET /api/v1/evaluation/runs`).

### ML Unit Tests (`uv run pytest -v` inside `ml/`)
- **PASS** (`5 passed in 0.66s`):
  - `test_hidden_truth_does_not_leak_into_public_observation`
  - `test_action_mask_and_budget_enforcement`
  - `test_deterministic_training_seed`
  - `test_toy_preparatory_context_beats_greedy_direct_scan`
  - `test_temperature_calibration_and_echo_ablation`

### Toy Preparatory-Source Validation (Synthetic, Horizon 2)
| Policy | Mean Cost | Accuracy | Episodes |
|---|---:|---:|---:|
| `greedy_eig_direct` | `3.0` | `100.0%` | `300` |
| `trained_q_learning` | **`1.2`** | `100.0%` | `300` |

### B3 Echo Ablation (Deck Fixture, Computed Live)
- Single observation `P(H1)`: `0.4627249357`
- B3 naive 5 echoes `P(H1)`: `0.9785783425` (drift `+0.5158534067`)
- Lineage-aware 5 echoes `P(H1)`: `0.4627249357` (**drift `0.0`**)

### Held-Out Baseline Comparison (`n=600`, Synthetic `IncidentRCASimEnv`)
*(Parameters: `C_wrong=10.0`, `C_abstain_unnecessary=6.0`, `C_abstain_justified=1.0`, `deep_full_scan=2.6`, `max_steps=4`, `max_cost=6.0`.)*

| Planner | Mean Utility (95% Bootstrap CI) | Mean Cost | Mean Tests | Coverage | Selective Accuracy | Unknown Abstain |
|---|---:|---:|---:|---:|---:|---:|
| `random` | `-6.3688` (`[-6.5515, -6.1720]`) | `2.6188` | `2.7400` | `31.7%` | `96.8%` | `98.2%` |
| `cheapest` | `-7.8417` (`[-7.9500, -7.7083]`) | `2.3000` | `4.0000` | `0.0%` | `0.0%` | `100.0%` |
| `greedy_eig` | `-4.3473` (`[-4.5755, -4.1161]`) | `3.2007` | `1.9217` | `81.2%` | `94.9%` | `87.3%` |
| `rl_tabular_q` (best seed `1337`) | `-4.5967` (`[-4.8108, -4.3887]`) | `3.5517` | `2.7033` | `85.5%` | `93.4%` | `85.5%` |
| **`two_step_risk_lookahead`** *(default)* | **`-3.4500`** (`[-3.6567, -3.2525]`) | **`2.6000`** | **`1.0000`** | **`90.8%`** | **`92.5%`** | **`83.6%`** |

### Multi-Seed RL Runs (`rl_tabular_q`, 12,000 train ep each)
- Seed `42`: `158` states, utility `-4.9528`, cost `3.9362`, tests `3.2017`, sel acc `93.9%`, cov `85.0%`
- Seed `1337`: `158` states, utility `-4.5967`, cost `3.5517`, tests `2.7033`, sel acc `93.4%`, cov `85.5%`
- Seed `2026`: `158` states, utility `-5.2387`, cost `4.1537`, tests `3.7667`, sel acc `93.8%`, cov `83.2%`

### Held-Out Temperature Calibration (`n=600`, equal-count 10 bins)
- Fitted `T = 1.0065` (on disjoint `n=400` calibration split)
- Raw: `NLL=0.4210`, `Brier=0.1581`, `ECE=0.0257`
- Calibrated: `NLL=0.4214`, `Brier=0.1581`, `ECE=0.0384`

## Honest Scientific Findings & Limitations

1. **RL vs 2-step lookahead**: Exact `two_step_risk_lookahead` outperformed tabular Q-learning (`-3.45` vs `-4.60`) on held-out episodes because the simulator transition table is small enough for exact 2-step risk DP to beat noisy finite-sample Q-estimates. Per spec, **`two_step_risk_lookahead` is set as the recommended default planner**, and tabular Q-learning remains documented as an evaluated experimental mode.
2. **Cost-ratio bug caught honestly**: Initial run with `C_abstain_unnecessary=3.5` and `deep_full_scan=2.8` caused both optimal planners to blindly abstain (`utility -3.27, tests 0.0`). Documented and adjusted to `C_abstain_unnecessary=6.0, deep_full_scan=2.6` (still strictly `C_wrong > C_abstain > C_test`).
3. **Synthetic simulator caveat**: All Phase 3 metrics are on `SYNTHETIC_SIMULATOR` episodes — **NOT** real hardware telemetry or RCAEval replay. Public RCAEval dataset download remains opt-in (requires user approval).
4. **Live backend evaluation API**: `GET /api/v1/evaluation/runs` serves `artifacts/phase3_report.json` mounted read-only into `api`.
