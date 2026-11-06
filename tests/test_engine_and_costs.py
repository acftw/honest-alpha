import numpy as np
import pandas as pd
import pytest

from honest_alpha.costs import IndianEquityDeliveryCosts, ZeroCosts
from honest_alpha.data import DataError, load_csv, synthetic_prices, validate_prices
from honest_alpha.engine import run_backtest


def _prices(values):
    return pd.Series(values, index=pd.bdate_range("2020-01-01", periods=len(values)), dtype=float)


def test_lag_zero_is_refused():
    p = _prices([100, 101, 102])
    with pytest.raises(ValueError, match="lookahead"):
        run_backtest(p, pd.Series(1.0, index=p.index), lag=0)


def test_signal_acts_on_the_next_day_only():
    # Price jumps +10% on day 2. A signal raised on day 2 must NOT capture it.
    p = _prices([100, 100, 110, 110])
    sig = pd.Series([0, 0, 1, 1], index=p.index, dtype=float)
    bt = run_backtest(p, sig, ZeroCosts())
    assert bt.gross_returns.iloc[2] == 0.0
    # A signal raised on day 1 captures day 2's move.
    sig_early = pd.Series([0, 1, 1, 1], index=p.index, dtype=float)
    bt2 = run_backtest(p, sig_early, ZeroCosts())
    assert bt2.gross_returns.iloc[2] == pytest.approx(0.10)


def test_cash_earns_nothing_and_pays_nothing(random_walk):
    bt = run_backtest(random_walk, pd.Series(0.0, index=random_walk.index),
                      IndianEquityDeliveryCosts())
    assert (bt.net_returns == 0).all()
    assert bt.n_trades == 0


def test_round_trip_costs_are_charged_exactly():
    costs = IndianEquityDeliveryCosts(capital_inr=1e7, dp_charge_inr=0.0)
    p = _prices([100] * 6)  # flat prices: any P&L is pure cost
    sig = pd.Series([1, 1, 0, 0, 0, 0], index=p.index, dtype=float)
    bt = run_backtest(p, sig, costs)
    assert bt.costs.iloc[1] == pytest.approx(costs.buy_rate())  # bought on day 1
    assert bt.costs.iloc[3] == pytest.approx(costs.sell_rate())  # sold on day 3
    assert bt.net_returns.sum() == pytest.approx(-costs.round_trip_rate())


def test_indian_delivery_rates_add_up():
    c = IndianEquityDeliveryCosts(slippage=0.0)
    gst = 0.18 * (0.0000307 + 0.000001)
    assert c.buy_rate() == pytest.approx(0.001 + 0.0000307 + 0.000001 + 0.00015 + gst)
    assert c.sell_rate() == pytest.approx(0.001 + 0.0000307 + 0.000001 + gst)
    assert c.buy_rate() > c.sell_rate()  # stamp duty is buy-side only


def test_dp_charge_applies_per_sell():
    c = IndianEquityDeliveryCosts(capital_inr=100_000, dp_charge_inr=15.34, slippage=0)
    change = pd.Series([1.0, -1.0])
    frac = c.cost_fraction(change)
    assert frac.iloc[1] == pytest.approx(c.sell_rate() + 15.34 / 100_000)


def test_data_validation_rejects_bad_series():
    idx = pd.DatetimeIndex(["2020-01-01", "2020-01-01"])
    with pytest.raises(DataError, match="Duplicate"):
        validate_prices(pd.Series([1.0, 2.0], index=idx))
    with pytest.raises(DataError, match="missing"):
        validate_prices(_prices([1.0, np.nan, 2.0]))
    with pytest.raises(DataError, match="positive"):
        validate_prices(_prices([1.0, -2.0]))


@pytest.mark.parametrize("fmt", ["%Y-%m-%d", "%d-%m-%Y", "%d-%b-%Y", "%d/%m/%Y", "%m/%d/%Y"])
@pytest.mark.parametrize("newest_first", [False, True])
def test_csv_dates_in_common_indian_and_us_formats(tmp_path, fmt, newest_first):
    dates = pd.bdate_range("2024-01-01", periods=300)
    df = pd.DataFrame({"Date": dates.strftime(fmt),
                       "Close": [f"{23000 + i:,.2f}" for i in range(300)]})  # "23,000.00"
    if newest_first:  # NSE downloads are often newest-first
        df = df.iloc[::-1]
    path = tmp_path / "p.csv"
    df.to_csv(path, index=False)
    s = load_csv(path)
    assert list(s.index) == list(dates)
    assert s.iloc[0] == 23000 and s.iloc[-1] == 23299


def test_short_year_first_files_are_never_called_ambiguous(tmp_path):
    path = tmp_path / "iso.csv"
    pd.DataFrame({"Date": ["2025-01-02", "2025-01-03"], "Close": [1.0, 2.0]}).to_csv(
        path, index=False)
    assert list(load_csv(path).index) == [pd.Timestamp("2025-01-02"), pd.Timestamp("2025-01-03")]


def test_ambiguous_dates_are_refused_not_guessed(tmp_path):
    # Both day-first and month-first readings are valid AND in time order.
    path = tmp_path / "amb.csv"
    pd.DataFrame({"Date": ["01-02-2025", "03-04-2025", "05-06-2025"],
                  "Close": [1.0, 2.0, 3.0]}).to_csv(path, index=False)
    with pytest.raises(DataError, match="ambiguous"):
        load_csv(path)
    assert load_csv(path, dayfirst=True).index[0] == pd.Timestamp("2025-02-01")
    assert load_csv(path, dayfirst=False).index[0] == pd.Timestamp("2025-01-02")


def test_synthetic_prices_are_reproducible():
    a = synthetic_prices(seed=3)
    b = synthetic_prices(seed=3)
    assert a.equals(b)
    assert (a > 0).all()
