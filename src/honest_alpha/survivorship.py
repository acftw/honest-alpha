"""The survivorship study: how much does testing on today's NIFTY 50 lie?

For every strategy setting, three numbers are measured:

1. Survivor, no fees  - what a typical backtest reports: today's 50 stocks,
                        tested back to 2016, no costs.
2. Point-in-time, no fees - the stocks that were really in the index each day.
3. Point-in-time, after fees - plus Indian delivery charges and slippage.

Then the usual checks run on the honest version (3): selection luck
(Deflated Sharpe), overfitting (PBO), and walk-forward selection, and every
result is compared with simply holding the point-in-time index stocks.

Cash is not free: uninvested money earns the RBI repo rate (data/rbi_repo_rate.csv),
and every Sharpe ratio is measured on the return above that rate. Without
this, strategies that sit in cash would be unfairly penalised. A sensitivity
column shows the results with no interest on cash.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import metrics
from .bootstrap import sharpe_ci
from .costs import IndianEquityDeliveryCosts, ZeroCosts
from .overfitting import probability_of_backtest_overfitting
from .retail import PanelStrategy, buy_and_hold, retail_grid
from .universe import (
    DATA,
    STUDY_START,
    Panel,
    UniverseResult,
    cash_rate_daily,
    first_cash_rate_date,
    load_panel,
    point_in_time_members,
    returns_from_weights,
    slot_weights,
    survivor_members,
    universe_backtest,
)


def _stats(r: pd.Series, rf: pd.Series) -> dict:
    """CAGR and drawdown on total return; Sharpe on return above cash."""
    return {
        "cagr": metrics.cagr(r),
        "sharpe": metrics.sharpe_annual(r - rf.reindex(r.index)),
        "vol": metrics.annual_vol(r),
        "max_drawdown": metrics.max_drawdown(r),
    }


@dataclass
class StudyResult:
    period: tuple[str, str]
    n_strategies: int
    cost_model: dict
    benchmarks: dict
    strategies: pd.DataFrame  # one row per setting
    families: pd.DataFrame  # best setting per family, after fees
    naive_choice: str
    dsr: dict
    pbo: dict
    walk_forward: dict
    index_changes: dict
    yearly: pd.DataFrame  # calendar-year returns of the buy-and-hold universes
    curves: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        def clean(o):
            if isinstance(o, (float, np.floating)):
                return float(o) if math.isfinite(o) else None
            if isinstance(o, (np.integer,)):
                return int(o)
            if isinstance(o, dict):
                return {k: clean(v) for k, v in o.items()}
            if isinstance(o, (list, tuple)):
                return [clean(v) for v in o]
            return o
        return clean({
            "period": list(self.period),
            "n_strategies": self.n_strategies,
            "cost_model": self.cost_model,
            "benchmarks": self.benchmarks,
            "strategies": self.strategies.reset_index().to_dict(orient="records"),
            "families": self.families.reset_index().to_dict(orient="records"),
            "naive_choice": self.naive_choice,
            "deflated_sharpe": self.dsr,
            "pbo": self.pbo,
            "walk_forward": self.walk_forward,
            "index_changes": self.index_changes,
            "yearly": {str(k): v for k, v in self.yearly.to_dict(orient="index").items()},
        })


def universe_walk_forward(
    close: pd.DataFrame,
    weights: dict[str, pd.DataFrame],
    nets: dict[str, pd.Series],
    cost_model,
    start: str,
    rf: pd.Series,
    train_days: int = 756,
    test_days: int = 252,
    cash_daily: pd.Series | None = None,
) -> tuple[UniverseResult, list[dict]]:
    """Each year, hold the setting with the best after-fee Sharpe over the
    previous ``train_days``; stitch the chosen weights and re-cost them."""
    def sr(x):
        return metrics.sharpe_annual(x - rf.reindex(x.index))

    idx = close.index
    t0 = idx.searchsorted(pd.Timestamp(start))
    pieces, folds = [], []
    while t0 + train_days + max(test_days // 4, 1) <= len(idx):
        tr = idx[t0:t0 + train_days]
        te = idx[t0 + train_days:min(t0 + train_days + test_days, len(idx))]
        scores = {n: sr(r.loc[tr]) for n, r in nets.items()}
        chosen = max(scores, key=lambda k: scores[k] if np.isfinite(scores[k]) else -1e9)
        pieces.append(weights[chosen].loc[te])
        folds.append({
            "train": f"{tr[0].date()} to {tr[-1].date()}",
            "test": f"{te[0].date()} to {te[-1].date()}",
            "chosen": chosen,
            "train_sharpe": scores[chosen],
            "test_sharpe": sr(nets[chosen].loc[te]),
        })
        t0 += test_days
    if not pieces:
        raise ValueError("Not enough data for one walk-forward fold")
    stitched = pd.concat(pieces).reindex(idx).fillna(0.0)
    first, last = pieces[0].index[0], pieces[-1].index[-1]
    return returns_from_weights(close, stitched, cost_model, cash_daily).slice(first, last), folds


def index_change_returns(panel: Panel, changes_path=DATA / "nifty50_changes.csv",
                         horizon: int = 252, start: str = STUDY_START) -> dict:
    """Price return of stocks removed from and added to the index over the
    ``horizon`` trading days after each change (from the close before it), and
    over the ``horizon`` days before it."""
    ch = pd.read_csv(changes_path)
    c = panel.close
    rows = []
    for _, r in ch.iterrows():
        e = pd.Timestamp(r.effective_date)
        if e < pd.Timestamp(start):
            continue
        i0 = c.index.searchsorted(e) - 1
        for side, cell in (("removed", r.removed), ("added", r.added)):
            for s in cell.split(";"):
                if s == "HDFC":  # left because of its merger, not its performance
                    continue
                p0 = c[s].iloc[i0]
                after = c[s].iloc[i0 + horizon] / p0 - 1 if i0 + horizon < len(c.index) else np.nan
                before = p0 / c[s].iloc[i0 - horizon] - 1 if i0 >= horizon else np.nan
                rows.append({"date": str(e.date()), "symbol": s, "side": side,
                             "return_1y": after, "return_prior_1y": before})
    df = pd.DataFrame(rows)
    out = {"horizon_days": horizon,
           "events": [x for x in rows if np.isfinite(x["return_1y"])]}
    for side in ("removed", "added"):
        x = df.loc[df.side == side, "return_1y"].dropna()
        y = df.loc[df.side == side, "return_prior_1y"].dropna()
        out[side] = {"n": len(x), "mean": float(x.mean()), "median": float(x.median()),
                     "share_positive": float((x > 0).mean()),
                     "n_prior": len(y), "prior_median": float(y.median()),
                     "prior_share_positive": float((y > 0).mean())}
    return out


def run_study(
    panel: Panel | None = None,
    strategies: list[PanelStrategy] | None = None,
    cost_model=None,
    start: str = STUDY_START,
    train_days: int = 756,
    test_days: int = 252,
    nifty_index_csv=DATA / "nifty50.csv",
    seed: int = 7,
    cash_interest: bool = True,
) -> StudyResult:
    panel = panel or load_panel()
    strategies = strategies or retail_grid()
    cost_model = cost_model or IndianEquityDeliveryCosts()
    zero = ZeroCosts()
    close = panel.close
    pit = point_in_time_members(panel.dates, panel.symbols, start=start)
    sur = survivor_members(panel, start=start)
    s0 = pd.Timestamp(start)
    ev = slice(close.index[close.index.searchsorted(s0)], None)
    if cash_interest and s0 < first_cash_rate_date():
        raise ValueError("The repo-rate file does not cover the study start")
    cash = cash_rate_daily(close.index) if cash_interest else None
    rf = cash if cash is not None else pd.Series(0.0, index=close.index)

    def st(r):
        return _stats(r, rf)

    # --- benchmarks ------------------------------------------------------------
    hold = buy_and_hold()(panel)
    bh_pit = universe_backtest(close, hold, pit, cost_model, cash)
    bh_pit_gross = universe_backtest(close, hold, pit, zero, cash)
    bh_sur = universe_backtest(close, hold, sur, zero, cash)
    bh_pit_nocash = universe_backtest(close, hold, pit, cost_model)
    benchmarks = {
        "pit_buy_hold_net": st(bh_pit.net.loc[ev]),
        "pit_buy_hold_gross": st(bh_pit_gross.net.loc[ev]),
        "survivor_buy_hold_gross": st(bh_sur.net.loc[ev]),
        "pit_buy_hold_net_no_cash_interest_cagr": metrics.cagr(bh_pit_nocash.net.loc[ev]),
        "cash_cagr": metrics.cagr(rf.loc[ev]),
    }
    benchmarks["survivorship_bias_cagr"] = (benchmarks["survivor_buy_hold_gross"]["cagr"]
                                            - benchmarks["pit_buy_hold_gross"]["cagr"])
    # Where the bias comes from: equal-weight returns of three groups of stocks.
    groups = {
        "future_members": sur & ~pit,  # today's members, in years before they joined
        "later_removed": pit & ~sur,  # in the index then, not today
        "both": pit & sur,
    }
    benchmarks["groups"] = {
        k: {"cagr": metrics.cagr(universe_backtest(close, hold, m, zero).gross.loc[ev]),
            "avg_stocks": float(m.loc[ev].sum(axis=1).mean())}
        for k, m in groups.items()
    }
    try:
        n = pd.read_csv(nifty_index_csv, parse_dates=["Date"]).set_index("Date")["Close"]
        ni = n.reindex(close.index).loc[ev].dropna().pct_change().dropna()
        common = ni.index
        benchmarks["nifty_index_overlap"] = {
            "period": [str(common[0].date()), str(common[-1].date())],
            "index_cagr": metrics.cagr(ni),
            "pit_cagr": metrics.cagr(bh_pit_gross.gross.loc[common]),
            "survivor_cagr": metrics.cagr(bh_sur.gross.loc[common]),
            "pit_daily_corr": float(bh_pit_gross.gross.loc[common].corr(ni)),
            "survivor_daily_corr": float(bh_sur.gross.loc[common].corr(ni)),
        }
    except (FileNotFoundError, KeyError):
        pass

    # --- every strategy, three ways --------------------------------------------
    rows, weights, nets = [], {}, {}
    for s in strategies:
        sig = s(panel)
        w_pit = slot_weights(close, sig, pit)
        g_sur = universe_backtest(close, sig, sur, zero, cash).net.loc[ev]
        g_pit = returns_from_weights(close, w_pit, zero, cash).net.loc[ev]
        n_pit_res = returns_from_weights(close, w_pit, cost_model, cash)
        n_pit = n_pit_res.net.loc[ev]
        n_nocash = returns_from_weights(close, w_pit, cost_model).net.loc[ev]
        weights[s.name], nets[s.name] = w_pit, n_pit
        a, b, c = st(g_sur), st(g_pit), st(n_pit)
        rows.append({
            "strategy": s.name, "family": s.family,
            "survivor_gross_cagr": a["cagr"], "survivor_gross_sharpe": a["sharpe"],
            "pit_gross_cagr": b["cagr"], "pit_gross_sharpe": b["sharpe"],
            "pit_net_cagr": c["cagr"], "pit_net_sharpe": c["sharpe"],
            "pit_net_max_drawdown": c["max_drawdown"],
            "survivorship_inflation_cagr": a["cagr"] - b["cagr"],
            "fee_drag_cagr": b["cagr"] - c["cagr"],
            "exposure": n_pit_res.slice(ev.start).exposure,
            "turnover_per_year": n_pit_res.slice(ev.start).turnover_per_year,
            "beats_buy_hold_cagr": c["cagr"] > benchmarks["pit_buy_hold_net"]["cagr"],
            "beats_buy_hold_sharpe": c["sharpe"] > benchmarks["pit_buy_hold_net"]["sharpe"],
            "pit_net_cagr_no_cash_interest": metrics.cagr(n_nocash),
        })
    table = pd.DataFrame(rows).set_index("strategy")
    families = (table.sort_values("pit_net_sharpe", ascending=False)
                .groupby("family", sort=False).head(1)
                .sort_values("pit_net_sharpe", ascending=False))

    naive = table["survivor_gross_sharpe"].idxmax()

    # --- luck and overfitting on the honest (point-in-time, after-fee) results ---
    excess = {n: r - rf.loc[r.index] for n, r in nets.items()}
    trial_sr = [metrics.sharpe_per_period(r) for r in excess.values()]
    best_net = table["pit_net_sharpe"].idxmax()
    dsr = metrics.deflated_sharpe_ratio(excess[best_net], trial_sr)
    dsr["selected"] = best_net
    pbo_res = probability_of_backtest_overfitting(pd.DataFrame(excess), n_splits=10)
    pbo = {"pbo": pbo_res.pbo, "n_combinations": pbo_res.n_combinations,
           "degradation_slope": pbo_res.degradation_slope}

    # --- walk-forward ------------------------------------------------------------
    wf, folds = universe_walk_forward(close, weights, nets, cost_model, start, rf,
                                      train_days, test_days, cash)
    wf_r = wf.net
    ci = sharpe_ci(wf_r - rf.loc[wf_r.index], seed=seed)
    bh_same = bh_pit.net.loc[wf_r.index[0]:wf_r.index[-1]]
    walk = {**st(wf_r), "period": [str(wf_r.index[0].date()), str(wf_r.index[-1].date())],
            "sharpe_ci_95": [ci.low, ci.high], "folds": folds,
            "buy_hold_same_period": st(bh_same),
            "n_losing_years": int(sum(f["test_sharpe"] < 0 for f in folds))}

    yearly = pd.DataFrame({
        "point_in_time": bh_pit_gross.net.loc[ev],
        "survivor": bh_sur.net.loc[ev],
    }).groupby(lambda d: d.year).apply(lambda g: (1 + g).prod() - 1)

    return StudyResult(
        period=(str(close.index[close.index.searchsorted(s0)].date()), str(close.index[-1].date())),
        n_strategies=len(strategies),
        cost_model=cost_model.describe(),
        benchmarks=benchmarks,
        strategies=table,
        families=families,
        naive_choice=naive,
        dsr=dsr,
        pbo=pbo,
        walk_forward=walk,
        index_changes=index_change_returns(panel, start=start),
        yearly=yearly,
        curves={
            "survivor_buy_hold": bh_sur.net.loc[ev],
            "pit_buy_hold_gross": bh_pit_gross.net.loc[ev],
            "pit_buy_hold_net": bh_pit.net.loc[ev],
            "walk_forward": wf_r,
            "cash": rf.loc[ev],
            "nets": nets,
        },
    )
