"""Fair baseline planners sharing identical scorer, gate, and budgets."""

from __future__ import annotations

import math

import numpy as np

from env import (
    _CONTEXT_PREFERRED,
    _POSITIVE_PROB_RELIABLE,
    ACTION_SPECS,
    NUM_CLASSES,
    IncidentRCASimEnv,
    _entropy,
    _softmax_log,
    apply_test_update,
)


def random_policy(mask: np.ndarray, rng: np.random.Generator) -> int:
    valid = np.flatnonzero(mask)
    return int(rng.choice(valid))


def cheapest_policy(mask: np.ndarray) -> int:
    valid = [int(a) for a in np.flatnonzero(mask) if a != 7]
    if not valid:
        return 7
    return min(valid, key=lambda a: (ACTION_SPECS[a][1], a))


def _expected_eig(log_belief: np.ndarray, action: int, context_known: int) -> float:
    probs = _softmax_log(log_belief)
    cur_h = _entropy(probs)
    if action == 0:
        # 1-step EIG for provenance check is 0 (preparatory action!)
        return 0.0
    if action in _POSITIVE_PROB_RELIABLE:
        base_p = np.array(_POSITIVE_PROB_RELIABLE[action], dtype=np.float64)
        if action in _CONTEXT_PREFERRED:
            pref = _CONTEXT_PREFERRED[action] + 1
            if context_known == 0:
                p_pos_vec = 0.5 * base_p + 0.5 * 0.5
            elif context_known == pref:
                p_pos_vec = base_p
            else:
                p_pos_vec = 0.25 * base_p + 0.75 * 0.5
        else:
            p_pos_vec = base_p
        p_pos = float(np.dot(probs, p_pos_vec))
        exp_h = 0.0
        for val, p_val in ((1, p_pos), (0, 1.0 - p_pos)):
            if p_val <= 1e-9:
                continue
            post = _softmax_log(apply_test_update(log_belief, action, val, context_known=context_known))
            exp_h += p_val * _entropy(post)
        return max(0.0, cur_h - exp_h)
    if action == 6:
        exp_h = 0.0
        for obs_cls in range(NUM_CLASSES):
            like = np.full(NUM_CLASSES, 0.02, dtype=np.float64)
            like[obs_cls] = 0.90
            p_obs = float(np.dot(probs, like))
            if p_obs <= 1e-9:
                continue
            post = _softmax_log(apply_test_update(log_belief, action, obs_cls, context_known=context_known))
            exp_h += p_obs * _entropy(post)
        return max(0.0, cur_h - exp_h)
    return 0.0


def greedy_eig_policy(env: IncidentRCASimEnv, mask: np.ndarray) -> int:
    """Selects highest immediate EIG / cost (cannot value zero-EIG preparatory actions!)."""
    best_a = 7
    best_score = 0.05  # minimum immediate info-gain-per-unit threshold
    for a in np.flatnonzero(mask):
        if a == 7:
            continue
        cost = ACTION_SPECS[int(a)][1]
        eig = _expected_eig(env._log_belief, int(a), env._revealed_context)
        ratio = eig / max(1e-6, cost)
        if ratio > best_score:
            best_score = ratio
            best_a = int(a)
    return best_a


def _terminal_expected_value(log_belief: np.ndarray, env: IncidentRCASimEnv) -> float:
    probs = _softmax_log(log_belief)
    order = np.argsort(probs)[::-1]
    top_idx = int(order[0])
    top_p = float(probs[top_idx])
    margin = float(top_p - probs[int(order[1])])
    if top_idx != (NUM_CLASSES - 1) and top_p >= env.gate.select_threshold and margin >= env.gate.min_margin:
        return -(1.0 - top_p) * env.gate.cost_wrong
    p_unk = float(probs[NUM_CLASSES - 1])
    return -(
        p_unk * env.gate.cost_abstain_justified
        + (1.0 - p_unk) * env.gate.cost_abstain_unnecessary
    )


