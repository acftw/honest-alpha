import json

import numpy as np
import pandas as pd
import pytest

from honest_alpha.data import synthetic_prices
from honest_alpha.retail import (
    PanelStrategy,
    hold_between,
    panel_truncation_test,
    retail_grid,
    rsi,
    supertrend_direction,
)
from honest_alpha.universe import Panel


def _panel(n=700, k=4, seed=0) -> Panel:
    cols = {f"S{i}": synthetic_prices(n=n, seed=seed + i, daily_vol=0.015) for i in range(k)}
    c = pd.DataFrame(cols)
    rng = np.random.default_rng(seed)
    spread = 1 + np.abs(rng.normal(0, 0.006, c.shape))
    h, lo = c * spread, c / spread
    o = c.shift(1).fillna(c)
    c.iloc[:120, 0] = np.nan  # one stock lists late
    for x in (h, lo, o):
        x.iloc[:120, 0] = np.nan
    return Panel(o, h, lo, c)


@pytest.fixture(scope="module")
def small():
    return _panel()


@pytest.mark.parametrize("strategy", retail_grid(), ids=lambda s: s.name)
def test_every_retail_strategy_is_free_of_lookahead(strategy, small):
    assert panel_truncation_test(strategy, small, n_checks=5) == 0


def test_a_planted_leak_is_caught(small):
    leak = PanelStrategy("peek", "test", lambda p: (p.close.shift(-1) > p.close).astype(float), 0)
    assert panel_truncation_test(leak, small, n_checks=5) > 0


def test_signals_are_zero_before_a_stock_lists(small):
    for s in retail_grid():
        assert (s(small).iloc[:120, 0] == 0).all()


def test_rsi_known_values():
    up = pd.DataFrame({"x": np.arange(1, 60, dtype=float)})
    assert rsi(up, 14).iloc[-1, 0] == pytest.approx(100.0)
    # Alternating +1/-1, ending on a rise: Wilder smoothing (alpha = 1/14) settles
    # at average gain 14/27 and average loss 13/27, so RSI = 100 * 14/27.
    zig = pd.DataFrame({"x": [10.0, 11.0] * 200})
    assert rsi(zig, 14).iloc[-1, 0] == pytest.approx(100 * 14 / 27, abs=1e-6)


def test_supertrend_follows_clear_trends():
    t = np.arange(300, dtype=float)
    up = pd.DataFrame({"u": 100 + t, "d": 400 - t})
    p = Panel(up, up * 1.002, up * 0.998, up)
    st = supertrend_direction(p, 10, 3)
    assert st["u"].iloc[50:].eq(1).all() and st["d"].iloc[50:].eq(0).all()


def test_exit_wins_when_entry_and_exit_fire_together():
    e = pd.DataFrame({"a": [True, False, True, False]})
    x = pd.DataFrame({"a": [False, False, True, True]})
    assert hold_between(e, x)["a"].tolist() == [1.0, 1.0, 0.0, 0.0]


# ------------------------------------------------------------------ study ----
@pytest.fixture(scope="module")
def study():
    from honest_alpha.survivorship import run_study
    return run_study()


def test_study_finds_survivorship_bias_and_reports_cleanly(study):
    b = study.benchmarks
    assert b["survivor_buy_hold_gross"]["cagr"] > b["pit_buy_hold_gross"]["cagr"]
    assert 0.9 < b["nifty_index_overlap"]["pit_daily_corr"] < 1.0
    assert len(study.strategies) == 28
    json.dumps(study.to_dict(), allow_nan=False)  # strict JSON


def test_walk_forward_years_are_in_order_and_use_only_the_past(study):
    folds = study.walk_forward["folds"]
    for f in folds:
        train_end, test_start = f["train"].split(" to ")[1], f["test"].split(" to ")[0]
        assert train_end < test_start
    assert [f["test"] for f in folds] == sorted(f["test"] for f in folds)


def test_fees_never_raise_returns(study):
    t = study.strategies
    assert (t.pit_net_cagr <= t.pit_gross_cagr + 1e-12).all()
