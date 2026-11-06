import json
import re
from pathlib import Path

import pytest

from honest_alpha import metrics
from honest_alpha.costs import IndianEquityDeliveryCosts
from honest_alpha.data import synthetic_prices
from honest_alpha.engine import run_backtest
from honest_alpha.landscape import compute_landscape, render_landscape_html
from honest_alpha.strategies import sma_crossover

NIFTY = str(Path(__file__).resolve().parents[1] / "data" / "nifty50.csv")

FAST, SLOW = (5, 20, 60), (40, 100, 150)


@pytest.fixture(scope="module")
def land(random_walk):
    return compute_landscape(random_walk, fast=FAST, slow=SLOW, dataset="Random walk")


def test_grid_shape_and_empty_corner(land):
    for z in (land["grid"]["sharpe"][0][0], land["grid"]["trades"][1]):
        assert len(z) == len(SLOW) and all(len(row) == len(FAST) for row in z)
        for i, s in enumerate(SLOW):
            for j, f in enumerate(FAST):
                assert (z[i][j] is None) == (f >= s)
    assert land["n_strategies"] == sum(f < s for f in FAST for s in SLOW)


def test_cells_match_a_direct_backtest(land, random_walk):
    """Known answer: one cell must equal running that strategy through the engine."""
    k = land["fees"].index({"bps": 5, "label": "Taxes and charges + 5 bps slippage"})
    f, s = 20, 100
    i, j = SLOW.index(s), FAST.index(f)
    net = run_backtest(random_walk, sma_crossover(f, s)(random_walk),
                       IndianEquityDeliveryCosts(slippage=0.0005)).net_returns.iloc[max(SLOW):]
    assert land["grid"]["sharpe"][k][0][i][j] == pytest.approx(metrics.sharpe_annual(net), abs=1e-5)
    assert land["grid"]["cagr"][k][0][i][j] == pytest.approx(metrics.cagr(net), abs=1e-5)


def test_more_fees_never_raise_returns(land):
    cagr = land["grid"]["cagr"]
    for k in range(1, len(land["fees"])):
        for p in range(3):
            for row_lo, row_hi in zip(cagr[k][p], cagr[k - 1][p]):
                for lo, hi in zip(row_lo, row_hi):
                    if lo is not None:
                        assert lo <= hi + 1e-12


def test_periods_split_the_window_in_two(land, random_walk):
    full, a, b = land["periods"]
    assert full["start"] == a["start"] and full["end"] == b["end"]
    assert a["end"] < b["start"]
    assert a["days"] + b["days"] == full["days"] == len(random_walk) - max(SLOW)


def test_too_little_data_is_refused():
    with pytest.raises(ValueError, match="Need at least"):
        compute_landscape(synthetic_prices(n=500), fast=FAST, slow=SLOW)


def test_html_is_valid_and_self_describing(land):
    page = render_landscape_html(land)
    assert page.startswith("<!doctype html>")
    assert "<title>Random walk Strategy Landscape</title>" in page
    assert re.search(r"plotly\.js-dist-min@\d+\.\d+\.\d+/plotly\.min\.js", page)  # pinned
    raw = re.search(r'<script id="landscape-data" type="application/json">(.*?)</script>',
                    page, re.DOTALL).group(1)
    assert json.loads(raw)["n_strategies"] == land["n_strategies"]  # strict JSON, no NaN
    fragment = render_landscape_html(land, standalone=False)
    assert "<html" not in fragment and fragment.startswith("<title>")


def test_cli_landscape(tmp_path, capsys):
    from honest_alpha.cli import main

    out = tmp_path / "land.html"
    assert main(["landscape", "--csv", NIFTY, "--name", "NIFTY 50",
                 "--out", str(out)]) == 0
    assert out.exists() and "419 strategies mapped" in capsys.readouterr().out
