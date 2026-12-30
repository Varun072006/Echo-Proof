"""Seeded tabular Q-learning policy with strict action masking & checkpoint integrity."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from env import IncidentRCASimEnv, PreparatoryContextToyEnv


class TabularQLearner:
    """Finite-horizon tabular Q-learning with valid-action-only max bootstrap.

    Never bootstraps on terminal transitions; uses epsilon-greedy exploration
    during offline training ONLY (zero online production exploration).
    """

    def __init__(
        self,
        *,
        n_actions: int,
        alpha: float = 0.20,
        gamma: float = 1.0,
        epsilon_start: float = 0.45,
        epsilon_end: float = 0.02,
        seed: int = 42,
    ) -> None:
        self.n_actions = n_actions
        self.alpha = alpha
        self.gamma = gamma
        self.epsilon_start = epsilon_start
        self.epsilon_end = epsilon_end
        self.seed = seed
        self._rng = np.random.default_rng(seed)
        self.q_table: dict[tuple[int, ...], np.ndarray] = defaultdict(
            lambda: np.zeros(n_actions, dtype=np.float64)
        )

    def _valid_indices(self, mask: np.ndarray) -> np.ndarray:
        return np.flatnonzero(mask)

    def select_action(
        self,
        state: tuple[int, ...],
        mask: np.ndarray,
        *,
        epsilon: float = 0.0,
    ) -> int:
        valid = self._valid_indices(mask)
        if len(valid) == 0:
            return self.n_actions - 1
        if epsilon > 0.0 and float(self._rng.random()) < epsilon:
            return int(self._rng.choice(valid))
        q_vals = self.q_table[state]
        best_score = max(float(q_vals[a]) for a in valid)
        best_actions = [int(a) for a in valid if abs(float(q_vals[a]) - best_score) < 1e-12]
        return best_actions[0]

    def update(
        self,
        state: tuple[int, ...],
        action: int,
        reward: float,
        next_state: tuple[int, ...],
        next_mask: np.ndarray,
        terminated: bool,
    ) -> None:
        cur_q = float(self.q_table[state][action])
        if terminated:
            target = reward
        else:
            valid_next = self._valid_indices(next_mask)
            max_next = max((float(self.q_table[next_state][a]) for a in valid_next), default=0.0)
            target = reward + self.gamma * max_next
        self.q_table[state][action] = cur_q + self.alpha * (target - cur_q)

    def train_toy(self, env: PreparatoryContextToyEnv, *, episodes: int = 4000) -> list[float]:
        returns: list[float] = []
        for ep in range(episodes):
            frac = ep / max(1, episodes - 1)
            eps = self.epsilon_start + (self.epsilon_end - self.epsilon_start) * frac
            _, info = env.reset(seed=int(self._rng.integers(0, 2**31 - 1)))
            state = env.discrete_state()
            mask = info["action_mask"]
            total_r = 0.0
            done = False
            while not done:
                a = self.select_action(state, mask, epsilon=eps)
                _, r, term, trunc, info = env.step(a)
                done = term or trunc
                next_state = env.discrete_state()
                next_mask = info["action_mask"]
                self.update(state, a, r, next_state, next_mask, done)
                state, mask = next_state, next_mask
                total_r += r
            returns.append(total_r)
        return returns

    def train_rca(self, env: IncidentRCASimEnv, *, episodes: int = 12000) -> list[float]:
        returns: list[float] = []
        for ep in range(episodes):
            frac = ep / max(1, episodes - 1)
            eps = self.epsilon_start + (self.epsilon_end - self.epsilon_start) * frac
            _, info = env.reset(seed=int(self._rng.integers(0, 2**31 - 1)))
            state = env.discrete_state()
            mask = info["action_mask"]
            total_r = 0.0
            done = False
            while not done:
                a = self.select_action(state, mask, epsilon=eps)
                _, r, term, trunc, info = env.step(a)
                done = term or trunc
                next_state = env.discrete_state()
                next_mask = info["action_mask"]
                self.update(state, a, r, next_state, next_mask, done)
                state, mask = next_state, next_mask
                total_r += r
            returns.append(total_r)
        return returns

    def save(self, path: Path) -> str:
        serialized: dict[str, list[float]] = {
            ",".join(str(x) for x in k): [round(float(v), 6) for v in arr]
            for k, arr in sorted(self.q_table.items())
        }
        payload: dict[str, Any] = {
            "policy_type": "tabular_q_learning",
            "n_actions": self.n_actions,
            "alpha": self.alpha,
            "gamma": self.gamma,
            "seed": self.seed,
            "state_count": len(serialized),
            "q_table": serialized,
        }
        raw = json.dumps(payload, sort_keys=True)
        sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        payload["artifact_sha256"] = sha
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return sha

    @classmethod
    def load(cls, path: Path) -> TabularQLearner:
        data = json.loads(path.read_text(encoding="utf-8"))
        learner = cls(
            n_actions=int(data["n_actions"]),
            alpha=float(data["alpha"]),
            gamma=float(data["gamma"]),
            seed=int(data["seed"]),
        )
        for key_str, vals in data["q_table"].items():
            key = tuple(int(p) for p in key_str.split(","))
            learner.q_table[key] = np.array(vals, dtype=np.float64)
        return learner
