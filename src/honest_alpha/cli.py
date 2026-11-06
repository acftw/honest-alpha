"""Command-line interface.

    honest-alpha audit --csv data/nifty50.csv --out report.html --json results.json
    honest-alpha audit --csv mcx_copper.csv --price-col Close --name "MCX Copper"
    honest-alpha leak-demo
    honest-alpha landscape --csv data/nifty50.csv --name "NIFTY 50" --out landscape.html
    honest-alpha survivorship --out survivorship.html --json survivorship.json
"""

from __future__ import annotations

import argparse
import sys

from .audit import AuditConfig, run_audit
from .costs import IndianEquityDeliveryCosts, ZeroCosts
from .data import load_csv
from .report import write_report
from .strategies import default_grid, leaky_full_sample_zscore, leaky_peek


def _print_report(rep) -> None:
    print(f"\n{rep.dataset}: {rep.period[0]} to {rep.period[1]}, {rep.n_strategies} strategies")
    print(f"\n  {rep.headline}\n")
    for c in rep.checks:
        print(f"  [{c.status:4s}] {c.name}")
        print(f"         {c.detail}")
    print()


def _cmd_audit(args) -> int:
    prices = load_csv(args.csv, price_col=args.price_col, date_col=args.date_col,
                      name=args.name, dayfirst=args.dayfirst)
    costs = ZeroCosts() if args.no_costs else IndianEquityDeliveryCosts(
        slippage=args.slippage_bps / 10_000, capital_inr=args.capital
    )
    strategies = default_grid()
    if args.with_leaks:
        strategies += [leaky_peek(), leaky_full_sample_zscore()]
    cfg = AuditConfig(train_days=args.train_days, test_days=args.test_days,
                      pbo_splits=args.pbo_splits, seed=args.seed)
    rep = run_audit(prices, strategies, costs, cfg, dataset=args.name or prices.name)
    _print_report(rep)
    write_report(rep, args.out, args.json)
    for path in (args.out, args.json):
        if path:
            print(f"  wrote {path}")
    return 0


def _cmd_landscape(args) -> int:
    from .landscape import compute_landscape, write_landscape

    prices = load_csv(args.csv, price_col=args.price_col, date_col=args.date_col,
                      name=args.name, dayfirst=args.dayfirst)
    data = compute_landscape(prices, capital_inr=args.capital, dataset=args.name or prices.name)
    write_landscape(data, args.out)
    print(f"\n  {data['n_strategies']} strategies mapped over {data['periods'][0]['label']}.")
    print(f"  wrote {args.out} (open it in a browser; the 3D chart needs an internet connection)\n")
    return 0


def _cmd_survivorship(args) -> int:
    from .survivorship import run_study
    from .survivorship_report import write_study

    r = run_study(cost_model=IndianEquityDeliveryCosts(slippage=args.slippage_bps / 10_000,
                                                      capital_inr=args.capital),
                  cash_interest=not args.no_cash_interest)
    b, t = r.benchmarks, r.strategies
    print(f"\n  NIFTY 50, {r.period[0]} to {r.period[1]}, {r.n_strategies} strategy settings\n")
    print(f"  Buy-and-hold, today's 50 stocks:       {b['survivor_buy_hold_gross']['cagr']:6.1%} a year")
    print(f"  Buy-and-hold, stocks really in index:  {b['pit_buy_hold_gross']['cagr']:6.1%} a year"
          f"   (survivorship bias {b['survivorship_bias_cagr'] * 100:+.1f} pts)")
    print(f"  Settings beating buy-and-hold after fees: {int(t.beats_buy_hold_cagr.sum())} of {len(t)} on return,"
          f" {int(t.beats_buy_hold_sharpe.sum())} on Sharpe")
    n = t.loc[r.naive_choice]
    print(f"  Best-looking setting ({r.naive_choice}): {n.survivor_gross_cagr:.1%} -> {n.pit_net_cagr:.1%} honest")
    print(f"  Walk-forward selection: {r.walk_forward['cagr']:.1%} a year\n")
    write_study(r, args.out, args.json)
    for path in (args.out, args.json):
        if path:
            print(f"  wrote {path}")
    return 0


