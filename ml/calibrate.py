"""Temperature scaling calibration and honest evaluation metrics (no test leakage)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.optimize import minimize_scalar


def apply_temperature(log_probs: np.ndarray, temperature: float) -> np.ndarray:
    scaled = log_probs / max(1e-3, temperature)
    m = float(np.max(scaled))
    ex = np.exp(scaled - m)
    return ex / float(np.sum(ex))


def compute_nll(logits_list: list[np.ndarray], labels: list[int], temperature: float = 1.0) -> float:
    losses: list[float] = []
    for logits, y in zip(logits_list, labels, strict=True):
        p = apply_temperature(logits, temperature)
        losses.append(-math.log(max(1e-12, float(p[y]))))
    return float(np.mean(losses)) if losses else 0.0


def fit_temperature(cal_logits: list[np.ndarray], cal_labels: list[int]) -> float:
    """Fit scalar temperature T > 0 on the CALIBRATION split minimizing multiclass NLL."""
    res = minimize_scalar(
        lambda t: compute_nll(cal_logits, cal_labels, float(t)),
        bounds=(0.25, 6.0),
        method="bounded",
    )
    return float(res.x)


def compute_brier(probs_list: list[np.ndarray], labels: list[int]) -> float:
    scores: list[float] = []
    for p, y in zip(probs_list, labels, strict=True):
        onehot = np.zeros_like(p)
        onehot[y] = 1.0
        scores.append(float(np.sum((p - onehot) ** 2)))
    return float(np.mean(scores)) if scores else 0.0


def compute_ece(probs_list: list[np.ndarray], labels: list[int], *, n_bins: int = 10) -> float:
    """Equal-count-bin Expected Calibration Error (ECE)."""
    if not probs_list:
        return 0.0
    confs = np.array([float(np.max(p)) for p in probs_list], dtype=np.float64)
    preds = np.array([int(np.argmax(p)) for p in probs_list], dtype=np.float64)
    accs = (preds == np.array(labels, dtype=np.float64)).astype(np.float64)
    order = np.argsort(confs)
    confs, accs = confs[order], accs[order]

    bins = np.array_split(np.arange(len(confs)), n_bins)
    ece = 0.0
    n = float(len(confs))
    for idx in bins:
        if len(idx) == 0:
            continue
        ece += (len(idx) / n) * abs(float(np.mean(accs[idx])) - float(np.mean(confs[idx])))
    return float(ece)


def bootstrap_ci(
    values: list[float],
    *,
    n_resamples: int = 500,
    seed: int = 2026,
) -> dict[str, float]:
    """95% percentile bootstrap confidence interval over base incident values."""
    if not values:
        return {"mean": 0.0, "low_95": 0.0, "high_95": 0.0}
    arr = np.array(values, dtype=np.float64)
    rng = np.random.default_rng(seed)
    means = np.array(
        [float(np.mean(rng.choice(arr, size=len(arr), replace=True))) for _ in range(n_resamples)]
    )
    return {
        "mean": round(float(np.mean(arr)), 4),
        "low_95": round(float(np.percentile(means, 2.5)), 4),
        "high_95": round(float(np.percentile(means, 97.5)), 4),
    }


def summarize_calibration(
    logits_list: list[np.ndarray],
    labels: list[int],
    *,
    temperature: float,
) -> dict[str, Any]:
    raw_probs = [apply_temperature(lg, 1.0) for lg in logits_list]
    cal_probs = [apply_temperature(lg, temperature) for lg in logits_list]
    return {
        "temperature": round(temperature, 4),
        "n_samples": len(labels),
        "raw": {
            "nll": round(compute_nll(logits_list, labels, 1.0), 4),
            "brier": round(compute_brier(raw_probs, labels), 4),
            "ece_equal_count_10": round(compute_ece(raw_probs, labels), 4),
        },
        "calibrated": {
            "nll": round(compute_nll(logits_list, labels, temperature), 4),
            "brier": round(compute_brier(cal_probs, labels), 4),
            "ece_equal_count_10": round(compute_ece(cal_probs, labels), 4),
        },
    }
