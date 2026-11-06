"""Eight strategy families that Indian retail traders commonly use.

Every strategy is long-only and works on one stock at a time: it reads that
stock's own price history and outputs 1 (hold) or 0 (cash) for each day. All
of them are computed for every stock at once (one column per stock).

Each family comes in a few common parameter settings. Testing several
settings is what real traders do, and it is what the luck and overfitting
checks need: they ask whether the best setting is better than the best of
many tries would be by chance.

Every indicator here only uses data up to the current day; the tests run the
point-in-time lookahead check on all of them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .universe import Panel


@dataclass(frozen=True)
class PanelStrategy:
    name: str
    family: str
    fn: Callable[[Panel], pd.DataFrame]
    warmup: int  # trading days of history needed

    def __call__(self, panel: Panel) -> pd.DataFrame:
        sig = self.fn(panel)
        return sig.where(panel.close.notna(), 0.0).fillna(0.0).astype(float)


# --------------------------------------------------------------------------- #
# Indicators (vectorised across stocks)
# --------------------------------------------------------------------------- #
def sma(x: pd.DataFrame, n: int) -> pd.DataFrame:
    return x.rolling(n, min_periods=n).mean()


def ema(x: pd.DataFrame, n: int) -> pd.DataFrame:
    return x.ewm(span=n, adjust=False, min_periods=n).mean()


def rsi(close: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    """Wilder's RSI."""
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    down = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = up / down
    out = 100 - 100 / (1 + rs)
    return out.where(down != 0, 100.0).where(up.notna())


def atr(p: Panel, n: int) -> pd.DataFrame:
    """Wilder's average true range."""
    prev = p.close.shift(1)
    tr = pd.concat([p.high - p.low, (p.high - prev).abs(), (p.low - prev).abs()]).groupby(level=0).max()
    tr = tr.reindex(p.close.index)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def hold_between(enter: pd.DataFrame, leave: pd.DataFrame) -> pd.DataFrame:
    """1 from an entry signal until an exit signal (exit wins if both fire)."""
    e, x = enter.fillna(False).to_numpy(bool), leave.fillna(False).to_numpy(bool)
    out = np.zeros(e.shape)
    state = np.zeros(e.shape[1])
    for t in range(e.shape[0]):
        state = np.where(x[t], 0.0, np.where(e[t], 1.0, state))
        out[t] = state
    return pd.DataFrame(out, index=enter.index, columns=enter.columns)


def supertrend_direction(p: Panel, n: int, mult: float) -> pd.DataFrame:
    """1 when the Supertrend is in an uptrend, 0 otherwise (standard definition)."""
    a = atr(p, n).to_numpy()
    mid = ((p.high + p.low) / 2).to_numpy()
    c = p.close.to_numpy()
    ub, lb = mid + mult * a, mid - mult * a
    T, S = c.shape
    fu, fl = np.full(S, np.nan), np.full(S, np.nan)
    up = np.zeros(S, bool)
    out = np.zeros((T, S))
    for t in range(T):
        ok = np.isfinite(ub[t]) & np.isfinite(c[t])
        prev_c = c[t - 1] if t else np.full(S, np.nan)
        new_fu = np.where(np.isnan(fu) | (ub[t] < fu) | (prev_c > fu), ub[t], fu)
        new_fl = np.where(np.isnan(fl) | (lb[t] > fl) | (prev_c < fl), lb[t], fl)
        new_up = np.where(up, ~(c[t] < new_fl), c[t] > new_fu)
        fu = np.where(ok, new_fu, np.nan)
        fl = np.where(ok, new_fl, np.nan)
        up = np.where(ok, new_up, False)
        out[t] = up
    return pd.DataFrame(out, index=p.close.index, columns=p.close.columns)


# --------------------------------------------------------------------------- #
# Strategy builders
# --------------------------------------------------------------------------- #
def supertrend(n: int, mult: float) -> PanelStrategy:
    return PanelStrategy(f"Supertrend({n},{mult:g})", "Supertrend",
                         lambda p: supertrend_direction(p, n, mult), n)


