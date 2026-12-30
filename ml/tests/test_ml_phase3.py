"""Phase 3 unit tests: hidden truth isolation, masks, budgets, deterministic seed, toy proof."""

from __future__ import annotations

import math

import numpy as np

from baselines import echo_drift_ablation
from calibrate import compute_ece, fit_temperature
from env import IncidentRCASimEnv, PreparatoryContextToyEnv
from policy import TabularQLearner


def test_hidden_truth_does_not_leak_into_public_observation() -> None:
    env = IncidentRCASimEnv()
    obs_a, info_a = env.reset(seed=7, options={"force_true_class": 0, "force_context": 0})
    obs_b, info_b = env.reset(seed=7, options={"force_true_class": 3, "force_context": 1})
    assert np.allclose(obs_a, obs_b)
    assert np.array_equal(info_a["action_mask"], info_b["action_mask"])


def test_action_mask_and_budget_enforcement() -> None:
    env = IncidentRCASimEnv(max_steps=4, max_cost=1.0)
    _, info = env.reset(seed=123)
    mask = info["action_mask"]
    # deep_full_scan costs 2.8 > max_cost 1.0 -> MUST be masked out!
    assert mask[6] is np.False_ or not bool(mask[6])
    assert bool(mask[7]) is True  # STOP always valid
    _, _, _, _, info2 = env.step(0)  # cost 0.2
    assert not bool(info2["action_mask"][0])  # already taken -> masked


def test_deterministic_training_seed() -> None:
    def _run(seed: int) -> dict[tuple[int, ...], list[float]]:
        env = PreparatoryContextToyEnv()
        q = TabularQLearner(n_actions=5, seed=seed)
        q.train_toy(env, episodes=300)
        return {k: v.tolist() for k, v in sorted(q.q_table.items())}

    assert _run(42) == _run(42)


def test_toy_preparatory_context_beats_greedy_direct_scan() -> None:
    env = PreparatoryContextToyEnv(horizon=2)
    q = TabularQLearner(n_actions=5, alpha=0.25, gamma=1.0, seed=42)
    q.train_toy(env, episodes=4500)

    rng = np.random.default_rng(100)
    costs, correct = [], []
    for _ in range(200):
        _, info = env.reset(seed=int(rng.integers(0, 2**31 - 1)))
        done = False
        while not done:
            a = q.select_action(env.discrete_state(), info["action_mask"], epsilon=0.0)
            _, _, term, trunc, info = env.step(a)
            done = term or trunc
        costs.append(float(info["total_cost"]))
        correct.append(1.0 if info["correct"] else 0.0)

    assert float(np.mean(correct)) >= 0.99
    assert math.isclose(float(np.mean(costs)), 1.2, abs_tol=0.05)


def test_temperature_calibration_and_echo_ablation() -> None:
    rng = np.random.default_rng(5)
    # Deliberately overconfident logits
    logits = [np.array([4.0, -1.0, -1.0]) if i % 4 != 0 else np.array([-1.0, 4.0, -1.0]) for i in range(200)]
    labels = [0 if rng.random() < 0.7 else 1 for _ in range(200)]
    t = fit_temperature(logits[:100], labels[:100])
    assert t > 1.0
    raw_ece = compute_ece([np.exp(lg - np.max(lg)) / np.sum(np.exp(lg - np.max(lg))) for lg in logits[100:]], labels[100:])
    cal_ece = compute_ece(
        [np.exp((lg / t) - np.max(lg / t)) / np.sum(np.exp((lg / t) - np.max(lg / t))) for lg in logits[100:]],
        labels[100:],
    )
    assert cal_ece <= raw_ece

    ab = echo_drift_ablation()
    assert ab["math_verified"] == 1.0
    assert ab["lineage_echo_drift"] == 0.0
