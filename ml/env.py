"""Gymnasium environments for ECHO-PROOF sequential diagnostic investigation.

Security / leakage invariant:
- Public observation arrays NEVER contain hidden true fault labels or unrevealed
  source-reliability context flags.
- Ground truth is stored solely in private attributes returned only via evaluator
  ``info`` after terminal step.
- Reward is strictly negative test cost + terminal loss:
    correct SELECT      =  0.0
    wrong SELECT        = -10.0
    justified ABSTAIN   = -1.0   (true cause is UNKNOWN/unlisted)
    unnecessary ABSTAIN = -3.5   (true cause was answerable)
  Confidence and entropy are NEVER rewarded directly.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import gymnasium as gym
import numpy as np
from gymnasium import spaces

# ---------------------------------------------------------------------------
# 1. Preparatory-Source Toy Validation Environment (Deck / Spec Check)
# ---------------------------------------------------------------------------


class PreparatoryContextToyEnv(gym.Env[np.ndarray, int]):
    """Two causes (C0/C1), hidden source context (A/B), horizon 2.

    Actions:
      0: validate_context  (cost 0.2) -> reveals context A or B accurately
      1: local_test_A      (cost 1.0) -> accurate iff context == A, random otherwise
      2: local_test_B      (cost 1.0) -> accurate iff context == B, random otherwise
      3: direct_full_scan  (cost 3.0) -> always accurate regardless of context
      4: STOP              (cost 0.0) -> terminate and score current belief

    Greedy 1-step EIG prefers direct_full_scan (cost 3.0).
    Optimal 2-step lookahead / trained Q-learning picks validate_context + matching
    local_test (cost 1.2) at 100% accuracy!
    """

    ACTION_NAMES = ("validate_context", "local_test_A", "local_test_B", "full_scan", "STOP")
    ACTION_COSTS = (0.2, 1.0, 1.0, 3.0, 0.0)

    def __init__(self, horizon: int = 2) -> None:
        super().__init__()
        self.horizon = horizon
        self.action_space = spaces.Discrete(5)
        # Public state: [p_c0, context_known(0=unk,1=A,2=B), steps_left]
        self.observation_space = spaces.Box(low=0.0, high=2.0, shape=(3,), dtype=np.float32)
        self._rng = np.random.default_rng(0)
        self._true_cause = 0
        self._hidden_context = 0  # 0=A, 1=B
        self._belief_c0 = 0.5
        self._revealed_context = 0  # 0=unknown, 1=A, 2=B
        self._steps_taken = 0
        self._used_mask = np.zeros(5, dtype=bool)
        self.total_cost = 0.0

    def action_mask(self) -> np.ndarray:
        mask = ~self._used_mask.copy()
        mask[4] = True  # STOP always valid
        if self._steps_taken >= self.horizon:
            mask[:] = False
            mask[4] = True
        return mask

    def _public_obs(self) -> np.ndarray:
        return np.array(
            [self._belief_c0, float(self._revealed_context), float(self.horizon - self._steps_taken)],
            dtype=np.float32,
        )

    def discrete_state(self) -> tuple[int, int, int]:
        # Belief bin: 0=low(<0.2), 1=mid(0.2..0.8), 2=high(>0.8)
        b = 0 if self._belief_c0 < 0.2 else (2 if self._belief_c0 > 0.8 else 1)
        return (b, self._revealed_context, max(0, self.horizon - self._steps_taken))

    def reset(
        self,
        *,
        seed: int | None = None,
        options: dict[str, Any] | None = None,
    ) -> tuple[np.ndarray, dict[str, Any]]:
        if seed is not None:
            self._rng = np.random.default_rng(seed)
        self._true_cause = int(self._rng.integers(0, 2))
        self._hidden_context = int(self._rng.integers(0, 2))
        self._belief_c0 = 0.5
        self._revealed_context = 0
        self._steps_taken = 0
        self._used_mask = np.zeros(5, dtype=bool)
        self.total_cost = 0.0
        return self._public_obs(), {"action_mask": self.action_mask()}

    def step(self, action: int) -> tuple[np.ndarray, float, bool, bool, dict[str, Any]]:
        mask = self.action_mask()
        if not mask[action]:
            # Invalid action falls back to STOP without fabricating information.
            action = 4

        if action == 4:
            pred = 0 if self._belief_c0 >= 0.5 else 1
            confident = abs(self._belief_c0 - 0.5) >= 0.30
            if confident:
                correct = pred == self._true_cause
                terminal_r = 0.0 if correct else -10.0
                outcome = "SELECT"
            else:
                correct = False
                terminal_r = -3.5
                outcome = "ABSTAIN"
            return (
                self._public_obs(),
                terminal_r,
                True,
                False,
                {
                    "outcome": outcome,
                    "correct": correct,
                    "total_cost": round(self.total_cost, 4),
                    "action_mask": np.zeros(5, dtype=bool),
                },
            )

        cost = self.ACTION_COSTS[action]
        self.total_cost += cost
        self._used_mask[action] = True
        self._steps_taken += 1

        if action == 0:
            self._revealed_context = self._hidden_context + 1  # 1=A, 2=B
        elif action == 1:
            if self._hidden_context == 0:
                self._belief_c0 = 0.99 if self._true_cause == 0 else 0.01
            else:
                # Mismatched noisy test -> uninformative coin flip (no reliable update)
                noise = int(self._rng.integers(0, 2))
                self._belief_c0 = 0.55 if noise == 0 else 0.45
        elif action == 2:
            if self._hidden_context == 1:
                self._belief_c0 = 0.99 if self._true_cause == 0 else 0.01
            else:
                noise = int(self._rng.integers(0, 2))
                self._belief_c0 = 0.55 if noise == 0 else 0.45
        elif action == 3:
            self._belief_c0 = 0.99 if self._true_cause == 0 else 0.01

        if self._steps_taken >= self.horizon:
            # Force gate evaluation after final step
            obs, term_r, _, _, info = self.step(4)
            return obs, -cost + term_r, True, False, info

        return (
            self._public_obs(),
            -cost,
            False,
            False,
            {"action_mask": self.action_mask()},
        )


# ---------------------------------------------------------------------------
# 2. Realistic Multi-Class Incident RCA Environment (6 Causal Classes incl. UNKNOWN)
# ---------------------------------------------------------------------------

CAUSAL_CLASSES = (
    "RESOURCE",
    "NETWORK",
    "CODE_CONFIG",
    "DEPENDENCY",
    "EXTERNAL",
    "UNKNOWN",
)

NUM_CLASSES = len(CAUSAL_CLASSES)

ACTION_SPECS: tuple[tuple[str, float], ...] = (
    ("check_provenance", 0.2),   # 0: reveals source reliability context (A or B)
    ("check_db_pool", 0.7),      # 1: strong for RESOURCE (context A reliable)
    ("check_network", 0.8),      # 2: strong for NETWORK (context B reliable)
    ("check_version_lat", 0.8),  # 3: strong for CODE_CONFIG
    ("check_trace_dep", 1.0),    # 4: strong for DEPENDENCY (context A reliable)
    ("check_external_rate", 0.6),  # 5: strong for EXTERNAL
    ("deep_full_scan", 2.6),     # 6: expensive multi-signal scan (works in both contexts)
    ("STOP", 0.0),               # 7: let deterministic gate decide SELECT / ABSTAIN
)

# Likelihood ratios when a test returns its positive (anomalous) outcome vs negative
# P(obs=1 | class) under reliable context (high signal-to-noise) vs noisy context.
_POSITIVE_PROB_RELIABLE: dict[int, tuple[float, ...]] = {
    #            RES   NET   CODE  DEP   EXT   UNK
    1: (0.88, 0.12, 0.18, 0.16, 0.10, 0.25),  # check_db_pool
    2: (0.14, 0.87, 0.12, 0.18, 0.20, 0.25),  # check_network
    3: (0.20, 0.14, 0.88, 0.16, 0.12, 0.25),  # check_version_lat
    4: (0.15, 0.18, 0.14, 0.90, 0.12, 0.25),  # check_trace_dep
    5: (0.10, 0.22, 0.10, 0.12, 0.88, 0.25),  # check_external_rate
}

# Context sensitivity: actions 1 & 4 reliable in context 0; action 2 reliable in context 1.
_CONTEXT_PREFERRED: dict[int, int] = {1: 0, 4: 0, 2: 1}


@dataclass(frozen=True)
class GateConfig:
    select_threshold: float = 0.80
    min_margin: float = 0.25
    cost_wrong: float = 10.0
    cost_abstain_justified: float = 1.0
    # Unnecessary abstention on an answerable incident costs 6.0 (< C_wrong=10.0, > test costs)
    # so optimal planners actually investigate instead of blindly stopping at step 0.
    cost_abstain_unnecessary: float = 6.0


def _softmax_log(log_p: np.ndarray) -> np.ndarray:
    m = float(np.max(log_p))
    ex = np.exp(log_p - m)
    return ex / float(np.sum(ex))


def _entropy(probs: np.ndarray) -> float:
    return float(-np.sum([p * math.log(p) for p in probs if p > 1e-12]))


def apply_test_update(
    log_belief: np.ndarray,
    action: int,
    outcome_val: int,
    *,
    context_known: int,
    reliable_noise_mix: float = 0.5,
) -> np.ndarray:
    """Deterministic Bayesian log-odds update given public observation only."""
    updated = log_belief.copy()
    if action in _POSITIVE_PROB_RELIABLE:
        base_p = np.array(_POSITIVE_PROB_RELIABLE[action], dtype=np.float64)
        # If context matters and is known to be mismatched, blend toward uninformative 0.5.
        if action in _CONTEXT_PREFERRED:
            pref = _CONTEXT_PREFERRED[action] + 1
            if context_known == 0:
                p_pos = reliable_noise_mix * base_p + (1.0 - reliable_noise_mix) * 0.5
            elif context_known == pref:
                p_pos = base_p
            else:
                p_pos = 0.25 * base_p + 0.75 * 0.5
        else:
            p_pos = base_p
        like = p_pos if outcome_val == 1 else (1.0 - p_pos)
        updated += np.log(np.clip(like, 1e-4, 1.0))
    elif action == 6:
        # deep_full_scan returns class index 0..5 with high accuracy (0.90)
        like = np.full(NUM_CLASSES, 0.02, dtype=np.float64)
        like[outcome_val] = 0.90
        updated += np.log(like)
    return updated


class IncidentRCASimEnv(gym.Env[np.ndarray, int]):
    """Partially observable finite-budget incident RCA simulator."""

    def __init__(
        self,
        *,
        max_steps: int = 4,
        max_cost: float = 6.0,
        unknown_prob: float = 0.12,
        gate_config: GateConfig | None = None,
    ) -> None:
        super().__init__()
        self.max_steps = max_steps
        self.max_cost = max_cost
        self.unknown_prob = unknown_prob
        self.gate = gate_config or GateConfig()
        self.action_space = spaces.Discrete(len(ACTION_SPECS))
        # Public observation vector (no ground truth!):
        # probs(6) + entropy(1) + top_p(1) + margin(1) + context_known(1)
        # + budget_ratio(1) + taken_mask(7) = 18 floats
        self.observation_space = spaces.Box(low=0.0, high=2.0, shape=(18,), dtype=np.float32)

        self._rng = np.random.default_rng(0)
        self._true_class = 0
        self._hidden_context = 0  # 0 or 1
        self._revealed_context = 0  # 0=unknown, 1=ctx0, 2=ctx1
        self._log_belief = np.zeros(NUM_CLASSES, dtype=np.float64)
        self._taken = np.zeros(len(ACTION_SPECS), dtype=bool)
        self._steps_taken = 0
        self.cost_used = 0.0
        self.tests_used = 0
        self.raw_logits_history: list[tuple[np.ndarray, int]] = []

    def get_priors(self) -> np.ndarray:
        sub_p = (1.0 - self.unknown_prob) / (NUM_CLASSES - 1)
        return np.array([sub_p] * (NUM_CLASSES - 1) + [self.unknown_prob], dtype=np.float64)

    def current_probs(self) -> np.ndarray:
        return _softmax_log(self._log_belief)

    def action_mask(self) -> np.ndarray:
        mask = np.zeros(len(ACTION_SPECS), dtype=bool)
        for i, (_, cost) in enumerate(ACTION_SPECS):
            if i == 7:
                mask[i] = True
            elif (
                not self._taken[i]
                and self._steps_taken < self.max_steps
                and (self.cost_used + cost) <= self.max_cost + 1e-9
            ):
                mask[i] = True
        return mask

    def _public_obs(self) -> np.ndarray:
        probs = self.current_probs()
        sorted_p = np.sort(probs)[::-1]
        margin = float(sorted_p[0] - sorted_p[1])
        ent = _entropy(probs) / math.log(NUM_CLASSES)
        return np.concatenate(
            [
                probs.astype(np.float32),
                np.array(
                    [
                        ent,
                        float(sorted_p[0]),
                        margin,
                        float(self._revealed_context) / 2.0,
                        max(0.0, (self.max_cost - self.cost_used) / self.max_cost),
                    ],
                    dtype=np.float32,
                ),
                self._taken[:7].astype(np.float32),
            ]
        )

    def discrete_state(self) -> tuple[int, int, int, int, int, int]:
        """Compact public state abstraction for tabular Q-learning (zero truth leakage)."""
        probs = self.current_probs()
        order = np.argsort(probs)[::-1]
        top_idx = int(order[0])
        top_p = float(probs[top_idx])
        margin = float(probs[top_idx] - probs[int(order[1])])
        conf_bin = 0 if top_p < 0.45 else (1 if top_p < 0.65 else (2 if top_p < 0.80 else 3))
        margin_bin = 0 if margin < 0.15 else (1 if margin < 0.25 else 2)
        budget_bin = 0 if (self.max_cost - self.cost_used) < 1.0 else (
            1 if (self.max_cost - self.cost_used) < 2.8 else 2
        )
        steps_left = max(0, self.max_steps - self._steps_taken)
        return (top_idx, conf_bin, margin_bin, self._revealed_context, budget_bin, steps_left)

    def reset(
        self,
        *,
        seed: int | None = None,
        options: dict[str, Any] | None = None,
    ) -> tuple[np.ndarray, dict[str, Any]]:
        if seed is not None:
            self._rng = np.random.default_rng(seed)
        priors = self.get_priors()
        if options and "force_true_class" in options:
            self._true_class = int(options["force_true_class"])
        else:
            self._true_class = int(self._rng.choice(NUM_CLASSES, p=priors))
        if options and "force_context" in options:
            self._hidden_context = int(options["force_context"])
        else:
            self._hidden_context = int(self._rng.integers(0, 2))
        self._revealed_context = 0
        self._log_belief = np.log(priors)
        self._taken = np.zeros(len(ACTION_SPECS), dtype=bool)
        self._steps_taken = 0
        self.cost_used = 0.0
        self.tests_used = 0
        return self._public_obs(), {"action_mask": self.action_mask()}

    def _sample_outcome(self, action: int) -> int:
        if action in _POSITIVE_PROB_RELIABLE:
            base_p = _POSITIVE_PROB_RELIABLE[action][self._true_class]
            if action in _CONTEXT_PREFERRED:
                if self._hidden_context == _CONTEXT_PREFERRED[action]:
                    p_pos = base_p
                else:
                    p_pos = 0.25 * base_p + 0.75 * 0.5
            else:
                p_pos = base_p
            return 1 if float(self._rng.random()) < p_pos else 0
        if action == 6:
            if float(self._rng.random()) < 0.90:
                return self._true_class
            others = [c for c in range(NUM_CLASSES) if c != self._true_class]
            return int(self._rng.choice(others))
        return 0

    def evaluate_terminal_gate(self) -> tuple[str, int, float, bool]:
        """Apply identical deterministic SELECT/ABSTAIN gate across all planners."""
        probs = self.current_probs()
        order = np.argsort(probs)[::-1]
        top_idx = int(order[0])
        top_p = float(probs[top_idx])
        margin = float(top_p - probs[int(order[1])])
        is_unknown_true = self._true_class == (NUM_CLASSES - 1)

        if top_idx != (NUM_CLASSES - 1) and top_p >= self.gate.select_threshold and margin >= self.gate.min_margin:
            correct = top_idx == self._true_class
            reward = 0.0 if correct else -self.gate.cost_wrong
            return "SELECT", top_idx, reward, correct

        # Honest ABSTAIN
        reward = -self.gate.cost_abstain_justified if is_unknown_true else -self.gate.cost_abstain_unnecessary
        return "ABSTAIN", top_idx, reward, is_unknown_true

    def step(self, action: int) -> tuple[np.ndarray, float, bool, bool, dict[str, Any]]:
        mask = self.action_mask()
        if not mask[action]:
            action = 7

        if action == 7:
            outcome, pred, term_r, correct = self.evaluate_terminal_gate()
            probs = self.current_probs()
            return (
                self._public_obs(),
                term_r,
                True,
                False,
                {
                    "outcome": outcome,
                    "predicted_class": pred,
                    "true_class": self._true_class,  # evaluator-only!
                    "correct": correct,
                    "probs": probs.tolist(),
                    "log_belief": self._log_belief.tolist(),
                    "total_cost": round(self.cost_used, 4),
                    "tests_used": self.tests_used,
                    "action_mask": np.zeros(len(ACTION_SPECS), dtype=bool),
                },
            )

        cost = ACTION_SPECS[action][1]
        self.cost_used += cost
        self.tests_used += 1
        self._taken[action] = True
        self._steps_taken += 1

        if action == 0:
            self._revealed_context = self._hidden_context + 1
        else:
            val = self._sample_outcome(action)
            self._log_belief = apply_test_update(
                self._log_belief,
                action,
                val,
                context_known=self._revealed_context,
            )

        if self._steps_taken >= self.max_steps:
            obs, term_r, _, _, info = self.step(7)
            return obs, -cost + term_r, True, False, info

        return (
            self._public_obs(),
            -cost,
            False,
            False,
            {"action_mask": self.action_mask()},
        )
