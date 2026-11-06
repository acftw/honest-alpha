"""Trading strategies.

A strategy turns a price series into a *signal*: the position we want to hold,
where 1 = fully invested and 0 = in cash. The value on date t may only use
prices up to and including date t. ``lookahead.py`` checks that rule.

All strategies here are long-only, because the Indian delivery cost model does
not allow short selling.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

SignalFn = Callable[[pd.Series], pd.Series]


@dataclass(frozen=True)
class Strategy:
    """A named, parameterised signal function."""

    name: str
    fn: SignalFn = field(repr=False, compare=False)
    params: tuple = ()
    warmup: int = 0  # bars needed before the signal is meaningful

    def __call__(self, prices: pd.Series) -> pd.Series:
        sig = self.fn(prices)
        if not sig.index.equals(prices.index):
            raise ValueError(f"{self.name}: signal index must match price index")
        return sig.fillna(0.0).clip(0.0, 1.0)


# --------------------------------------------------------------------------- #
# Honest strategies (only look backwards)
# --------------------------------------------------------------------------- #
def sma_crossover(fast: int, slow: int) -> Strategy:
    """Invested when the fast moving average is above the slow one."""
    if not 0 < fast < slow:
        raise ValueError("Need 0 < fast < slow")

    def fn(p: pd.Series) -> pd.Series:
        f = p.rolling(fast, min_periods=fast).mean()
        s = p.rolling(slow, min_periods=slow).mean()
        return (f > s).astype(float).where(s.notna(), 0.0)

    return Strategy(f"SMA({fast},{slow})", fn, (fast, slow), warmup=slow)


def momentum(lookback: int) -> Strategy:
    """Invested when the price is higher than ``lookback`` days ago."""
    if lookback < 1:
        raise ValueError("lookback must be >= 1")

    def fn(p: pd.Series) -> pd.Series:
        past = p.shift(lookback)
        return (p > past).astype(float).where(past.notna(), 0.0)

    return Strategy(f"MOM({lookback})", fn, (lookback,), warmup=lookback)


def buy_and_hold() -> Strategy:
    """Always invested. The benchmark every strategy should beat."""
    return Strategy("BuyHold", lambda p: pd.Series(1.0, index=p.index), ())


def random_signal(seed: int, switch_prob: float = 0.05) -> Strategy:
    """Randomly switches between invested and cash. Has zero real skill.

    The random draws depend only on the bar number, never on prices, so the
    value on date t does not change if future data is added.
    """

    def fn(p: pd.Series) -> pd.Series:
        rng = np.random.default_rng(seed)
        flips = rng.random(len(p)) < switch_prob
        state = np.cumsum(flips) % 2
        return pd.Series(state.astype(float), index=p.index)

    return Strategy(f"RANDOM({seed})", fn, (seed, switch_prob))


# --------------------------------------------------------------------------- #
# A deliberately broken strategy, used to prove the detector works
# --------------------------------------------------------------------------- #
def leaky_peek() -> Strategy:
    """CHEATS: invests today if *tomorrow's* return is positive.

    This is the classic bug of using ``shift(-1)``. It produces a spectacular
    but impossible backtest. It exists only to test the lookahead detector.
    """

    def fn(p: pd.Series) -> pd.Series:
        tomorrow = p.pct_change().shift(-1)  # <-- the bug: future data
        return (tomorrow > 0).astype(float)

    return Strategy("LEAKY_PEEK", fn, ())


def leaky_full_sample_zscore(window: int = 50) -> Strategy:
    """CHEATS subtly: normalises with the mean of the WHOLE series.

    The whole-series mean includes future prices. This kind of leak is hard
    to spot by eye, which is why the truncation test exists.
    """

    def fn(p: pd.Series) -> pd.Series:
        ma = p.rolling(window, min_periods=window).mean()
        dev = p / ma - 1
        z = (dev - dev.mean()) / dev.std()  # <-- the bug: full-sample stats
        return (z < 0).astype(float).where(ma.notna(), 0.0)

    return Strategy(f"LEAKY_ZSCORE({window})", fn, (window,), warmup=window)


# --------------------------------------------------------------------------- #
# Parameter grids: the "many trials" that cause overfitting
# --------------------------------------------------------------------------- #
DEFAULT_SMA_FAST = (5, 10, 15, 20, 30, 40, 50, 60)
DEFAULT_SMA_SLOW = (50, 75, 100, 125, 150, 175, 200, 250)
DEFAULT_MOM_LOOKBACKS = (20, 40, 60, 90, 120, 180, 250)


def default_grid() -> list[Strategy]:
    """Every SMA pair with fast < slow, plus a set of momentum look-backs."""
    grid = [
        sma_crossover(f, s)
        for f in DEFAULT_SMA_FAST
        for s in DEFAULT_SMA_SLOW
        if f < s
    ]
    grid += [momentum(lb) for lb in DEFAULT_MOM_LOOKBACKS]
    return grid


def random_grid(n: int, start_seed: int = 0) -> list[Strategy]:
    """``n`` skill-free random strategies, used for known-answer tests."""
    return [random_signal(start_seed + i) for i in range(n)]
