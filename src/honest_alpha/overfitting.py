"""Probability of Backtest Overfitting (PBO) via Combinatorially Symmetric
Cross-Validation (CSCV).

Reference: Bailey, Borwein, Lopez de Prado & Zhu (2017), "The Probability of
Backtest Overfitting", Journal of Computational Finance 20(4).

Idea, in one paragraph:
    Chop history into S equal blocks. Pick half of them as the "practice"
    period and the other half as the "exam". Choose the strategy with the best
    practice Sharpe, then see how it ranks in the exam. Repeat for every way of
    choosing half the blocks. If the practice winner usually lands in the
    bottom half of the exam, the selection process is overfitting.
    PBO = how often the practice winner ends up below the exam median.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

import numpy as np
import pandas as pd
from scipy.stats import rankdata


@dataclass
class PBOResult:
    pbo: float
    n_combinations: int
    n_strategies: int
    n_splits: int
    logits: np.ndarray
    is_sharpe_of_selected: np.ndarray  # practice Sharpe of each practice winner
    oos_sharpe_of_selected: np.ndarray  # exam Sharpe of the same strategy
    degradation_slope: float  # regression slope of exam vs practice Sharpe


def _block_moments(matrix: np.ndarray, n_splits: int):
    """Per-block count, sum and sum of squares for every strategy column."""
    t = (matrix.shape[0] // n_splits) * n_splits
    blocks = matrix[:t].reshape(n_splits, t // n_splits, matrix.shape[1])
    n = np.full(n_splits, t // n_splits, dtype=float)
    s = blocks.sum(axis=1)
    q = (blocks**2).sum(axis=1)
    return n, s, q


def _sharpe_from_moments(n, s, q):
    mean = s / n
    var = q / n - mean**2
    with np.errstate(divide="ignore", invalid="ignore"):
        sr = mean / np.sqrt(var)
    return np.where(var > 1e-18, sr, -np.inf)


def probability_of_backtest_overfitting(
    returns_matrix: pd.DataFrame | np.ndarray, n_splits: int = 10
) -> PBOResult:
    """Compute PBO for a (days x strategies) matrix of returns."""
    m = np.asarray(returns_matrix, dtype=float)
    if m.ndim != 2 or m.shape[1] < 2:
        raise ValueError("Need a 2-D matrix with at least 2 strategies")
    if n_splits % 2 or n_splits < 4:
        raise ValueError("n_splits must be an even number >= 4")
    if m.shape[0] < n_splits * 20:
        raise ValueError("Too few days for this many splits")

    n_b, s_b, q_b = _block_moments(m, n_splits)
    n_strat = m.shape[1]
    all_blocks = set(range(n_splits))
    logits, is_sel, oos_sel = [], [], []
    for is_blocks in combinations(range(n_splits), n_splits // 2):
        is_idx = list(is_blocks)
        oos_idx = list(all_blocks - set(is_blocks))
        sr_is = _sharpe_from_moments(n_b[is_idx].sum(), s_b[is_idx].sum(0), q_b[is_idx].sum(0))
        sr_oos = _sharpe_from_moments(n_b[oos_idx].sum(), s_b[oos_idx].sum(0), q_b[oos_idx].sum(0))
        best = int(np.argmax(sr_is))
        rank = rankdata(sr_oos)[best]  # 1 = worst ... N = best
        w = rank / (n_strat + 1.0)
        logits.append(np.log(w / (1.0 - w)))
        is_sel.append(sr_is[best])
        oos_sel.append(sr_oos[best])

    logits = np.array(logits)
    is_sel, oos_sel = np.array(is_sel), np.array(oos_sel)
    finite = np.isfinite(is_sel) & np.isfinite(oos_sel)
    slope = (
        float(np.polyfit(is_sel[finite], oos_sel[finite], 1)[0])
        if finite.sum() > 2 and np.ptp(is_sel[finite]) > 0
        else float("nan")
    )
    return PBOResult(
        pbo=float(np.mean(logits <= 0)),
        n_combinations=len(logits),
        n_strategies=n_strat,
        n_splits=n_splits,
        logits=logits,
        is_sharpe_of_selected=is_sel,
        oos_sharpe_of_selected=oos_sel,
        degradation_slope=slope,
    )