def _cmd_leak_demo(args) -> int:
    from .data import synthetic_prices
    from .engine import run_backtest
    from .lookahead import truncation_test
    from .metrics import cagr, sharpe_annual
    from .strategies import sma_crossover

    p = synthetic_prices(n=2520, seed=args.seed)
    print("\nRandom-walk prices: nothing is predictable, so any edge is fake.\n")
    for s in (sma_crossover(20, 100), leaky_peek(), leaky_full_sample_zscore()):
        r = run_backtest(p, s(p)).net_returns.iloc[s.warmup:]
        t = truncation_test(s, p)
        verdict = "honest" if t.passed else f"LEAK DETECTED ({t.n_mismatches} changed signals)"
        print(f"  {s.name:18s} Sharpe {sharpe_annual(r):6.2f}  CAGR {cagr(r):8.1%}  -> {verdict}")
    print()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="honest-alpha", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("audit", help="audit the default strategy grid on a price CSV")
    a.add_argument("--csv", required=True)
    a.add_argument("--price-col", default="Close")
    a.add_argument("--date-col", default="Date")
    a.add_argument("--name", default=None)
    order = a.add_mutually_exclusive_group()
    order.add_argument("--dayfirst", dest="dayfirst", action="store_const", const=True,
                       default=None, help="dates are DD-MM-YYYY (NSE/MCX downloads)")
    order.add_argument("--monthfirst", dest="dayfirst", action="store_const", const=False,
                       help="dates are MM-DD-YYYY")
    a.add_argument("--out", default="report.html", help="HTML report path ('' to skip)")
    a.add_argument("--json", default=None, help="also write raw results as JSON")
    a.add_argument("--slippage-bps", type=float, default=5.0, help="slippage per side, bps")
    a.add_argument("--capital", type=float, default=1_000_000, help="account size in INR")
    a.add_argument("--no-costs", action="store_true", help="ignore costs (not recommended)")
    a.add_argument("--with-leaks", action="store_true", help="add 2 cheating strategies")
    a.add_argument("--train-days", type=int, default=756)
    a.add_argument("--test-days", type=int, default=252)
    a.add_argument("--pbo-splits", type=int, default=10)
    a.add_argument("--seed", type=int, default=7)
    a.set_defaults(func=_cmd_audit)

    ls = sub.add_parser("landscape", help="interactive 3D map of results across settings")
    ls.add_argument("--csv", required=True)
    ls.add_argument("--price-col", default="Close")
    ls.add_argument("--date-col", default="Date")
    ls.add_argument("--name", default=None)
    lorder = ls.add_mutually_exclusive_group()
    lorder.add_argument("--dayfirst", dest="dayfirst", action="store_const", const=True,
                        default=None, help="dates are DD-MM-YYYY")
    lorder.add_argument("--monthfirst", dest="dayfirst", action="store_const", const=False,
                        help="dates are MM-DD-YYYY")
    ls.add_argument("--capital", type=float, default=1_000_000, help="account size in INR")
    ls.add_argument("--out", default="landscape.html")
    ls.set_defaults(func=_cmd_landscape)

    sv = sub.add_parser("survivorship", help="survivorship study of retail strategies on NIFTY 50")
    sv.add_argument("--out", default="survivorship.html")
    sv.add_argument("--json", default=None)
    sv.add_argument("--slippage-bps", type=float, default=5.0)
    sv.add_argument("--capital", type=float, default=1_000_000)
    sv.add_argument("--no-cash-interest", action="store_true", help="idle cash earns nothing")
    sv.set_defaults(func=_cmd_survivorship)

    d = sub.add_parser("leak-demo", help="show the lookahead detector on random data")
    d.add_argument("--seed", type=int, default=1)
    d.set_defaults(func=_cmd_leak_demo)

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, OSError) as exc:  # DataError is a ValueError
        print(f"honest-alpha: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