def _one_step_best_value(
    log_belief: np.ndarray,
    context_known: int,
    taken: np.ndarray,
    cost_left: float,
    env: IncidentRCASimEnv,
    depth: int,
) -> tuple[float, int]:
    best_val = _terminal_expected_value(log_belief, env)
    best_action = 7
    if depth <= 0:
        return best_val, best_action

    probs = _softmax_log(log_belief)
    for a in range(7):
        cost = ACTION_SPECS[a][1]
        if taken[a] or cost > cost_left + 1e-9:
            continue
        next_taken = taken.copy()
        next_taken[a] = True
        if a == 0:
            # Preparatory provenance check branches 50/50 over revealed contexts (1 or 2)
            v = -cost
            for ctx_obs in (1, 2):
                sub_v, _ = _one_step_best_value(
                    log_belief, ctx_obs, next_taken, cost_left - cost, env, depth - 1
                )
                v += 0.5 * sub_v
        elif a in _POSITIVE_PROB_RELIABLE:
            base_p = np.array(_POSITIVE_PROB_RELIABLE[a], dtype=np.float64)
            if a in _CONTEXT_PREFERRED:
                pref = _CONTEXT_PREFERRED[a] + 1
                if context_known == 0:
                    p_pos_vec = 0.5 * base_p + 0.25
                elif context_known == pref:
                    p_pos_vec = base_p
                else:
                    p_pos_vec = 0.25 * base_p + 0.375
            else:
                p_pos_vec = base_p
            p_pos = float(np.dot(probs, p_pos_vec))
            v = -cost
            for obs_val, p_val in ((1, p_pos), (0, 1.0 - p_pos)):
                if p_val <= 1e-9:
                    continue
                nxt = apply_test_update(log_belief, a, obs_val, context_known=context_known)
                sub_v, _ = _one_step_best_value(
                    nxt, context_known, next_taken, cost_left - cost, env, depth - 1
                )
                v += p_val * sub_v
        elif a == 6:
            v = -cost
            for obs_cls in range(NUM_CLASSES):
                like = np.full(NUM_CLASSES, 0.02, dtype=np.float64)
                like[obs_cls] = 0.90
                p_obs = float(np.dot(probs, like))
                if p_obs <= 1e-9:
                    continue
                nxt = apply_test_update(log_belief, a, obs_cls, context_known=context_known)
                sub_v, _ = _one_step_best_value(
                    nxt, context_known, next_taken, cost_left - cost, env, depth - 1
                )
                v += p_obs * sub_v
        else:
            continue

        if v > best_val + 1e-9:
            best_val = v
            best_action = a
    return best_val, best_action


def two_step_risk_lookahead_policy(env: IncidentRCASimEnv, mask: np.ndarray) -> int:
    """Strong finite-horizon 2-step risk-cost lookahead baseline (values preparatory tests)."""
    depth = min(2, env.max_steps - env._steps_taken)
    _, best_a = _one_step_best_value(
        env._log_belief,
        env._revealed_context,
        env._taken[:7],
        env.max_cost - env.cost_used,
        env,
        depth,
    )
    if not mask[best_a]:
        return 7
    return best_a


def echo_drift_ablation() -> dict[str, float]:
    """Verify B3 (no-lineage scorer) vs lineage-aware scorer on the 5-echo deck fixture."""
    priors = np.array([0.225, 0.225, 0.225, 0.225, 0.1], dtype=np.float64)
    factors = np.array([4.0, 1.6, 1.6, 1.0, 1.0], dtype=np.float64)
    one = _softmax_log(np.log(priors) + np.log(factors))[0]
    naive_five = _softmax_log(np.log(priors) + 5.0 * np.log(factors))[0]
    lineage_five = _softmax_log(np.log(priors) + 1.0 * np.log(factors))[0]
    return {
        "single_observation_p_h1": round(float(one), 10),
        "b3_naive_five_echo_p_h1": round(float(naive_five), 10),
        "lineage_five_echo_p_h1": round(float(lineage_five), 10),
        "b3_echo_drift": round(float(naive_five - one), 10),
        "lineage_echo_drift": round(float(lineage_five - one), 10),
        "math_verified": float(math.isclose(one, 0.4627249357, abs_tol=1e-9)),
    }
