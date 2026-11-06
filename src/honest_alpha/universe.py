"""Multi-stock universes and the portfolio engine for them.

Two universes of NIFTY 50 stocks:

* Point-in-time (honest): on each day, the stocks that were actually in the
  index that day. Rebuilt from data/nifty50_changes.csv by walking back from
  today's 50 members.
* Survivor (the usual shortcut): today's 50 members, used for the whole
  history. It silently drops every stock that was removed, often after a
  crash, and adds today's winners to years when nobody knew they would win.

Portfolio construction ("equal slots"): capital is split into N equal slots,
one per index member that day (N = 50, or 51 in 2016-17). A slot holds its
stock when the strategy's signal is on and sits in cash otherwise. Weights
reset to 1/N each day; the small trades needed to undo daily price drift are
not charged. Entries, exits, and index changes are charged in full.

Timing: the signal decided at the close of day t-1 is held during day t
(the same one-day lag as the single-asset engine). Membership on day t is
known in advance because NSE announces changes about four weeks early.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .costs import ZeroCosts
from .metrics import years_spanned

DATA = Path(__file__).resolve().parents[2] / "data"
STUDY_START = "2016-04-01"


@dataclass
class Panel:
    open: pd.DataFrame
    high: pd.DataFrame
    low: pd.DataFrame
    close: pd.DataFrame

    @property
    def dates(self) -> pd.DatetimeIndex:
        return self.close.index

    @property
    def symbols(self) -> list[str]:
        return list(self.close.columns)

    def upto(self, n: int) -> Panel:
        """The first n rows: used by the lookahead test."""
        return Panel(*(getattr(self, f).iloc[:n] for f in ("open", "high", "low", "close")))

    def columns(self, cols) -> Panel:
        return Panel(*(getattr(self, f)[cols] for f in ("open", "high", "low", "close")))


def load_panel(path: str | Path = DATA / "nifty50_panel.csv.gz", min_coverage: float = 0.5) -> Panel:
    """Load the long-format price file into one wide table per price field.

    Dates on which fewer than ``min_coverage`` of the stocks have a price are
    dropped (the source is missing 11 May 2022 for all but one stock), so the
    move across a missing day is counted on the next day for every stock.
    """
    p = pd.read_csv(path, parse_dates=["Date"])
    if p.duplicated(["Date", "Symbol"]).any():
        raise ValueError("Duplicate (Date, Symbol) rows in the panel")
    wide = {f: p.pivot(index="Date", columns="Symbol", values=f.capitalize()).sort_index()
            for f in ("open", "high", "low", "close")}
    count = wide["close"].notna().sum(axis=1)
    keep = count >= min_coverage * count.max()
    return Panel(*(wide[f].loc[keep] for f in ("open", "high", "low", "close")))


def point_in_time_members(
    dates: pd.DatetimeIndex,
    symbols: list[str],
    changes: str | Path = DATA / "nifty50_changes.csv",
    current: str | Path = DATA / "nifty50_members_2026-09-30.csv",
    start: str = STUDY_START,
) -> pd.DataFrame:
    """True where a stock was in the index on that date (False before ``start``)."""
    cur = set(pd.read_csv(current).symbol)
    ch = pd.read_csv(changes).sort_values("effective_date")
    members = set(cur)
    for _, r in ch.iloc[::-1].iterrows():  # walk back from today
        added, removed = set(r.added.split(";")), set(r.removed.split(";"))
        if not added <= members or removed & members:
            raise ValueError(f"Inconsistent change log at {r.effective_date}")
        members = (members - added) | removed
    missing = (members | set(ch.added.str.split(";").sum()) | cur) - set(symbols)
    if missing:
        raise ValueError(f"No prices for index members: {sorted(missing)}")
    mask = pd.DataFrame(False, index=dates, columns=symbols)
    on = dates >= pd.Timestamp(start)
    mask.loc[on, sorted(members)] = True
    for _, r in ch.iterrows():
        e = pd.Timestamp(r.effective_date)
        if e < pd.Timestamp(start):
            continue
        mask.loc[dates >= e, r.added.split(";")] = True
        mask.loc[dates >= e, r.removed.split(";")] = False
    return mask


def survivor_members(
    panel: Panel,
    current: str | Path = DATA / "nifty50_members_2026-09-30.csv",
    start: str = STUDY_START,
) -> pd.DataFrame:
    """Today's members, on every date since ``start`` on which they had a price."""
    cur = sorted(set(pd.read_csv(current).symbol))
    mask = pd.DataFrame(False, index=panel.dates, columns=panel.symbols)
    mask[cur] = panel.close[cur].notna()
    mask.loc[panel.dates < pd.Timestamp(start)] = False
    return mask


