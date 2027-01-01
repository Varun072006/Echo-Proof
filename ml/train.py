"""Reproducible Phase 3 training & held-out evaluation script (multi-seed, zero fabrication).

Outputs:
  datasets/manifests/sim-split-v1.json
  artifacts/q_policy_v1.json
  artifacts/calibration_v1.json
  artifacts/phase3_report.json
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from baselines import (
    cheapest_policy,
    echo_drift_ablation,
    greedy_eig_policy,
    random_policy,
    two_step_risk_lookahead_policy,
)
from calibrate import bootstrap_ci, fit_temperature, summarize_calibration
from env import NUM_CLASSES, IncidentRCASimEnv, PreparatoryContextToyEnv
from policy import TabularQLearner

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "datasets" / "manifests" / "sim-split-v1.json"
POLICY_PATH = ROOT / "artifacts" / "q_policy_v1.json"
CAL_PATH = ROOT / "artifacts" / "calibration_v1.json"
REPORT_PATH = ROOT / "artifacts" / "phase3_report.json"

SEEDS = (42, 1337, 2026)


def _eval_toy(episodes: int = 300, seed: int = 9999) -> dict[str, Any]:
    env = PreparatoryContextToyEnv(horizon=2)
    learner = TabularQLearner(n_actions=5, alpha=0.25, gamma=1.0, seed=42)
    learner.train_toy(env, episodes=5000)

    def _run(mode: str) -> dict[str, float]:
        rng = np.random.default_rng(seed)
        costs, accs = [], []
        for _ in range(episodes):
            ep_seed = int(rng.integers(0, 2**31 - 1))
            _, info = env.reset(seed=ep_seed)
            done = False
            while not done:
                mask = info["action_mask"]
                if mode == "greedy_direct":
                    # Greedy 1-step EIG picks full_scan (cost 3.0) since validate_context EIG=0
                    a = 3 if mask[3] else 4
                else:
                    a = learner.select_action(env.discrete_state(), mask, epsilon=0.0)
                _, _, term, trunc, info = env.step(a)
                done = term or trunc
            costs.append(float(info["total_cost"]))
            accs.append(1.0 if info["correct"] else 0.0)
        return {
            "mean_cost": round(float(np.mean(costs)), 4),
            "accuracy": round(float(np.mean(accs)), 4),
            "episodes": episodes,
        }

    return {
        "description": "Synthetic preparatory-source toy (horizon=2; NOT real telemetry)",
        "greedy_eig_direct": _run("greedy_direct"),
        "trained_q_learning": _run("q"),
    }


def _eval_policy_on_seeds(
    name: str,
    test_seeds: list[int],
    *,
    learner: TabularQLearner | None = None,
) -> dict[str, Any]:
    env = IncidentRCASimEnv(max_steps=4, max_cost=6.0, unknown_prob=0.12)
    rng = np.random.default_rng(777)

    utilities: list[float] = []
    costs: list[float] = []
    tests: list[float] = []
    select_correct: list[float] = []
    unknown_total = 0
    unknown_abstained = 0
    logits_all: list[np.ndarray] = []
    labels_all: list[int] = []

    for s in test_seeds:
        _, info = env.reset(seed=s)
        total_r = 0.0
        done = False
        while not done:
            mask = info["action_mask"]
            if name == "random":
                a = random_policy(mask, rng)
            elif name == "cheapest":
                a = cheapest_policy(mask)
            elif name == "greedy_eig":
                a = greedy_eig_policy(env, mask)
            elif name == "two_step_risk_lookahead":
                a = two_step_risk_lookahead_policy(env, mask)
            elif name == "rl_tabular_q" and learner is not None:
                a = learner.select_action(env.discrete_state(), mask, epsilon=0.0)
            else:
                a = 7
            _, r, term, trunc, info = env.step(a)
            total_r += r
            done = term or trunc

        utilities.append(total_r)
        costs.append(float(info["total_cost"]))
        tests.append(float(info["tests_used"]))
        logits_all.append(np.array(info["log_belief"], dtype=np.float64))
        labels_all.append(int(info["true_class"]))
        if info["true_class"] == (NUM_CLASSES - 1):
            unknown_total += 1
            if info["outcome"] == "ABSTAIN":
                unknown_abstained += 1
        if info["outcome"] == "SELECT":
            select_correct.append(1.0 if info["correct"] else 0.0)

    coverage = len(select_correct) / max(1, len(test_seeds))
    sel_acc = float(np.mean(select_correct)) if select_correct else 0.0
    unk_abst = unknown_abstained / max(1, unknown_total)

    return {
        "name": name,
        "utility": bootstrap_ci(utilities),
        "mean_cost": round(float(np.mean(costs)), 4),
        "mean_tests": round(float(np.mean(tests)), 4),
        "selective_coverage": round(coverage, 4),
        "selective_accuracy": round(sel_acc, 4),
        "unknown_abstention_rate": round(unk_abst, 4),
        "_logits": logits_all,
        "_labels": labels_all,
    }


def main() -> None:
    # Frozen disjoint split manifests (base episode seeds split before any augmentation).
    cal_seeds = list(range(50_000, 50_400))
    val_seeds = list(range(70_000, 70_400))
    test_seeds = list(range(90_000, 90_600))
    manifest: dict[str, Any] = {
        "schema_version": "1.1.0",
        "dataset_id": "echoproof-sim-v1",
        "source": "IncidentRCASimEnv synthetic simulator (NOT hardware telemetry)",
        "license": "internal-synthetic",
        "train_episodes_per_seed": 12000,
        "train_seeds": list(SEEDS),
        "calibration_seed_range": [cal_seeds[0], cal_seeds[-1]],
        "calibration_count": len(cal_seeds),
        "validation_seed_range": [val_seeds[0], val_seeds[-1]],
        "validation_count": len(val_seeds),
        "test_seed_range": [test_seeds[0], test_seeds[-1]],
        "test_count": len(test_seeds),
        "created_at": datetime.now(UTC).isoformat(),
    }
    manifest_raw = json.dumps(manifest, sort_keys=True)
    manifest_hash = hashlib.sha256(manifest_raw.encode("utf-8")).hexdigest()
    manifest["manifest_sha256"] = manifest_hash
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    # 1. Toy preparatory-context validation
    toy_res = _eval_toy()

    # 2. Multi-seed RL training — select best seed strictly on VALIDATION split (never test_seeds!)
    env = IncidentRCASimEnv(max_steps=4, max_cost=6.0, unknown_prob=0.12)
    seed_results: list[dict[str, Any]] = []
    best_learner: TabularQLearner | None = None
    best_seed: int | None = None
    best_util = -1e9
    for seed in SEEDS:
        learner = TabularQLearner(n_actions=8, alpha=0.18, gamma=1.0, seed=seed)
        learner.train_rca(env, episodes=12000)
        val_res = _eval_policy_on_seeds("rl_tabular_q", val_seeds, learner=learner)
        seed_results.append(
            {
                "seed": seed,
                "split": "validation",
                "states_learned": len(learner.q_table),
                "mean_utility": val_res["utility"]["mean"],
                "mean_cost": val_res["mean_cost"],
                "mean_tests": val_res["mean_tests"],
                "selective_accuracy": val_res["selective_accuracy"],
                "selective_coverage": val_res["selective_coverage"],
            }
        )
        if val_res["utility"]["mean"] > best_util:
            best_util = val_res["utility"]["mean"]
            best_learner = learner
            best_seed = seed

    assert best_learner is not None
    policy_sha = best_learner.save(POLICY_PATH)

    # 3. Evaluate all baselines on IDENTICAL held-out test split
    baselines_raw = {
        "random": _eval_policy_on_seeds("random", test_seeds),
        "cheapest": _eval_policy_on_seeds("cheapest", test_seeds),
        "greedy_eig": _eval_policy_on_seeds("greedy_eig", test_seeds),
        "two_step_risk_lookahead": _eval_policy_on_seeds("two_step_risk_lookahead", test_seeds),
        "rl_tabular_q": _eval_policy_on_seeds("rl_tabular_q", test_seeds, learner=best_learner),
    }

    # 4. Fit temperature calibration strictly on CALIBRATION split (using 2-step lookahead logits)
    cal_eval = _eval_policy_on_seeds("two_step_risk_lookahead", cal_seeds)
    temperature = fit_temperature(cal_eval["_logits"], cal_eval["_labels"])
    cal_artifact = {
        "version": "sim-temp-v1",
        "split_id": "sim-split-v1:calibration",
        "regime": "SYNTHETIC_SIMULATOR",
        "temperature": round(temperature, 6),
        "manifest_sha256": manifest_hash,
        "test_metrics": summarize_calibration(
            baselines_raw["two_step_risk_lookahead"]["_logits"],
            baselines_raw["two_step_risk_lookahead"]["_labels"],
            temperature=temperature,
        ),
        "created_at": datetime.now(UTC).isoformat(),
    }
    cal_sha = hashlib.sha256(json.dumps(cal_artifact, sort_keys=True).encode("utf-8")).hexdigest()
    cal_artifact["artifact_sha256"] = cal_sha
    CAL_PATH.parent.mkdir(parents=True, exist_ok=True)
    CAL_PATH.write_text(json.dumps(cal_artifact, indent=2), encoding="utf-8")

    # Strip internal raw logit arrays before writing summary report
    baselines_clean = {
        k: {mk: mv for mk, mv in v.items() if not mk.startswith("_")}
        for k, v in baselines_raw.items()
    }

    rl_util = baselines_clean["rl_tabular_q"]["utility"]["mean"]
    la_util = baselines_clean["two_step_risk_lookahead"]["utility"]["mean"]
    recommended_default = (
        "rl_tabular_q" if rl_util > la_util else "two_step_risk_lookahead"
    )

    cal_summary = cal_artifact["test_metrics"]
    cal_improved_ece = (
        cal_summary["calibrated"]["ece_equal_count_10"]
        < cal_summary["raw"]["ece_equal_count_10"]
    )
    report = {
        "schema_version": "1.1.0",
        "execution_mode": "SYNTHETIC_SIMULATOR",
        "manifest_sha256": manifest_hash,
        "policy_sha256": policy_sha,
        "selected_rl_seed_on_validation": best_seed,
        "calibration_sha256": cal_sha,
        "calibration_improved_ece": cal_improved_ece,
        "recommended_default_planner": recommended_default,
        "honest_conclusion": (
            "RL outperformed 2-step risk lookahead on frozen held-out test utility."
            if recommended_default == "rl_tabular_q"
            else (
                "2-step risk lookahead matched or outperformed tabular Q-learning on "
                "frozen held-out test utility (seed selected on separate validation split); "
                "defaulting to two_step_risk_lookahead with RL retained as an evaluated "
                "experimental mode."
            )
        ),
        "toy_validation": toy_res,
        "b3_echo_ablation": echo_drift_ablation(),
        "rl_seed_runs": seed_results,
        "baselines_held_out": baselines_clean,
        "calibration": cal_summary,
        "generated_at": datetime.now(UTC).isoformat(),
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
