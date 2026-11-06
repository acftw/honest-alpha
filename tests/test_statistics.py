import itertools
import math

import numpy as np
import pandas as pd
import pytest

from honest_alpha.bootstrap import sharpe_ci
from honest_alpha.metrics import (
    cagr,
    deflated_sharpe_ratio,
    expected_max_sharpe,
    max_drawdown,
    probabilistic_sharpe_ratio,
    sharpe_annual,
    sharpe_per_period,
)
from honest_alpha.overfitting import probability_of_backtest_overfitting


def test_sharpe_and_cagr_on_known_series():
    r = np.array([0.01, -0.01] * 126)  # mean 0
    assert sharpe_per_period(r) == pytest.approx(0.0, abs=1e-12)
    assert cagr(pd.Series([0.0] * 252)) == 0.0
    assert math.isnan(sharpe_per_period(np.zeros(10)))  # zero volatility


def test_max_drawdown():
    r = pd.Series([0.10, -0.50, 0.20])  # 1 -> 1.1 -> 0.55 -> 0.66
    assert max_drawdown(r) == pytest.approx(-0.5)


def test_psr_is_half_when_benchmark_equals_estimate():
    r = np.random.default_rng(0).normal(0.001, 0.01, 1000)
    assert probabilistic_sharpe_ratio(r, sharpe_per_period(r)) == pytest.approx(0.5)


def test_more_data_means_more_confidence():
    rng = np.random.default_rng(1)
    short = rng.normal(0, 0.01, 250)
    short = short - short.mean() + 0.001  # force a clearly positive sample Sharpe
    long_ = np.tile(short, 8)  # same Sharpe, 8x the evidence
    assert probabilistic_sharpe_ratio(long_) > probabilistic_sharpe_ratio(short)


def test_luck_threshold_grows_with_number_of_trials():
    v = 0.0004
    vals = [expected_max_sharpe(v, n) for n in (2, 10, 100, 1000)]
    assert all(a < b for a, b in itertools.pairwise(vals))
    assert expected_max_sharpe(v, 1) == 0.0


def test_best_of_many_random_strategies_is_not_called_skill():
    """Known answer: 200 zero-skill strategies -> the winner must NOT pass DSR."""
    rng = np.random.default_rng(2)
    trials = rng.normal(0, 0.01, size=(1000, 200))
    srs = trials.mean(0) / trials.std(0, ddof=1)
    best = trials[:, int(np.argmax(srs))]
    assert sharpe_annual(best) > 0.8  # looks good in isolation...
    assert probabilistic_sharpe_ratio(best) > 0.95  # ...even "significant" alone...
    assert deflated_sharpe_ratio(best, srs)["dsr"] < 0.95  # ...but not after deflation


def test_dsr_reports_the_independent_trials_bound():
    rng = np.random.default_rng(6)
    r = rng.normal(0.0005, 0.01, 1500)
    trials = rng.normal(0.02, 0.005, 40)  # tightly clustered trial Sharpes
    out = deflated_sharpe_ratio(r, trials)
    expected = expected_max_sharpe(1 / (len(r) - 1), 40) * math.sqrt(252)
    assert out["sr_star_if_independent_annual"] == pytest.approx(expected)
    # Treating 40 near-duplicates as independent sets a higher bar than their spread does.
    assert out["sr_star_if_independent_annual"] > out["sr_star_annual"]
    assert out["dsr_if_independent"] < out["dsr"]


def test_pbo_is_about_half_for_pure_noise():
    rng = np.random.default_rng(3)
    noise = rng.normal(0, 0.01, size=(2000, 50))
    res = probability_of_backtest_overfitting(noise, n_splits=10)
    assert 0.3 < res.pbo < 0.75
    assert res.n_combinations == 252


def test_pbo_is_low_when_one_strategy_has_a_real_edge():
    rng = np.random.default_rng(4)
    m = rng.normal(0, 0.01, size=(2000, 30))
    m[:, 7] += 0.002  # strong, persistent edge
    assert probability_of_backtest_overfitting(m, n_splits=10).pbo < 0.05


def test_pbo_input_checks():
    with pytest.raises(ValueError):
        probability_of_backtest_overfitting(np.zeros((1000, 1)))
    with pytest.raises(ValueError):
        probability_of_backtest_overfitting(np.zeros((1000, 5)), n_splits=7)


def test_bootstrap_ci_is_ordered_reproducible_and_covers_the_estimate():
    r = np.random.default_rng(5).normal(0.0005, 0.01, 2000)
    a, b = sharpe_ci(r, seed=1), sharpe_ci(r, seed=1)
    assert a.low == b.low and a.high == b.high
    assert a.low < a.sharpe < a.high