# --------------------------------------------------------------------------- #
# Portfolio engine
# --------------------------------------------------------------------------- #
@dataclass
class UniverseResult:
    weights: pd.DataFrame  # weight held during each day
    gross: pd.Series
    costs: pd.Series
    net: pd.Series

    def slice(self, start=None, end=None) -> UniverseResult:
        s = slice(start, end)
        return UniverseResult(self.weights.loc[s], self.gross.loc[s], self.costs.loc[s], self.net.loc[s])

    @property
    def exposure(self) -> float:
        """Average share of capital invested (the rest is cash)."""
        return float(self.weights.sum(axis=1).mean())

    @property
    def turnover_per_year(self) -> float:
        dw = self.weights.diff().abs().sum(axis=1)
        return float(dw.sum() / years_spanned(dw.index))


def slot_weights(close: pd.DataFrame, signal: pd.DataFrame, mask: pd.DataFrame) -> pd.DataFrame:
    """Equal-slot weights held during each day (signal lagged by one day)."""
    sig = signal.reindex_like(close).fillna(0.0).clip(0.0, 1.0)
    m = mask.reindex_like(close).fillna(False).astype(bool)
    n = m.sum(axis=1).replace(0, np.nan)
    tradable = close.notna() & close.shift(1).notna()
    held = sig.shift(1).fillna(0.0).where(m & tradable, 0.0)
    return held.div(n, axis=0).fillna(0.0)


def returns_from_weights(close: pd.DataFrame, weights: pd.DataFrame, cost_model=None,
                         cash_daily: pd.Series | None = None) -> UniverseResult:
    """Daily portfolio returns and costs for a matrix of weights.

    ``cash_daily``: the daily interest rate earned by the uninvested share of
    capital (see ``cash_rate_daily``). Without it, cash earns nothing.
    """
    cost_model = cost_model or ZeroCosts()
    r = close.pct_change(fill_method=None).fillna(0.0)
    w = weights.reindex_like(close).fillna(0.0)
    gross = (w * r).sum(axis=1)
    if cash_daily is not None:
        cash_share = (1.0 - w.sum(axis=1)).clip(lower=0.0)
        gross = gross + cash_share * cash_daily.reindex(close.index).ffill().fillna(0.0)
    dw = w.diff()
    dw.iloc[0] = w.iloc[0]
    bought, sold = dw.clip(lower=0.0), (-dw).clip(lower=0.0)
    costs = bought.sum(axis=1) * cost_model.buy_rate() + sold.sum(axis=1) * cost_model.sell_rate()
    dp = getattr(cost_model, "dp_charge_inr", 0.0)
    if dp:
        costs = costs + (sold > 1e-12).sum(axis=1) * dp / cost_model.capital_inr
    return UniverseResult(w, gross, costs, gross - costs)


def universe_backtest(close, signal, mask, cost_model=None, cash_daily=None) -> UniverseResult:
    return returns_from_weights(close, slot_weights(close, signal, mask), cost_model, cash_daily)


def cash_rate_daily(dates: pd.DatetimeIndex, path: str | Path = DATA / "rbi_repo_rate.csv") -> pd.Series:
    """Interest earned by cash on each trading day, from the RBI repo rate.

    Interest accrues over calendar days, so a Monday also earns the weekend's
    interest, as a liquid fund would. The rate is the one in force on the
    previous trading day (when the money started earning).

    Dates before the first rate in the file get 0; callers that evaluate
    returns must start on or after that date (``run_study`` checks this).
    """
    rates = pd.read_csv(path, parse_dates=["effective_date"]).set_index("effective_date")
    annual = rates["repo_rate_pct"].reindex(dates.union(rates.index)).ffill().reindex(dates) / 100
    gap_days = pd.Series(dates, index=dates).diff().dt.days.fillna(1.0)
    return ((1 + annual.shift(1)) ** (gap_days / 365.25) - 1).fillna(0.0)


def first_cash_rate_date(path: str | Path = DATA / "rbi_repo_rate.csv") -> pd.Timestamp:
    return pd.read_csv(path, parse_dates=["effective_date"])["effective_date"].min()
