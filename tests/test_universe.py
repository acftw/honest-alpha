"""Known-answer tests for the multi-stock engine, the membership log and the data."""

import numpy as np
import pandas as pd
import pytest

from honest_alpha.costs import IndianEquityDeliveryCosts, ZeroCosts
from honest_alpha.data import synthetic_prices
from honest_alpha.engine import run_backtest
from honest_alpha.metrics import cagr
from honest_alpha.retail import buy_and_hold
from honest_alpha.universe import (
    Panel,
    cash_rate_daily,
    load_panel,
    point_in_time_members,
    returns_from_weights,
    slot_weights,
    survivor_members,
    universe_backtest,
)


@pytest.fixture(scope="module")
def panel():
    return load_panel()


@pytest.fixture(scope="module")
def pit(panel):
    return point_in_time_members(panel.dates, panel.symbols)


def _one_stock_panel(prices: pd.Series) -> Panel:
    df = prices.to_frame("X")
    return Panel(df, df, df, df)


# ---------------------------------------------------------------- engine ----
def test_one_stock_universe_equals_single_asset_engine():
    """Known answer: a universe of one stock must reproduce run_backtest exactly."""
    p = synthetic_prices(n=600, seed=3)
    sig = (p > p.rolling(50).mean()).astype(float)
    costs = IndianEquityDeliveryCosts(capital_inr=200_000)
    single = run_backtest(p, sig, costs)
    mask = pd.DataFrame(True, index=p.index, columns=["X"])
    multi = universe_backtest(p.to_frame("X"), sig.to_frame("X"), mask, costs)
    assert np.allclose(multi.net.to_numpy(), single.net_returns.to_numpy(), atol=1e-12)
    assert np.allclose(multi.costs.to_numpy(), single.costs.to_numpy(), atol=1e-12)


def test_slots_split_capital_equally_and_cash_is_idle():
    idx = pd.bdate_range("2024-01-01", periods=4)
    close = pd.DataFrame({"A": [100, 110, 121, 121], "B": [100, 100, 100, 100.0]}, index=idx)
    sig = pd.DataFrame({"A": 1.0, "B": 0.0}, index=idx)
    mask = pd.DataFrame(True, index=idx, columns=["A", "B"])
    w = slot_weights(close, sig, mask)
    assert w.iloc[1:].to_dict("list") == {"A": [0.5, 0.5, 0.5], "B": [0.0, 0.0, 0.0]}
    r = returns_from_weights(close, w, ZeroCosts()).net
    assert r.iloc[1] == pytest.approx(0.05)  # half the capital in a stock that rose 10%


def test_cash_earns_the_repo_rate(panel):
    cash = cash_rate_daily(panel.dates)
    flat = pd.DataFrame(0.0, index=panel.dates, columns=panel.symbols)
    r = returns_from_weights(panel.close, flat, ZeroCosts(), cash).net.loc["2023-03-01":"2024-02-29"]
    # Close of 28 Feb 2023 to close of 29 Feb 2024 is 366 calendar days at a 6.50% repo rate.
    assert (1 + r).prod() == pytest.approx(1.065 ** (366 / 365.25), rel=1e-12)
    assert cagr(r) == pytest.approx(0.065, abs=2e-4)
    full = pd.DataFrame(1.0, index=panel.dates, columns=["RELIANCE"])
    rr = returns_from_weights(panel.close[["RELIANCE"]], full, ZeroCosts(), cash).net
    plain = returns_from_weights(panel.close[["RELIANCE"]], full, ZeroCosts()).net
    assert np.allclose(rr, plain)  # fully invested earns no cash interest


def test_index_changes_are_charged_as_trades(panel, pit):
    hold = buy_and_hold()(panel)
    res = universe_backtest(panel.close, hold, pit, IndianEquityDeliveryCosts())
    on_change = res.costs.loc["2026-09-30"]  # BSE in, Wipro out
    assert on_change > 0
    quiet = res.costs.loc["2026-08-03":"2026-08-28"]
    assert (quiet == 0).all()


# ------------------------------------------------------------ membership ----
def test_membership_is_50_except_51_in_2016_17(pit):
    n = pit.loc["2016-04-01":].sum(axis=1)
    assert set(n.unique()) == {50, 51}
    assert n.loc["2016-04-01":"2017-09-28"].eq(51).all()
    assert n.loc["2017-09-29":].eq(50).all()


@pytest.mark.parametrize("symbol, last_in, first_out", [
    ("HDFC", "2023-07-12", "2023-07-13"),  # merged into HDFC Bank
    ("YESBANK", "2020-03-18", "2020-03-19"),
    ("WIPRO", "2026-09-29", "2026-09-30"),
    ("TATAMTRDVR", "2017-09-28", "2017-09-29"),
])
def test_known_removals(pit, symbol, last_in, first_out):
    assert pit.loc[last_in, symbol] and not pit.loc[first_out, symbol]


def test_known_additions(pit):
    assert not pit.loc["2026-09-29", "BSE"] and pit.loc["2026-09-30", "BSE"]
    assert not pit.loc["2022-09-29", "ADANIENT"] and pit.loc["2022-09-30", "ADANIENT"]


def test_survivor_universe_uses_todays_members_back_in_time(panel, pit):
    sur = survivor_members(panel)
    assert sur.loc["2019-01-01", "BSE"] and not pit.loc["2019-01-01", "BSE"]
    assert not sur.loc["2019-01-01", "YESBANK"] and pit.loc["2019-01-01", "YESBANK"]
    assert sur.loc["2026-10-23"].sum() == 50


def test_inconsistent_change_log_is_refused(panel, tmp_path):
    bad = tmp_path / "changes.csv"
    bad.write_text("effective_date,added,removed,sources\n2020-01-01,RELIANCE,TCS,x\n")
    with pytest.raises(ValueError, match="Inconsistent"):
        point_in_time_members(panel.dates, panel.symbols, changes=bad)


# ------------------------------------------------------------------ data ----
def test_every_member_has_a_price_on_every_member_day(panel, pit):
    missing = pit & panel.close.isna()
    assert int(missing.loc["2016-04-01":].sum().sum()) == 0


@pytest.mark.parametrize("symbol, ex_date", [
    ("RELIANCE", "2023-07-20"), ("TATAMOTORS", "2025-10-14"), ("ITC", "2025-01-06"),
    ("GRASIM", "2017-07-19"), ("HINDUNILVR", "2025-12-05"), ("BHARTIARTL", "2019-04-23"),
])
def test_corporate_actions_no_longer_look_like_crashes(panel, symbol, ex_date):
    c = panel.close[symbol]
    i = c.index.get_loc(pd.Timestamp(ex_date))
    assert abs(c.iloc[i] / c.iloc[i - 1] - 1) < 0.05


def test_missing_source_day_is_dropped_for_everyone(panel):
    assert pd.Timestamp("2022-05-11") not in panel.dates


def test_yearly_return_uses_calendar_time():
    """NSE trades ~247 days a year: CAGR must follow the calendar, not a 252-day year."""
    idx = pd.bdate_range("2020-01-01", "2029-12-31")[::2]  # ~130 trading days a year
    r = pd.Series((1.10 ** (1 / 130.4)) - 1, index=idx)
    assert cagr(r) == pytest.approx(0.10, abs=2e-3)
    assert cagr(r.to_numpy()) > 0.15  # undated: assumes 252 a year, so it overstates
