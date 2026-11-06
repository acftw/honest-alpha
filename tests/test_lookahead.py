"""Known-answer tests: honest strategies must pass, cheating ones must fail."""

import pytest

from honest_alpha.lookahead import delay_sensitivity, truncation_test
from honest_alpha.strategies import (
    buy_and_hold,
    leaky_full_sample_zscore,
    leaky_peek,
    momentum,
    random_signal,
    sma_crossover,
)

HONEST = [sma_crossover(10, 50), sma_crossover(50, 200), momentum(20), momentum(250),
          random_signal(1), buy_and_hold()]
CHEATS = [leaky_peek(), leaky_full_sample_zscore(20), leaky_full_sample_zscore(50)]


@pytest.mark.parametrize("strategy", HONEST, ids=lambda s: s.name)
def test_honest_strategies_pass(strategy, random_walk):
    assert truncation_test(strategy, random_walk).passed


@pytest.mark.parametrize("strategy", CHEATS, ids=lambda s: s.name)
def test_cheating_strategies_are_caught(strategy, random_walk):
    res = truncation_test(strategy, random_walk)
    assert not res.passed
    assert res.n_mismatches > 0
    assert res.examples, "a failure should show an example of the changed signal"


def test_subtle_leak_needs_full_history_comparison(random_walk):
    """The z-score leak rarely flips the LAST signal, but flips past ones.

    A test that only compared the last value at each cut would usually miss it.
    """
    res = truncation_test(leaky_full_sample_zscore(50), random_walk, n_checks=20)
    assert not res.passed


def test_cheat_has_impossible_performance_and_delay_exposes_it(random_walk):
    d = delay_sensitivity(leaky_peek(), random_walk)
    assert d.sharpe_lag1 > 5  # impossible on a random walk
    assert d.suspicious
    honest = delay_sensitivity(sma_crossover(20, 100), random_walk)
    assert not honest.suspicious


def test_honest_strategies_pass_on_real_data(nifty):
    for s in [sma_crossover(50, 200), momentum(40)]:
        assert truncation_test(s, nifty).passed
