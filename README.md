# honest-alpha

[![CI](https://github.com/acftw/honest-alpha/actions/workflows/ci.yml/badge.svg)](https://github.com/acftw/honest-alpha/actions)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)
![Tests: 119](https://img.shields.io/badge/tests-119%20passing-brightgreen.svg)
![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)

**A backtest auditor for Indian markets.** Give it a price series and a set of trading
strategies. It tells you how much of the backtest's performance is real, and how much
comes from lookahead bias, missing transaction costs, selection luck and overfitting.

It also includes a **[survivorship study of the NIFTY 50](#flagship-study-survivorship-bias-in-nifty-50-backtests)**:
a rebuild of which stocks were really in the index on every day since 2016, used to
measure how much the usual "today's 50 stocks" shortcut inflates 28 popular retail
strategy settings.

**Open the reports in your browser:**
[Survivorship study](https://acftw.github.io/honest-alpha/examples/output/survivorship_study.html) ·
[3D strategy landscape](https://acftw.github.io/honest-alpha/examples/output/nifty50_landscape.html) ·
[Backtest audit report](https://acftw.github.io/honest-alpha/examples/output/nifty50_report.html)

```text
$ honest-alpha audit --csv data/nifty50.csv --name "NIFTY 50" --with-leaks

  Best backtest Sharpe 0.88 -> honest out-of-sample Sharpe 0.62

  [FAIL] Lookahead bias                        2 strategies quarantined (one showed a fake Sharpe of 8.84)
  [PASS] Transaction costs                     Sharpe 0.88 -> 0.69; charges = 42% of capital over 17 years
  [PASS] Selection luck (Deflated Sharpe)      98% probability of real skill after 69 tries
  [WARN] Backtest overfitting (PBO)            in-sample winner fell below the median in 43% of 252 splits
  [PASS] Out-of-sample performance             walk-forward Sharpe 0.62, 95% CI 0.09 to 1.15
  [FAIL] Beats doing nothing (buy-and-hold)    6.1%/yr vs 11.3%/yr for simply holding the index
```

---

## Flagship study: survivorship bias in NIFTY 50 backtests

Most stock backtests "on the Nifty 50" use today's 50 stocks for the whole history. That
assumes you knew in 2016 which stocks would still be in the index in 2026. This study
rebuilds the index as it really was on every trading day from April 2016 to October 2026
(19 index changes, 78 stocks, including merged, renamed and demoted ones such as HDFC Ltd,
Yes Bank and Zomato) and runs the same tests both ways.

```text
$ honest-alpha survivorship

  NIFTY 50, 2016-04-01 to 2026-10-23, 28 strategy settings

  Buy-and-hold, today's 50 stocks:        19.1% a year
  Buy-and-hold, stocks really in index:   11.9% a year   (survivorship bias +7.2 pts)
  Settings beating buy-and-hold after fees: 0 of 28 on return, 1 on Sharpe
  Best-looking setting (Price above SMA 50): 16.5% -> 7.5% honest
  Walk-forward selection: 4.6% a year
```

![Growth of ₹1, today's 50 stocks vs the stocks actually in the index](docs/img/survivorship_growth.png)

**Findings**

1. **The shortcut alone adds 7.2 percentage points a year** to equal-weight buy-and-hold,
   and the gap was positive in every calendar year from 2016 to 2026. Today's members
   returned 45% a year in the years *before* they joined the index; stocks that later
   left returned −0.7% a year while they were in it. In the year before each change,
   added stocks had risen a median of 49% and removed stocks had fallen 16%.
2. **On today's 50 stocks without fees, 24 of 28 settings** (Supertrend, EMA and SMA
   crossovers, RSI, MACD, Bollinger, breakouts, trend filters) have a better Sharpe ratio
   than honest buy-and-hold. **Tested honestly, after Indian delivery charges, 1 of 28
   does, and none earns more.**
3. **Picking the setting with the best past 3 years**, each year from 2019, earned
   4.6% a year: below cash at the repo rate and far below buy-and-hold (12.2%).

![Every strategy setting, three ways](docs/img/survivorship_strategies.png)

The rebuilt index is checked three ways: every change has two independent sources, the
walk-back from today gives 50 members on every day (51 in 2016–17, as NSE announced),
and an equal-weight portfolio of the rebuilt members has a 0.955 daily correlation with
the real NIFTY 50. The headline numbers, one strategy coded from scratch, and the Deflated
Sharpe ratio were also recomputed by a separate script that does not use the project's
code; all matched to within 0.01 percentage points.

- Full report with every chart: [`examples/output/survivorship_study.html`](examples/output/survivorship_study.html)
- Research note: [`docs/research/survivorship-study.md`](docs/research/survivorship-study.md)
- How the universe was built: [ADR 004](docs/decisions/004-point-in-time-universe.md)

## The problem

Most backtests look better than the strategy will ever perform with real money. Four
mistakes cause almost all of the gap:

| Mistake | What goes wrong | Example |
|---|---|---|
| **Lookahead bias** | The strategy uses data it could not have had at the time | `pct_change().shift(-1)`, or normalising with the mean of the *whole* series |
| **Ignoring costs** | Indian delivery trades pay STT, stamp duty, exchange fees, GST, DP charges and slippage | A strategy trading 130 round trips pays ~42% of capital in charges over 17 years |
| **Selection luck** | Try 69 parameter combinations, report the best one | The best of many zero-skill strategies always looks skilled |
| **Overfitting** | The parameters that fit the past best are fitted to its noise | The past winner keeps losing in the next period |

`honest-alpha` measures each one separately, so you can see where the performance went.

## Results on NIFTY 50 (Sept 2008 to April 2026)

69 honest strategies (62 moving-average crossovers and 7 momentum rules, all long-only),
plus 2 deliberately broken ones, on 17.5 years of daily NIFTY 50 closes.

| Step | Sharpe | CAGR | Max drawdown |
|---|---:|---:|---:|
| Best backtest, chosen with hindsight, no costs (`MOM(40)`) | 0.88 | 10.5% | −24% |
| Same strategy after Indian delivery costs | 0.69 | 7.9% | −27% |
| **Walk-forward: picked each year from the prior 3 years, after costs** | **0.62** | **6.1%** | **−21%** |
| Buy-and-hold NIFTY 50, same out-of-sample years | 0.76 | 11.3% | −38% |

![Out-of-sample growth of ₹1](docs/img/out_of_sample.png)

**What this shows:**

1. **Costs are not a rounding error.** At a 0.32% round trip, a strategy making about 7–8
   round trips a year loses about a fifth of its Sharpe ratio.
2. **The edge is probably real but small.** The Deflated Sharpe Ratio puts the chance that
   the after-cost Sharpe of 0.69 is more than luck at 98%. That figure depends on how the
   luck threshold is estimated (see limitation 4: it ranges from 68% to 99%). Trend
   filters on an index do avoid part of large crashes (max drawdown −21% vs −38%).
3. **Choosing the past winner does not work well.** In 7 of the 14 walk-forward years, the
   strategy that looked best over the previous 3 years lost money in the next year. Across
   252 train/test splits, the slope of out-of-sample vs in-sample Sharpe is **−0.76**: the
   better a strategy looked in-sample, the *worse* it tended to do afterwards.
4. **It does not beat doing nothing.** Out of sample, simply holding the index earned
   almost twice the annual return, with a higher Sharpe ratio.

## The strategy landscape in 3D

`honest-alpha landscape` maps 419 moving-average strategies, SMA(fast, slow) for every fast
length from 5 to 100 days and slow length from 20 to 260 days, as an interactive 3D surface.
The two floor axes are the settings, the height is the result, and a grey sheet marks
buy-and-hold. You can change the measure (Sharpe ratio, yearly return, worst fall, trades
per year), the fee level and the years.

![3D strategy landscape, second half of history](docs/img/landscape.png)

Splitting history in half shows overfitting directly. After costs, the best settings for
2008–2017 were **SMA(100, 210)**, with a Sharpe ratio of **0.91**. Over 2017–2026 the same
settings scored **0.22** and ranked **359th of 419**. The correlation between the two halves'
Sharpe ratios across all 419 settings is **−0.37**: settings that looked better in the first
half did worse in the second.

```bash
honest-alpha landscape --csv data/nifty50.csv --name "NIFTY 50" --out landscape.html
```

The page is a single HTML file. The 3D chart loads Plotly from a CDN, so viewing it needs an
internet connection. A pre-built copy is in
[`examples/output/nifty50_landscape.html`](examples/output/nifty50_landscape.html).

## The full report

The full report, with every chart and table, is in
[`examples/output/nifty50_report.html`](examples/output/nifty50_report.html). Download it
and open it in a browser.

![Report verdict](docs/img/report_verdict.png)

## How it works

```mermaid
flowchart TD
    P[Price CSV] --> V[Validate: sorted, unique, positive, no gaps filled]
    V --> S[Run every strategy -> signals]
    S --> T{Truncation test:<br/>does any past signal change<br/>when future data is added?}
    T -- yes --> Q[Quarantine: report fake Sharpe,<br/>exclude from everything else]
    T -- no --> B[Backtest with lag = 1<br/>gross and after Indian costs]
    B --> N[Naive: best Sharpe, no costs]
    B --> C[Same strategy, after costs]
    B --> D[Deflated Sharpe over all N trials]
    B --> O[PBO via CSCV over 252 splits]
    B --> W[Walk-forward: 3y train -> 1y test,<br/>stitched positions re-costed]
    W --> CI[Block bootstrap CI]
    N & C & D & O & CI --> R[Verdict + HTML report + JSON]
```

### The checks

**1. Lookahead: the truncation test** ([`lookahead.py`](src/honest_alpha/lookahead.py))
An honest signal for date *t* must be identical whether the strategy sees data up to *t* or
data up to today. The auditor cuts the data at 15 dates. For each cut it compares the
**entire** signal history before the cut with the full-data run. Any difference proves the
strategy used the future. The test is deterministic and needs no statistical threshold.
All 69 honest strategies pass it; both planted cheats fail it.

> The first version only compared the *last* signal at each cut. It missed the
> `LEAKY_ZSCORE` strategy, whose leak (full-sample mean) flips only a few signals near the
> threshold. Comparing the whole history catches it: in the NIFTY audit, 440 past
> signals changed across the 15 cuts.
> See [ADR 001](docs/decisions/001-lookahead-detection.md).

A second, heuristic check trades one extra day late. Real signals lose a little. A signal
that secretly knew tomorrow loses almost everything (Sharpe 8.84 → 0.88 for `LEAKY_PEEK`).

**2. Indian transaction costs** ([`costs.py`](src/honest_alpha/costs.py))
NSE equity delivery, checked in Nov 2026 against NSE circular NSE/FA/73061 (transaction charges from 1 Mar 2026), NSE's page on STT and levies, and Zerodha's published charges:

| Charge | Buy | Sell |
|---|---:|---:|
| STT | 0.100% | 0.100% |
| Stamp duty | 0.015% | — |
| NSE transaction charge (₹307/crore) | 0.00307% | 0.00307% |
| SEBI fee (₹10/crore) | 0.0001% | 0.0001% |
| GST (18% of exchange + SEBI) | 0.0006% | 0.0006% |
| Slippage (assumption, configurable) | 0.05% | 0.05% |
| DP charge (Zerodha, incl. GST; varies by broker) | — | ₹15.34 per sell |
| **Total** | **0.169%** | **0.154% + DP** |

**3. Selection luck: the Deflated Sharpe Ratio** ([`metrics.py`](src/honest_alpha/metrics.py))
Bailey & López de Prado (2014). It works out the Sharpe ratio that the *best* of N
zero-skill strategies would show by luck (the "False Strategy Theorem"). It then computes
the probability that the chosen strategy beats that threshold, corrected for sample length,
skewness and fat tails.

**4. Overfitting: Probability of Backtest Overfitting** ([`overfitting.py`](src/honest_alpha/overfitting.py))
Bailey, Borwein, López de Prado & Zhu (2017). History is cut into 10 blocks. For each of the
C(10,5) = 252 ways to pick half the blocks for training, the best training strategy is
ranked on the other half. PBO is the share of splits where it falls below the median.
The computation uses per-block sufficient statistics, so all 252 splits take milliseconds.

**5. Walk-forward validation** ([`walkforward.py`](src/honest_alpha/walkforward.py))
Rolling 3-year train and 1-year test windows. The chosen positions from each test year are
stitched together, and costs are recomputed on the stitched series, so switching
strategies between years is charged. A circular block bootstrap (21-day blocks, 2,000
resamples) gives a confidence interval for the out-of-sample Sharpe ratio.

## Quickstart

```bash
git clone https://github.com/acftw/honest-alpha.git
cd honest-alpha
python -m venv .venv
source .venv/bin/activate           # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

honest-alpha audit --csv data/nifty50.csv --name "NIFTY 50" --out report.html --json results.json
honest-alpha leak-demo              # watch the detector catch two cheating strategies
honest-alpha landscape --csv data/nifty50.csv --name "NIFTY 50" --out landscape.html
honest-alpha survivorship --out survivorship.html --json survivorship.json
pytest                              # 119 tests, ~15 seconds
```

**Your own data.** Any CSV with a date column and a price column works, for example MCX
copper futures, a single stock, or an ETF:

```bash
honest-alpha audit --csv mcx_copper.csv --price-col Close --name "MCX Copper" --dayfirst
honest-alpha audit --csv nifty.csv --slippage-bps 10 --capital 200000   # smaller account
```

Dates can be ISO (`2026-04-13`) or Indian style (`13-04-2026`, `13-Apr-2026`); files can be
newest-first; prices like `23,842.65` are fine. If day and month could be swapped
(`01-02-2026`), the loader stops and asks for `--dayfirst` or `--monthfirst` instead of
guessing.

**As a library:**

```python
from honest_alpha import load_csv, run_audit, sma_crossover, momentum, IndianEquityDeliveryCosts

prices = load_csv("data/nifty50.csv")
strategies = [sma_crossover(f, s) for f in (10, 20, 50) for s in (100, 200)] + [momentum(60)]
report = run_audit(prices, strategies, IndianEquityDeliveryCosts(slippage=0.001))
print(report.headline)
for check in report.checks:
    print(check.status, check.name, "-", check.detail)
```

## Testing philosophy: known-answer tests

The statistics are tested against cases where the right answer is known in advance:

| Test | Known answer |
|---|---|
| 200 random strategies, pick the best | Looks "significant" on its own (PSR > 95%) but must **fail** the Deflated Sharpe |
| 50 pure-noise strategies | PBO must be close to 50% |
| One strategy with a planted edge among 30 | PBO must be close to 0% |
| `leaky_peek`, `leaky_full_sample_zscore` | Truncation test must fail; honest strategies must pass |
| Prices changed *after* a training window | That fold's choice must not change |
| Flat prices, one round trip | Net P&L must equal exactly −(buy rate + sell rate) |
| Signal raised on the day of a +10% jump | Must **not** capture the jump (lag = 1) |
| A universe of one stock | Must reproduce the single-asset engine exactly |
| Walk back the index change log | Exactly 50 members every day (51 in 2016–17); known additions and removals on the right dates |
| Demerger ex-dates after adjustment | No move larger than 5% |

```text
tests/test_engine_and_costs.py ....................  costs, timing, data and date parsing
tests/test_lookahead.py ............                honest pass, cheats fail
tests/test_statistics.py ...........                Sharpe, PSR, DSR (+ sensitivity), PBO, bootstrap
tests/test_walkforward_and_audit.py .........       no future data in choices, quarantine, CLI
tests/test_landscape.py .......                     3D map matches the engine, fees, periods
tests/test_universe.py .....................       portfolio engine, cash interest, membership, data
tests/test_retail_and_study.py ....................................  28 retail settings free of lookahead, study checks
tests/test_cli.py ...                                every terminal command, run end to end
119 passed in ~15s
```

## Project structure

```text
honest-alpha/
├── src/honest_alpha/
│   ├── data.py          # strict CSV loading, synthetic random-walk prices
│   ├── strategies.py    # SMA / momentum grids, random and deliberately leaky strategies
│   ├── engine.py        # vectorised backtest, enforced 1-day execution lag
│   ├── costs.py         # Indian equity delivery cost model
│   ├── lookahead.py     # truncation test + delay sensitivity
│   ├── metrics.py       # Sharpe, CAGR, drawdown, PSR, Deflated Sharpe
│   ├── overfitting.py   # PBO via combinatorially symmetric cross-validation
│   ├── walkforward.py   # rolling selection with re-costed stitched positions
│   ├── bootstrap.py     # circular block bootstrap CI for Sharpe
│   ├── audit.py         # runs every check, builds the verdict
│   ├── report.py        # self-contained HTML report (no timestamps; numbers identical everywhere)
│   ├── landscape.py     # interactive 3D map of results across all SMA settings
│   ├── universe.py      # point-in-time membership + multi-stock portfolio engine
│   ├── retail.py        # 28 retail strategy settings (Supertrend, RSI, MACD, ...) + panel lookahead test
│   ├── survivorship.py  # the survivorship study
│   ├── survivorship_report.py  # its HTML report
│   └── cli.py           # `audit`, `leak-demo`, `landscape`, `survivorship`
├── scripts/build_nifty50_panel.py  # rebuilds the stock price file from pinned source commits
├── tests/               # 119 known-answer and unit tests
├── data/
│   ├── nifty50.csv                  # NIFTY 50 index daily OHLC, Sept 2007 to April 2026
│   ├── nifty50_panel.csv.gz         # daily prices for all 78 stocks ever in the index since 2016
│   ├── nifty50_changes.csv          # 19 index changes, each with two sources
│   ├── nifty50_members_2026-09-30.csv
│   ├── corporate_actions.csv        # demergers and a rights issue, with derivations
│   └── rbi_repo_rate.csv            # interest earned by idle cash
├── docs/decisions/      # architecture decision records
├── docs/research/       # the survivorship study write-up
├── examples/output/     # reports, JSON and 3D landscape for NIFTY 50
└── GUIDE.md             # plain-language walkthrough of every concept and file
```

## Design decisions

- [ADR 001: Detecting lookahead with full-history truncation](docs/decisions/001-lookahead-detection.md)
- [ADR 002: Modelling Indian transaction costs](docs/decisions/002-indian-cost-model.md)
- [ADR 003: Walk-forward stitching and overfitting statistics](docs/decisions/003-walk-forward-and-pbo.md)
- [ADR 004: A point-in-time NIFTY 50 universe for multi-stock tests](docs/decisions/004-point-in-time-universe.md)

## Known limitations

1. **The index is not directly tradable.** NIFTY 50 is used as a proxy for a NIFTY-tracking
   instrument, priced with stock delivery charges. A NIFTY ETF or futures contract has
   a different cost structure (futures, for example, add margin and roll costs) and
   would need its own cost class.
2. **Survivorship bias is tested only for the NIFTY 50.** The single-series auditor cannot
   see it. The survivorship study covers NIFTY 50 stocks from 2016 using a hand-built,
   cross-sourced membership log; other indices need their own change log.
3. **Close-to-close execution.** Trades fill at the next day's close plus a fixed slippage.
   There is no intraday model, no market-impact curve and no capacity limit.
4. **The luck threshold depends on how trials are counted.** The 69 strategies are highly
   correlated (average pairwise correlation 0.82; they form only about 2–4 clusters of
   genuinely different strategies). The Deflated Sharpe result changes with the method:

   | How the luck threshold is estimated | Threshold | Probability of skill |
   |---|---:|---:|
   | Treat all 69 as independent tries (most conservative) | 0.58 | 68% (fail) |
   | **Spread of the 69 observed Sharpe ratios (used in the report)** | **0.23** | **98%** |
   | Count only the 2–4 clusters of genuinely different strategies | 0.13–0.25 | 97–99% |

   Under realistic assumptions the edge beats luck, but the conservative bound fails. A
   more careful version would cluster the strategies before deflating
   (López de Prado 2020, ch. 8).
5. **Long-only.** The delivery cost model does not support short selling.
6. **Tax rates change.** Charges were checked in Nov 2026 (Budget 2026 did not change
   delivery STT). Check them against your broker's current charge sheet.

## Data

`data/nifty50.csv`: NIFTY 50 daily OHLC (4,554 trading days, 17 Sept 2007 to 13 April
2026), taken from the public
[kalilurrahman/NIFTY_50_STOCK_DATA](https://github.com/kalilurrahman/NIFTY_50_STOCK_DATA)
repository (originally Yahoo Finance). That repository states no licence, so this file
is **not** covered by the project's MIT licence; it is included for reproducibility, with
attribution. See [data/README.md](data/README.md).

The survivorship study's stock prices come from the public
[BennyThadikaran/eod2_data](https://github.com/BennyThadikaran/eod2_data) repository
(NSE end-of-day data), with delisted and renamed stocks recovered from its git history.
It also states no licence and is likewise excluded from the MIT licence. Index changes,
corporate actions and repo rates are documented with sources in
[data/README.md](data/README.md).

## References

- Bailey, D. H. & López de Prado, M. (2012). *The Sharpe Ratio Efficient Frontier.* Journal of Risk 15(2).
- Bailey, D. H. & López de Prado, M. (2014). *The Deflated Sharpe Ratio.* Journal of Portfolio Management 40(5).
- Bailey, D. H., Borwein, J., López de Prado, M. & Zhu, Q. J. (2017). *The Probability of Backtest Overfitting.* Journal of Computational Finance 20(4).
- López de Prado, M. (2018). *Advances in Financial Machine Learning*, ch. 11–14. Wiley.
- López de Prado, M. (2020). *Machine Learning for Asset Managers*, ch. 8. Cambridge University Press.

## License

Code: MIT. The data files `data/nifty50.csv` and `data/nifty50_panel.csv.gz` are third-party; see [Data](#data).
