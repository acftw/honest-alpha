import json
from pathlib import Path

import pandas as pd
import pytest

from honest_alpha.audit import FAIL, PASS, AuditConfig, run_audit
from honest_alpha.costs import IndianEquityDeliveryCosts
from honest_alpha.data import synthetic_prices
from honest_alpha.engine import run_backtest
from honest_alpha.report import render_html, write_report
from honest_alpha.strategies import default_grid, leaky_peek, random_grid, sma_crossover
from honest_alpha.walkforward import walk_forward

NIFTY = str(Path(__file__).resolve().parents[1] / "data" / "nifty50.csv")


def _net(prices, strategies, costs=None):
    costs = costs or IndianEquityDeliveryCosts()
    return {s.name: run_backtest(prices, s(prices), costs, name=s.name) for s in strategies}


COSTS = IndianEquityDeliveryCosts()


def test_test_windows_always_come_after_their_training_windows(random_walk):
    strats = [sma_crossover(f, s) for f, s in [(5, 50), (20, 100), (50, 200)]]
    wf = walk_forward(random_walk, _net(random_walk, strats), COSTS, train_days=500,
                      test_days=250, start=200)
    for f in wf.folds:
        assert f.train_end < f.test_start
    starts = [f.test_start for f in wf.folds]
    ends = [f.test_end for f in wf.folds]
    assert all(e < s for e, s in zip(ends, starts[1:]))  # test windows don't overlap


def test_walk_forward_choices_ignore_the_future(random_walk):
    """Changing prices AFTER a fold's training window must not change that choice."""
    strats = [sma_crossover(f, s) for f, s in [(5, 50), (10, 100), (20, 100), (50, 200)]]
    wf_a = walk_forward(random_walk, _net(random_walk, strats), COSTS, train_days=500,
                        test_days=250, start=200)
    tampered = random_walk.copy()
    cut = 200 + 500 + 250  # end of the first test window
    tampered.iloc[cut:] = synthetic_prices(len(tampered) - cut, seed=99).values
    wf_b = walk_forward(tampered, _net(tampered, strats), COSTS, train_days=500,
                        test_days=250, start=200)
    assert wf_a.folds[0].chosen == wf_b.folds[0].chosen
    assert wf_a.folds[1].chosen == wf_b.folds[1].chosen  # 2nd fold trains before `cut`


def test_switching_strategies_is_charged(random_walk):
    strats = [sma_crossover(5, 50), sma_crossover(50, 200)]
    wf = walk_forward(random_walk, _net(random_walk, strats), COSTS, train_days=500,
                      test_days=250, start=200)
    assert wf.result.costs.sum() > 0
    assert wf.result.net_returns.index[0] == pd.Timestamp(wf.folds[0].test_start)


def test_audit_of_pure_noise_does_not_claim_skill(random_walk):
    """Known answer: 40 random strategies on a random walk have no skill."""
    rep = run_audit(random_walk, random_grid(40), config=AuditConfig(bootstrap_samples=500))
    checks = {c.name: c.status for c in rep.checks}
    assert checks["Selection luck (Deflated Sharpe)"] == FAIL
    assert checks["Lookahead bias"] == PASS


def test_leaky_strategies_are_quarantined_not_selected(random_walk):
    rep = run_audit(random_walk, default_grid() + [leaky_peek()],
                    config=AuditConfig(bootstrap_samples=500))
    assert "LEAKY_PEEK" in rep.quarantined
    assert rep.naive_choice != "LEAKY_PEEK"
    assert rep.quarantined["LEAKY_PEEK"]["fake_sharpe"] > 5
    assert rep.naive["sharpe"] < 2  # the fake Sharpe never reaches the results
    assert {c.name: c.status for c in rep.checks}["Lookahead bias"] == FAIL


def test_report_files_are_written_and_valid(nifty, tmp_path):
    rep = run_audit(nifty, default_grid()[:12], config=AuditConfig(bootstrap_samples=300))
    write_report(rep, tmp_path / "r.html", tmp_path / "r.json")
    data = json.loads((tmp_path / "r.json").read_text())  # strict JSON, no NaN
    assert data["walk_forward"]["folds"]
    html = (tmp_path / "r.html").read_text()
    assert "Backtest Integrity Report" in html and "<svg" in html
    assert html == render_html(rep)


def test_cli_audit_runs(tmp_path, capsys):
    from honest_alpha.cli import main

    out = tmp_path / "rep.html"
    assert main(["audit", "--csv", NIFTY, "--out", str(out)]) == 0
    assert out.exists()
    assert "honest out-of-sample Sharpe" in capsys.readouterr().out


@pytest.mark.parametrize("bad", [[sma_crossover(5, 50)], [sma_crossover(5, 50)] * 2])
def test_audit_rejects_too_few_or_duplicate_strategies(random_walk, bad):
    with pytest.raises(ValueError):
        run_audit(random_walk, bad)
