# ECHO-PROOF DIAGNOSIS — 6-Minute Demo Script

> **TECHgium PID TG0921555** · Pre-warm `postgres`, `api`, `worker`, `proxy`, and `lab` profile beforehand; keep `artifacts/phase3_report.json` generated via `ml/train.py`.

## Pre-Demo Checklist
1. Confirm `http://127.0.0.1:8088` loads and you can sign in with your `.env` admin credentials.
2. Confirm `Settings` shows `Lab Prometheus`, `Lab Loki`, and `Lab Jaeger` as `HEALTHY` (click **Verify** if needed).
3. Keep a PowerShell terminal ready with `LAB_CONTROLLER_TOKEN` loaded (do **not** display the token on screen).

---

## Demo Walkthrough (6 Minutes)

### `0:00–1:00` — Live Fault → Real Alert → Provenance
- Launch a blind randomized fault via `lab-controller` (`POST http://127.0.0.1:18090/runs` with `{ "ttl_seconds": 120 }` and `X-Lab-Controller-Token`). Show the response returns **`truth_hidden: true`** — zero fault labels enter telemetry or UI.
- Open **Overview** → wait ~20–30s → real Prometheus rule fires → Alertmanager posts authenticated Bearer webhook → `SKIP LOCKED` worker collects real metrics (Prometheus), logs (Loki), and traces (Jaeger).
- Highlight **Alert Deliveries vs Unique Evidence Rows**.

### `1:00–2:15` — Echo Proof (Exact Duplicate Collapse vs B3 Naive)
- Open **Workbench → Lineage DAG** and **Evidence** ledger.
- Click any evidence item to open the **Redacted Evidence Drawer** (provider, query ref, trace/span ID, canonical hash, provenance reason).
- Point to the **Evaluation** tab's B3 echo ablation card (computed live, not hardcoded):
  - Single observation: `P(H1) = 0.4627`
  - B3 naive 5 copies: `P(H1) = 0.9786` (**drift `+0.5159`**)
  - Lineage-aware 5 copies: `P(H1) = 0.4627` (**drift `0.0000`**)
- Show the live Phase 2 result: injecting 5 exact copies of real evidence kept `independent_groups` unchanged (`25 → 25`, `collapsed=5`).

### `2:15–3:30` — RL vs 2-Step Lookahead (Honest Scientific Comparison)
- Open **Evaluation** tab showing **real persisted `artifacts/phase3_report.json`** (`SYNTHETIC_SIMULATOR` clearly badged!).
- Show Toy Preparatory-Context check: Greedy EIG cost **`3.0`** vs Q-learning cost **`1.2`** (both 100% accuracy).
- Show Held-Out Comparison (`n=600`, frozen `sim-split-v1.json`):
  - `two_step_risk_lookahead`: **`-3.45`** utility, `2.60` cost, `1.00` tests, `90.8%` coverage *(recommended default!)*
  - `rl_tabular_q`: `-4.60` utility, `3.55` cost, `2.70` tests, `85.5%` coverage
  - `greedy_eig`: `-4.35` utility, `3.20` cost, `1.92` tests, `81.2%` coverage
- Explicitly state why we default to `two_step_risk_lookahead`: **we never hide when a simpler exact planner beats RL.**

### `3:30–4:30` — Diverse Hypotheses, `UNKNOWN`, and Non-Mutating What-If Replay
- Return to **Workbench**. Show the 5 bounded substantive hypotheses spanning forced causal classes (`DEPENDENCY`, `RESOURCE`, `CODE_CONFIG`, `NETWORK`, `EXTERNAL`) plus explicit **`UNKNOWN`**.
- Point out support/contradict/neutral/missing counts (`+18 sup / 0 con` for `payment` dependency vs contradiction on `checkout` DB pool).
- Check **Skip** on 1–2 evidence rows → click **Replay** → show **`mutated=false`** violet overlay comparing before/after probabilities without altering audit history.

### `4:30–5:30` — Honest Gate Refusal & Allowlisted Read-Only Test Execution
- Show the **Decision Gate** card returning **`TEST`** with explicit reason codes (`UNCALIBRATED_BELIEF`, `PREPARATORY_TEST_RECOMMENDED`) and honest **`DEGRADED_TEMPLATE` / `UNCALIBRATED`** badges — zero fabricated confidence!
- Execute `check_provenance_source` (`0.2` units) with confirmation dialog → budget counter updates atomically. Mention arbitrary shell/SQL/PromQL actions are rejected (`409`).

### `5:30–6:00` — Audit Export & Controller-Only Truth Reveal
- Open **Audit** tab → show monotonic SSE timeline (`ALERT_INGESTED → EVIDENCE_COLLECTED → TEST/DECISION`), click **Export scoped JSON**.
- Reset the fault (`POST /runs/<run_id>/reset`) and call `GET /runs/<run_id>/truth` as `LAB_CONTROLLER` to reveal the true root cause (`dependency:payment_5xx`) *after* investigation completes.

---

## Likely Reviewer Questions (Honest Answers)
- **"Why does RL not beat 2-step lookahead?"** In a small finite-horizon action catalog, exact 2-step risk DP has zero estimation noise and beats sample-limited tabular Q-learning; RL shines more clearly in larger state/action spaces (future Maskable PPO work) while still beating `greedy_eig` on preparatory-context toy cost (`1.2` vs `3.0`).
- **"How do you prevent echo loops?"** Exact/derived copies collapse to a single canonical root observation before scoring (proven `0.0` drift); soft correlation uses `1/(1+rho*(n-1))` applied once post-collapse.
- **"Is the LLM making up confidence?"** Never. The LLM (or `DEGRADED_TEMPLATE`) only proposes hypotheses and tags evidence IDs; deterministic math scores beliefs, and uncalibrated heuristic factors are explicitly flagged `UNCALIBRATED`.
- **"What about offline/no-API-key fallback?"** Runs 100% locally in explicit `DEGRADED_TEMPLATE` mode using real Prometheus/Loki/Jaeger telemetry and the exact same deterministic scorer.