def ema_cross(fast: int, slow: int) -> PanelStrategy:
    def fn(p):
        f, s = ema(p.close, fast), ema(p.close, slow)
        return (f > s).astype(float).where(s.notna(), 0.0)
    return PanelStrategy(f"EMA {fast}/{slow}", "EMA crossover", fn, slow)


def sma_cross(fast: int, slow: int) -> PanelStrategy:
    def fn(p):
        f, s = sma(p.close, fast), sma(p.close, slow)
        return (f > s).astype(float).where(s.notna(), 0.0)
    label = "Golden cross 50/200" if (fast, slow) == (50, 200) else f"SMA {fast}/{slow}"
    return PanelStrategy(label, "Golden cross", fn, slow)


def rsi_reversion(n: int, buy_below: float, sell_above: float) -> PanelStrategy:
    def fn(p):
        r = rsi(p.close, n)
        return hold_between(r < buy_below, r > sell_above)
    return PanelStrategy(f"RSI({n}) {buy_below:g}/{sell_above:g}", "RSI", fn, n)


def macd(fast: int, slow: int, signal: int) -> PanelStrategy:
    def fn(p):
        line = ema(p.close, fast) - ema(p.close, slow)
        sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
        return (line > sig).astype(float).where(sig.notna(), 0.0)
    return PanelStrategy(f"MACD({fast},{slow},{signal})", "MACD", fn, slow + signal)


def bollinger_reversion(n: int, k: float) -> PanelStrategy:
    def fn(p):
        mid = sma(p.close, n)
        sd = p.close.rolling(n, min_periods=n).std(ddof=0)
        return hold_between(p.close < mid - k * sd, p.close > mid)
    return PanelStrategy(f"Bollinger({n},{k:g})", "Bollinger", fn, n)


def breakout(entry: int, exit_: int) -> PanelStrategy:
    def fn(p):
        hh = p.high.rolling(entry, min_periods=entry).max().shift(1)
        ll = p.low.rolling(exit_, min_periods=exit_).min().shift(1)
        return hold_between(p.close > hh, p.close < ll)
    label = "52-week high breakout" if entry == 252 else f"Breakout {entry}/{exit_}"
    return PanelStrategy(label, "Breakout", fn, entry)


def above_sma(n: int) -> PanelStrategy:
    def fn(p):
        s = sma(p.close, n)
        return (p.close > s).astype(float).where(s.notna(), 0.0)
    return PanelStrategy(f"Price above SMA {n}", "Trend filter", fn, n)


def buy_and_hold() -> PanelStrategy:
    return PanelStrategy("Buy and hold", "Benchmark", lambda p: p.close.notna().astype(float), 0)


def retail_grid() -> list[PanelStrategy]:
    """28 settings across 8 families."""
    return [
        supertrend(7, 3), supertrend(10, 2), supertrend(10, 3), supertrend(14, 3), supertrend(20, 3),
        ema_cross(5, 13), ema_cross(9, 21), ema_cross(12, 26), ema_cross(20, 50),
        sma_cross(20, 100), sma_cross(50, 200), sma_cross(100, 250),
        rsi_reversion(14, 30, 70), rsi_reversion(14, 30, 50), rsi_reversion(14, 20, 80),
        rsi_reversion(14, 35, 65),
        macd(12, 26, 9), macd(8, 17, 9), macd(5, 35, 5),
        bollinger_reversion(20, 2), bollinger_reversion(20, 2.5), bollinger_reversion(10, 1.5),
        breakout(20, 10), breakout(55, 20), breakout(252, 50),
        above_sma(50), above_sma(100), above_sma(200),
    ]


def panel_truncation_test(strategy: PanelStrategy, panel: Panel, n_checks: int = 6,
                          tol: float = 1e-9) -> int:
    """Number of past signals that change when future rows are added (0 = honest)."""
    full = strategy(panel).to_numpy()
    start = max(strategy.warmup + 20, 60)
    cuts = np.unique(np.linspace(start, len(panel.dates) - 2, n_checks).astype(int))
    bad = 0
    for t in cuts:
        part = strategy(panel.upto(t + 1)).to_numpy()
        bad += int((np.abs(part - full[: t + 1]) > tol).sum())
    return bad
