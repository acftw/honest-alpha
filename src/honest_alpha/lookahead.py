"""Detecting lookahead bias ("seeing the future").

Two checks:

1. Truncation test (definitive). If a strategy is honest, its signal on date t
   must be identical whether we give it data up to t or data up to today.
   We cut the data at many dates and compare the WHOLE signal history up to
   the cut, not only the last value. Any difference means some signal used
   information from after the cut.

   Why the whole history? A leak like "normalise by the average of the entire
   series" only flips the signal on a few days near the threshold. Checking
   the last value at 20 cut dates usually misses it; checking every value
   before each cut catches it.

2. Delay sensitivity (heuristic). We trade one extra day late. Real signals
   usually lose a little. Signals that secretly know tomorrow lose almost
   everything, because their entire edge was the stolen day.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .engine import run_backtest
from .metrics import sharpe_annual
from .strategies import Strategy


@dataclass
class TruncationResult:
    strategy: str
    passed: bool
    n_checks: int  # number of cut dates tested
    n_mismatches: int  # number of (cut, date) pairs where the signal changed
    first_mismatch: str | None = None
    examples: list = field(default_factory=list)


def truncation_test(
    strategy: Strategy,
    prices: pd.Series,
    n_checks: int = 20,
    min_history: int | None = None,
    tol: float = 1e-9,
) -> TruncationResult:
    """Compare the signal computed on prices[:t+1] with the full-data signal."""
    full = strategy(prices).to_numpy()
    start = max(min_history or 0, strategy.warmup + 5, 10)
    last = len(prices) - 2  # leave at least one future bar to leak
    if last <= start:
        raise ValueError("Not enough data for a truncation test")
    checkpoints = np.unique(np.linspace(start, last, n_checks).astype(int))
    n_bad, examples, first = 0, [], None
    for t in checkpoints:
        partial = strategy(prices.iloc[: t + 1]).to_numpy()
        diff = np.flatnonzero(np.abs(partial - full[: t + 1]) > tol)
        if diff.size:
            n_bad += int(diff.size)
            d = int(diff[0])
            date = str(prices.index[d].date())
            if first is None or date < first:
                first = date
            if len(examples) < 3:
                examples.append({
                    "cut_date": str(prices.index[t].date()),
                    "date": date,
                    "signal_with_future": float(full[d]),
                    "signal_without_future": float(partial[d]),
                })
    return TruncationResult(
        strategy=strategy.name,
        passed=n_bad == 0,
        n_checks=len(checkpoints),
        n_mismatches=n_bad,
        first_mismatch=first,
        examples=examples,
    )


@dataclass
class DelayResult:
    strategy: str
    sharpe_lag1: float
    sharpe_lag2: float
    retained: float  # fraction of Sharpe kept when trading one day later
    suspicious: bool


def delay_sensitivity(
    strategy: Strategy,
    prices: pd.Series,
    cost_model=None,
    start=None,
    collapse_threshold: float = 0.25,
    min_sharpe: float = 0.5,
) -> DelayResult:
    """Flag a strategy whose performance collapses with one extra day of delay.

    Flagged when Sharpe(lag 1) >= ``min_sharpe`` and Sharpe(lag 2) keeps less
    than ``collapse_threshold`` of it. Heuristic only: fast mean-reversion
    strategies can legitimately decay quickly.
    """
    sig = strategy(prices)
    r1 = run_backtest(prices, sig, cost_model, lag=1).net_returns.loc[start:]
    r2 = run_backtest(prices, sig, cost_model, lag=2).net_returns.loc[start:]
    s1, s2 = sharpe_annual(r1), sharpe_annual(r2)
    retained = s2 / s1 if s1 and np.isfinite(s1) and s1 > 0 else float("nan")
    suspicious = bool(
        np.isfinite(s1) and s1 >= min_sharpe and np.isfinite(retained)
        and retained < collapse_threshold
    )
    return DelayResult(strategy.name, s1, s2, retained, suspicious)
