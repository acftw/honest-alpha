"""The audit: run every check and turn the results into a verdict.

The story the audit tells, step by step:

  1. NAIVE      Pick the strategy with the best historical Sharpe, no costs.
                This is the number people post on social media.
  2. LOOKAHEAD  Did any strategy use future data? (truncation + delay tests)
  3. COSTS      Same strategy after real Indian trading charges.
  4. LUCK       Deflated Sharpe: could the best of N tries look this good by luck?
  5. OVERFIT    PBO: does the in-sample winner keep winning out of sample?
  6. HONEST     Walk-forward: only decisions that could have been made at the
                time, after costs. This is the number to believe.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import metrics
from .bootstrap import BootstrapCI, sharpe_ci
from .costs import IndianEquityDeliveryCosts, ZeroCosts
from .engine import BacktestResult, run_backtest
from .lookahead import DelayResult, TruncationResult, delay_sensitivity, truncation_test
from .overfitting import PBOResult, probability_of_backtest_overfitting
from .strategies import Strategy, buy_and_hold
from .walkforward import WalkForwardResult, walk_forward

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"


@dataclass
class Check:
    name: str
    status: str
    detail: str


@dataclass
class AuditConfig:
    train_days: int = 756  # 3 years
    test_days: int = 252  # 1 year
    pbo_splits: int = 10
    truncation_checks: int = 15
    bootstrap_samples: int = 2000
    seed: int = 7
    dsr_threshold: float = 0.95
    pbo_warn: float = 0.2
    pbo_fail: float = 0.5
    cost_warn_drop: float = 0.3  # warn if costs remove >30% of Sharpe


@dataclass
class AuditReport:
    dataset: str
    period: tuple[str, str]
    n_strategies: int
    cost_model: dict
    naive_choice: str
    naive: dict
    after_costs: dict
    benchmark: dict
    dsr: dict
    pbo: PBOResult
    walk_forward: WalkForwardResult
    walk_forward_stats: dict
    walk_forward_ci: BootstrapCI
    truncation: list[TruncationResult]
    delay: DelayResult
    quarantined: dict = field(default_factory=dict)  # name -> fake stats
    checks: list[Check] = field(default_factory=list)
    # Equity-curve inputs for the report
    curves: dict = field(default_factory=dict)

    @property
    def headline(self) -> str:
        return (
            f"Best backtest Sharpe {self.naive['sharpe']:.2f} -> honest "
            f"out-of-sample Sharpe {self.walk_forward_stats['sharpe']:.2f}"
        )

    def to_dict(self) -> dict:
        wf = self.walk_forward
        return {
            "dataset": self.dataset,
            "period": list(self.period),
            "n_strategies": self.n_strategies,
            "cost_model": self.cost_model,
            "headline": self.headline,
            "naive_choice": self.naive_choice,
            "naive": self.naive,
            "after_costs": self.after_costs,
            "benchmark_buy_and_hold": self.benchmark,
            "deflated_sharpe": self.dsr,
            "pbo": {
                "pbo": self.pbo.pbo,
                "n_combinations": self.pbo.n_combinations,
                "n_splits": self.pbo.n_splits,
                "degradation_slope": self.pbo.degradation_slope,
            },
            "walk_forward": {
                **self.walk_forward_stats,
                "sharpe_ci_95": [self.walk_forward_ci.low, self.walk_forward_ci.high],
                "prob_sharpe_negative": self.walk_forward_ci.prob_negative,
                "folds": [f.__dict__ for f in wf.folds],
            },
            "lookahead": {
                "quarantined": self.quarantined,
                "truncation_failures": [t.__dict__ for t in self.truncation if not t.passed],
                "n_tested": len(self.truncation),
                "delay": self.delay.__dict__,
            },
            "checks": [c.__dict__ for c in self.checks],
        }


def _stats(r: pd.Series) -> dict:
    return {k: float(v) if isinstance(v, (float, np.floating)) else v
            for k, v in metrics.summary(r).items()}


def run_audit(
    prices: pd.Series,
    strategies: list[Strategy],
    cost_model=None,
    config: AuditConfig | None = None,
    dataset: str | None = None,
) -> AuditReport:
    cfg = config or AuditConfig()
    cost_model = cost_model or IndianEquityDeliveryCosts()
    zero = ZeroCosts()
    if len({s.name for s in strategies}) != len(strategies):
        raise ValueError("Strategy names must be unique")

    # --- 2 (done first). lookahead: quarantine strategies that see the future
    trunc = [truncation_test(s, prices, n_checks=cfg.truncation_checks) for s in strategies]
    leaked = {t.strategy for t in trunc if not t.passed}
    quarantined = {}
    for s in strategies:
        if s.name in leaked:
            fake = run_backtest(prices, s(prices), ZeroCosts()).net_returns.loc[
                prices.index[min(s.warmup, len(prices) - 1)]:
            ]
            quarantined[s.name] = {
                "fake_sharpe": metrics.sharpe_annual(fake),
                "fake_cagr": metrics.cagr(fake),
            }
    all_strategies = strategies
    strategies = [s for s in strategies if s.name not in leaked]
    if len(strategies) < 2:
        raise ValueError(
            "Fewer than 2 strategies passed the lookahead test; nothing honest to audit. "
            f"Quarantined: {sorted(leaked)}"
        )

    warmup = max(s.warmup for s in strategies)
    needed = warmup + cfg.train_days + max(cfg.test_days // 4, 1)
    if len(prices) < needed:
        raise ValueError(
            f"Not enough data: {len(prices)} days, but this audit needs at least {needed} "
            f"({warmup} warm-up + {cfg.train_days} training + "
            f"{max(cfg.test_days // 4, 1)} test). Use a longer history or a shorter "
            f"--train-days / --test-days."
        )
    eval_start = prices.index[min(warmup, len(prices) - 1)]

    # --- run every honest strategy, with and without costs ------------------
    signals = {s.name: s(prices) for s in strategies}
    gross: dict[str, BacktestResult] = {}
    net: dict[str, BacktestResult] = {}
    for s in strategies:
        gross[s.name] = run_backtest(prices, signals[s.name], zero, name=s.name)
        net[s.name] = run_backtest(prices, signals[s.name], cost_model, name=s.name)

    # --- 1. naive: best in-sample Sharpe, no costs --------------------------
    gross_sharpes = {
        n: metrics.sharpe_annual(bt.net_returns.loc[eval_start:]) for n, bt in gross.items()
    }
    naive_choice = max(gross_sharpes, key=lambda k: np.nan_to_num(gross_sharpes[k], nan=-1e9))
    naive_r = gross[naive_choice].net_returns.loc[eval_start:]
    naive_stats = {**_stats(naive_r), "trades": gross[naive_choice].slice(eval_start).n_trades}

    # --- 2b. delay heuristic on the chosen strategy ------------------------
    by_name = {s.name: s for s in strategies}
    delay = delay_sensitivity(by_name[naive_choice], prices, zero, start=eval_start)

    # --- 3. costs -----------------------------------------------------------
    cost_r = net[naive_choice].net_returns.loc[eval_start:]
    cost_stats = _stats(cost_r)
    cost_stats["total_cost_paid_pct_of_capital"] = float(
        net[naive_choice].costs.loc[eval_start:].sum() * 100
    )

    # --- benchmark: buy and hold, with entry cost ---------------------------
    bh = buy_and_hold()
    bh_sig = bh(prices).loc[eval_start:]
    bh_r = run_backtest(prices.loc[eval_start:], bh_sig, cost_model).net_returns
    bh_stats = _stats(bh_r)

    # --- 4. luck: deflated Sharpe over all trials (after costs) ------------
    trial_sr = [metrics.sharpe_per_period(bt.net_returns.loc[eval_start:]) for bt in net.values()]
    dsr = metrics.deflated_sharpe_ratio(cost_r, trial_sr)

    # --- 5. overfitting: PBO on the after-cost return matrix ---------------
    matrix = pd.DataFrame({n: bt.net_returns.loc[eval_start:] for n, bt in net.items()})
    pbo = probability_of_backtest_overfitting(matrix, n_splits=cfg.pbo_splits)

    # --- 6. honest: walk-forward, after costs -------------------------------
    wf = walk_forward(
        prices, net, cost_model,
        train_days=cfg.train_days, test_days=cfg.test_days, start=warmup,
    )
    wf_r = wf.oos_returns
    wf_stats = {**_stats(wf_r), "trades": wf.result.n_trades}
    wf_ci = sharpe_ci(wf_r, n_boot=cfg.bootstrap_samples, seed=cfg.seed)
    bh_same = bh_r.loc[wf_r.index[0]:wf_r.index[-1]]
    wf_stats["buy_hold_sharpe_same_period"] = metrics.sharpe_annual(bh_same)
    wf_stats["buy_hold_cagr_same_period"] = metrics.cagr(bh_same)

    report = AuditReport(
        dataset=dataset or str(prices.name),
        period=(str(eval_start.date()), str(prices.index[-1].date())),
        n_strategies=len(all_strategies),
        quarantined=quarantined,
        cost_model=cost_model.describe(),
        naive_choice=naive_choice,
        naive=naive_stats,
        after_costs=cost_stats,
        benchmark=bh_stats,
        dsr=dsr,
        pbo=pbo,
        walk_forward=wf,
        walk_forward_stats=wf_stats,
        walk_forward_ci=wf_ci,
        truncation=trunc,
        delay=delay,
        curves={
            "naive": naive_r,
            "after_costs": cost_r,
            "walk_forward": wf_r,
            "buy_hold": bh_r,
        },
    )
    report.checks = _verdict(report, cfg)
    return report


def _verdict(r: AuditReport, cfg: AuditConfig) -> list[Check]:
    checks = []

    failed = [t.strategy for t in r.truncation if not t.passed]
    if failed:
        fakes = "; ".join(
            f"{n} showed a fake Sharpe of {q['fake_sharpe']:.2f}"
            for n, q in list(r.quarantined.items())[:3]
        )
        checks.append(Check("Lookahead bias", FAIL,
            f"{len(failed)} strategy(ies) changed past signals when future data was "
            f"added and were quarantined ({fakes}). All other results below use only "
            f"the {len(r.truncation) - len(failed)} honest strategies."))
    elif r.delay.suspicious:
        checks.append(Check("Lookahead bias", WARN,
            f"Truncation test passed, but Sharpe collapsed from {r.delay.sharpe_lag1:.2f} "
            f"to {r.delay.sharpe_lag2:.2f} when trading one day later."))
    else:
        checks.append(Check("Lookahead bias", PASS,
            f"All {len(r.truncation)} strategies gave identical past signals with and "
            f"without future data."))

    s0, s1 = r.naive["sharpe"], r.after_costs["sharpe"]
    drop = (s0 - s1) / s0 if s0 > 0 else float("nan")
    if np.isfinite(drop):
        status = WARN if drop > cfg.cost_warn_drop else PASS
        change = f"({drop:.0%} lower)"
    else:  # no positive Sharpe to lose: any cost makes a bad strategy worse
        status = WARN
        change = "(no positive Sharpe before costs)"
    checks.append(Check("Transaction costs", status,
        f"Charges move Sharpe from {s0:.2f} to {s1:.2f} {change}; total charges paid = "
        f"{r.after_costs['total_cost_paid_pct_of_capital']:.1f}% of capital."))

    d = r.dsr
    status = PASS if d["dsr"] >= cfg.dsr_threshold else FAIL
    checks.append(Check("Selection luck (Deflated Sharpe)", status,
        f"Best of {d['n_trials']} tries has Sharpe {d['selected_sharpe_annual']:.2f}; "
        f"luck alone would produce about {d['sr_star_annual']:.2f}. "
        f"Probability of real skill = {d['dsr']:.0%} (need {cfg.dsr_threshold:.0%}). "
        f"Sensitivity: if all {d['n_trials']} tries were fully independent, the luck "
        f"threshold would be {d['sr_star_if_independent_annual']:.2f} and the probability "
        f"{d['dsr_if_independent']:.0%}; near-duplicate strategies make that bound too strict."))

    p = r.pbo.pbo
    status = PASS if p < cfg.pbo_warn else WARN if p < cfg.pbo_fail else FAIL
    checks.append(Check("Backtest overfitting (PBO)", status,
        f"The in-sample winner finished in the bottom half out-of-sample in {p:.0%} "
        f"of {r.pbo.n_combinations} train/test splits."))

    w, ci = r.walk_forward_stats, r.walk_forward_ci
    if w["sharpe"] <= 0:
        status = FAIL
    elif ci.low > 0:
        status = PASS
    else:
        status = WARN
    checks.append(Check("Out-of-sample performance (walk-forward)", status,
        f"Walk-forward Sharpe {w['sharpe']:.2f} (95% CI {ci.low:.2f} to {ci.high:.2f}). "
        f"A CI that stays above 0 means the result is unlikely to be pure noise."))

    bh_sr, bh_cagr = w["buy_hold_sharpe_same_period"], w["buy_hold_cagr_same_period"]
    wins = int(w["sharpe"] > bh_sr) + int(w["cagr"] > bh_cagr)
    status = PASS if wins == 2 else WARN if wins == 1 else FAIL
    checks.append(Check("Beats doing nothing (buy-and-hold)", status,
        f"Out of sample the strategy made {w['cagr']:.1%}/yr (Sharpe {w['sharpe']:.2f}); "
        f"simply holding the index made {bh_cagr:.1%}/yr (Sharpe {bh_sr:.2f}) over the "
        f"same years. Max drawdown {w['max_drawdown']:.0%} vs "
        f"{metrics.max_drawdown(r.curves['buy_hold'].loc[r.curves['walk_forward'].index]):.0%}."))
    return checks
