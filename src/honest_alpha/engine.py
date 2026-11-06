"""The backtest engine.

Timeline convention (the most important rule in this project):

    signal[t] is computed from prices up to the CLOSE of day t.
    We can only act on it afterwards, so it becomes position[t + lag].
    position[t] earns the return from close t-1 to close t.

With lag = 1 we trade at the next close. A lag of 0 would mean deciding with
today's close and also earning today's move, which is impossible in real life.
The engine refuses lag < 1.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .costs import ZeroCosts


@dataclass
class BacktestResult:
    name: str
    asset_returns: pd.Series
    positions: pd.Series
    gross_returns: pd.Series
    costs: pd.Series
    net_returns: pd.Series

    @property
    def n_trades(self) -> int:
        return int((self.positions.diff().fillna(self.positions.iloc[0]) != 0).sum())

    @property
    def turnover(self) -> float:
        """Total fraction of capital traded (buys + sells)."""
        return float(self.positions.diff().fillna(self.positions.iloc[0]).abs().sum())

    def slice(self, start=None, end=None) -> BacktestResult:
        sl = slice(start, end)
        return BacktestResult(
            self.name,
            self.asset_returns.loc[sl],
            self.positions.loc[sl],
            self.gross_returns.loc[sl],
            self.costs.loc[sl],
            self.net_returns.loc[sl],
        )


def returns_from_positions(
    prices: pd.Series, positions: pd.Series, cost_model=None, name: str = ""
) -> BacktestResult:
    """Turn a position series (already lagged) into returns after costs."""
    cost_model = cost_model or ZeroCosts()
    asset_ret = prices.pct_change().fillna(0.0)
    positions = positions.reindex(prices.index).fillna(0.0)
    gross = positions * asset_ret
    change = positions.diff().fillna(positions.iloc[0])  # first value = initial entry
    costs = cost_model.cost_fraction(change)
    net = gross - costs
    return BacktestResult(name, asset_ret, positions, gross, costs, net)


def run_backtest(
    prices: pd.Series,
    signal: pd.Series,
    cost_model=None,
    lag: int = 1,
    name: str = "",
) -> BacktestResult:
    """Backtest a signal. The signal is shifted by ``lag`` bars before trading."""
    if lag < 1:
        raise ValueError(
            "lag must be >= 1. lag=0 trades on the same close used to compute "
            "the signal, which is lookahead bias."
        )
    if not signal.index.equals(prices.index):
        raise ValueError("signal and prices must share the same index")
    sig = signal.astype(float)
    if not np.isfinite(sig.to_numpy()).all():
        raise ValueError("signal contains NaN/inf; fill or drop them first")
    positions = sig.shift(lag).fillna(0.0)
    return returns_from_positions(prices, positions, cost_model, name)
