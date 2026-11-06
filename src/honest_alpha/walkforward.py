"""Walk-forward validation: practise on the past, get tested on the future.

    |---- train (3y) ----|- test (1y) -|
                  |---- train (3y) ----|- test (1y) -|
                                |---- train (3y) ----|- test (1y) -|

In each fold we pick the strategy with the best Sharpe on the train window
(after costs) and hold it during the following test window. Gluing the test
windows together gives a track record made only of decisions that could have
been taken at the time.

The chosen positions are stitched together first and costs are recomputed on
the stitched series, so switching strategy between folds is charged too.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .engine import BacktestResult, returns_from_positions
from .metrics import sharpe_annual


@dataclass
class Fold:
    train_start: str
    train_end: str
    test_start: str
    test_end: str
    chosen: str
    train_sharpe: float
    test_sharpe: float


@dataclass
class WalkForwardResult:
    result: BacktestResult  # stitched out-of-sample track record
    folds: list[Fold]

    @property
    def oos_returns(self) -> pd.Series:
        return self.result.net_returns


def walk_forward(
    prices: pd.Series,
    backtests: dict[str, BacktestResult],
    cost_model,
    train_days: int = 756,
    test_days: int = 252,
    start: int = 0,
) -> WalkForwardResult:
    """Run rolling walk-forward selection over precomputed backtests.

    ``backtests`` maps strategy name -> BacktestResult computed WITH costs.
    ``cost_model`` is required on purpose: the stitched track record is re-costed,
    and a silent zero-cost default would quietly drop every switching charge.
    Signals must be causal (verified by the truncation test), so computing them
    on the full history and then slicing is equivalent to recomputing per fold.
    ``start`` is the bar where the first training window begins (use the
    strategies' warm-up length).
    """
    if not backtests:
        raise ValueError("No strategies to choose from")
    idx = prices.index
    pieces, folds = [], []
    t0 = start
    min_test = max(test_days // 4, 1)  # skip a final test window that is too short
    while t0 + train_days + min_test <= len(idx):
        tr = slice(idx[t0], idx[t0 + train_days - 1])
        te_end = min(t0 + train_days + test_days, len(idx)) - 1
        te = slice(idx[t0 + train_days], idx[te_end])

        train_scores = {
            name: sharpe_annual(bt.net_returns.loc[tr]) for name, bt in backtests.items()
        }
        chosen = max(
            train_scores,
            key=lambda k: train_scores[k] if pd.notna(train_scores[k]) else -1e9,
        )
        pieces.append(backtests[chosen].positions.loc[te])
        folds.append(
            Fold(
                str(tr.start.date()), str(tr.stop.date()),
                str(te.start.date()), str(te.stop.date()),
                chosen,
                train_scores[chosen],
                sharpe_annual(backtests[chosen].net_returns.loc[te]),
            )
        )
        t0 += test_days

    if not pieces:
        raise ValueError("Not enough data for one train + test window")
    # Before the first test day we are in cash (position 0), so the first
    # test day pays the entry cost, and every switch between folds pays too.
    test_positions = pd.concat(pieces)
    full_positions = test_positions.reindex(prices.index).fillna(0.0)
    stitched = returns_from_positions(
        prices, full_positions, cost_model, name="WalkForward"
    ).slice(test_positions.index[0], test_positions.index[-1])
    return WalkForwardResult(stitched, folds)
