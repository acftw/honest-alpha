"""Performance and significance statistics.

Sharpe ratios here come in two units:
  * per-period ("daily") Sharpe: mean / std of daily returns. Used in formulas.
  * annualised Sharpe: daily Sharpe * sqrt(252). Used for display.

Yearly growth (CAGR) is measured over calendar time when returns carry dates,
because NSE trades about 247 days a year, not 252. Sharpe and volatility keep
the usual sqrt(252) convention (the difference is about 1%).

References
----------
Bailey, D. H. & Lopez de Prado, M. (2012). "The Sharpe Ratio Efficient Frontier."
    Journal of Risk 15(2). -> Probabilistic Sharpe Ratio (PSR)
Bailey, D. H. & Lopez de Prado, M. (2014). "The Deflated Sharpe Ratio: Correcting
    for Selection Bias, Backtest Overfitting and Non-Normality."
    Journal of Portfolio Management 40(5). -> Deflated Sharpe Ratio (DSR)
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import stats

PERIODS_PER_YEAR = 252
EULER_GAMMA = 0.5772156649015329


def sharpe_per_period(returns: pd.Series | np.ndarray) -> float:
    r = np.asarray(returns, dtype=float)
    if r.size < 2:
        return float("nan")
    sd = r.std(ddof=1)
    if sd == 0 or not np.isfinite(sd):
        return float("nan")
    return float(r.mean() / sd)


def sharpe_annual(returns, periods: int = PERIODS_PER_YEAR) -> float:
    return sharpe_per_period(returns) * math.sqrt(periods)


def years_spanned(index: pd.DatetimeIndex) -> float:
    """Calendar years covered by daily returns stamped with these dates.

    The first return covers the gap from the previous trading day, which is not
    in the index, so the span is stretched by n / (n - 1) (one average gap).
    """
    n = len(index)
    return (index[-1] - index[0]).days / 365.25 * n / (n - 1)


def cagr(returns: pd.Series, periods: int = PERIODS_PER_YEAR, years: float | None = None) -> float:
    """Compound annual growth rate.

    Measured over calendar time when the returns carry dates (or ``years`` is
    given): NSE trades about 247 days a year, so assuming 252 would overstate
    yearly returns. Undated returns fall back to ``periods`` per year.
    """
    r = np.asarray(returns, dtype=float)
    if r.size == 0:
        return float("nan")
    growth = float(np.prod(1.0 + r))
    if growth <= 0:
        return -1.0
    if years is None and isinstance(getattr(returns, "index", None), pd.DatetimeIndex) and r.size >= 2:
        years = years_spanned(returns.index)
    if years is None:
        years = r.size / periods
    return growth ** (1.0 / years) - 1.0


def annual_vol(returns, periods: int = PERIODS_PER_YEAR) -> float:
    return float(np.asarray(returns, dtype=float).std(ddof=1) * math.sqrt(periods))


def max_drawdown(returns: pd.Series) -> float:
    """Largest peak-to-trough fall of the equity curve, as a negative number."""
    equity = np.cumprod(1.0 + np.asarray(returns, dtype=float))
    peak = np.maximum.accumulate(np.concatenate([[1.0], equity]))[1:]
    return float((equity / peak - 1.0).min()) if equity.size else float("nan")


def summary(returns: pd.Series) -> dict:
    return {
        "sharpe": sharpe_annual(returns),
        "cagr": cagr(returns),
        "vol": annual_vol(returns),
        "max_drawdown": max_drawdown(returns),
        "days": len(returns),
    }


# --------------------------------------------------------------------------- #
# Is the Sharpe ratio real or luck?
# --------------------------------------------------------------------------- #
def probabilistic_sharpe_ratio(returns, sr_benchmark: float = 0.0) -> float:
    """Probability that the TRUE Sharpe beats ``sr_benchmark`` (both per-period).

    Takes into account how many days of data we have, and that real returns
    are skewed and fat-tailed (which makes a Sharpe estimate less reliable).
    """
    r = np.asarray(returns, dtype=float)
    n = r.size
    sr = sharpe_per_period(r)
    if n < 3 or not np.isfinite(sr):
        return float("nan")
    skew = float(stats.skew(r, bias=False))
    kurt = float(stats.kurtosis(r, fisher=False, bias=False))  # normal = 3
    denom_sq = 1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr**2
    if denom_sq <= 0:
        return float("nan")
    z = (sr - sr_benchmark) * math.sqrt(n - 1) / math.sqrt(denom_sq)
    return float(stats.norm.cdf(z))


def expected_max_sharpe(trial_sharpes_var: float, n_trials: int) -> float:
    """Sharpe the BEST of ``n_trials`` skill-free strategies would show by luck.

    False Strategy Theorem (Bailey & Lopez de Prado 2014), per-period units.
    """
    if n_trials <= 1 or trial_sharpes_var <= 0:
        return 0.0
    sd = math.sqrt(trial_sharpes_var)
    a = stats.norm.ppf(1.0 - 1.0 / n_trials)
    b = stats.norm.ppf(1.0 - 1.0 / (n_trials * math.e))
    return float(sd * ((1.0 - EULER_GAMMA) * a + EULER_GAMMA * b))


def deflated_sharpe_ratio(selected_returns, trial_sharpes_per_period) -> dict:
    """PSR measured against the luck threshold of the best of N trials.

    Returns a dict with:
      dsr          probability the selected strategy has real skill (0..1)
      sr_star      luck threshold, annualised
      n_trials     number of strategies tried
    """
    trials = np.asarray(trial_sharpes_per_period, dtype=float)
    trials = trials[np.isfinite(trials)]
    n = int(trials.size)
    var = float(trials.var(ddof=1)) if n > 1 else 0.0
    sr_star = expected_max_sharpe(var, n)
    dsr = probabilistic_sharpe_ratio(selected_returns, sr_benchmark=sr_star)
    # Conservative bound: pretend every trial was an independent, skill-free try.
    # Under that null a daily Sharpe estimate has variance ~ 1/(T-1). Correlated
    # trials (near-duplicate parameters) make this bound too strict, so it is
    # reported alongside the standard estimate, not used for the verdict.
    t = int(np.asarray(selected_returns).size)
    sr_star_ind = expected_max_sharpe(1.0 / (t - 1), n) if t > 1 else float("nan")
    return {
        "dsr": dsr,
        "sr_star_annual": sr_star * math.sqrt(PERIODS_PER_YEAR),
        "n_trials": n,
        "selected_sharpe_annual": sharpe_annual(selected_returns),
        "dsr_if_independent": probabilistic_sharpe_ratio(selected_returns, sr_star_ind),
        "sr_star_if_independent_annual": sr_star_ind * math.sqrt(PERIODS_PER_YEAR),
    }
