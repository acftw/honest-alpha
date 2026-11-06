# How much does survivorship bias inflate Indian retail strategy backtests?

**A study of 28 popular technical-strategy settings on the NIFTY 50, April 2016 to October 2026**

Everything here is reproduced by one command, `honest-alpha survivorship`. The full report
with every chart is in [`examples/output/survivorship_study.html`](../../examples/output/survivorship_study.html),
and the raw numbers are in [`survivorship_study.json`](../../examples/output/survivorship_study.json).

## Summary

The usual way to backtest a stock strategy on "the Nifty 50" is to download today's 50
stocks and run the strategy on their history. That quietly assumes you knew in 2016 which
stocks would still be in the index in 2026.

I rebuilt the index as it really was on every day since April 2016 (19 index changes,
78 stocks in total, including merged, renamed and demoted ones) and ran the same tests
both ways.

1. **The shortcut alone adds 7.2 percentage points a year.** Buying every stock in equal
   amounts earned 19.1% a year on today's 50 stocks and 11.9% a year on the stocks that
   were actually in the index. The gap was positive in every calendar year from 2016 to
   2026.
2. **The typical backtest flatters retail strategies.** On today's 50 stocks, without
   fees, 24 of the 28 settings have a better Sharpe ratio than honest buy-and-hold. Tested
   honestly, after Indian delivery charges, 1 of 28 does (by less than 0.05), and **none** of the 28
   earns more than buy-and-hold.
3. **The best-looking setting loses more than half its return.** "Price above its 50-day
   average" shows 16.5% a year in the typical backtest and 7.5% after the correction and
   fees, against 5.6% for cash.
4. **Choosing a setting from its past results does not help.** Picking each year the
   setting with the best Sharpe over the previous 3 years earned 4.6% a year from 2019 to
   2026, below cash and well below buy-and-hold's 12.2% over the same years.

## Why this matters

Indian retail trading content is full of backtests of Supertrend, EMA crossovers, RSI and
similar rules "on Nifty 50 stocks". Free data sources make the survivor shortcut the
default: a stock that left the index (Yes Bank in 2020, Vedanta, Zee, IndusInd Bank) is
often missing from today's lists, and a stock that merged or was renamed (HDFC Ltd,
Zomato to Eternal) may have been deleted from the data source. The survivor universe is
the path of least resistance, and it inflates results.

## Data and method

**Membership.** Starting from the 50 members after the 30 September 2026 change (BSE in,
Wipro out), I walked back through every change since March 2017. Each change has two
independent sources (see [data/README.md](../../data/README.md)). The walk-back is checked
in code: every stock added in a change must be in the index after it, and every stock
removed must not. The result has 50 stocks on every day, except 51 from April 2016 to
September 2017 when both Tata Motors and Tata Motors DVR were members, which matches NSE's
announcements at the time. When a member demerges a business, NSE also keeps the new
company in the index for a few weeks until it starts trading (Jio Financial Services was
in from 20 July to 6 September 2023). Those short stays are not modelled; the value stays
in the parent stock through the demerger adjustment.

**Prices.** Daily NSE prices adjusted for splits and bonuses, from the public eod2_data
repository. That repository deletes stocks when they are delisted or renamed, so six
files (HDFC Ltd, LTIMindtree, Indiabulls Housing Finance, Tata Motors DVR, the old Tata
Motors and Zomato) were recovered from its git history and pinned to exact commits.
Seven demergers and one rights issue were adjusted by hand from the exchange's
price-discovery prices ([ADR 004](../decisions/004-point-in-time-universe.md)).

**Check against the real index.** An equal-weight portfolio of the rebuilt members has a
daily return correlation of 0.955 with the NIFTY 50 index from April 2016 to April 2026,
and earned 13.2% a year against the index's 11.9% (the index is weighted by market value,
so a small gap is expected). The same check for today's 50 stocks gives 20.8% a year.

**Portfolio.** Capital is split into one equal slot per index member. A slot holds its
stock when the strategy's signal is on and holds cash otherwise. The signal is computed at
one day's close and traded at the next close. Idle cash earns the RBI repo rate in force
that day, accrued over calendar days, and Sharpe ratios are measured on return above
that rate. Yearly returns are measured over calendar time (NSE trades about 247 days a
year, so assuming 252 would overstate them by 0.2 to 0.4 points).

**Costs.** Every entry, exit and index change pays Indian delivery charges: STT 0.1% each
side, stamp duty 0.015% on buys, NSE and SEBI fees with GST, 5 bps of slippage per side,
and a ₹15.34 DP charge per stock sold on a ₹10 lakh account.

**Strategies.** 28 settings across 8 families that are common in Indian retail trading:
Supertrend, EMA crossovers, SMA "golden cross", RSI mean reversion, MACD, Bollinger
mean reversion, Donchian breakouts and a price-above-moving-average filter. All are
long-only. Every setting passes a truncation test: cutting the data at several dates and
re-running never changes a past signal, so none of them uses future prices.

## Results

### The survivor shortcut

| Equal-weight buy-and-hold, no fees | Yearly return | Sharpe | Worst fall |
|---|---:|---:|---:|
| Today's 50 stocks (survivor) | 19.1% | 0.83 | −38.9% |
| Stocks actually in the index | 11.9% | 0.44 | −40.3% |
| Cash at the repo rate | 5.6% | — | — |

₹1 grows to ₹6.34 in the survivor test and ₹3.28 in reality. The survivor portfolio was
ahead in every calendar year; the gap ranged from 0.7 points (2025) to 14.8 points (2017).

![Growth of ₹1](../img/survivorship_growth.png)

### Where the gap comes from

The survivor test swaps one group of stocks for another. With the same equal-weight
portfolio, no fees:

| Group | Return a year | Stocks at a time (average) |
|---|---:|---:|
| Today's members, in years they were not in the index (only in the survivor test) | 45.1% | 8.5 |
| Stocks in the index at the time that later left (only in the honest test) | −0.7% | 10.7 |
| Stocks in both | 14.7% | 39.5 |

The first group is today's members before they joined, plus Grasim's ten months outside
the index in 2017–18 (the only current member that left and came back).

A stock usually joins the index after a big rise: in the year before each change, the 28
added stocks had risen a median of 49% (27 of them rose), and the 28 removed stocks had
fallen a median of 16% (only 10 rose). The survivor test collects those rises with
hindsight and never sees the falls.

I also checked the year right after each change. Removed stocks returned a median of
−1.0% and added stocks +8.0%, but their averages were almost equal (5.8% and 5.7%, 27 of
each). So most of the bias comes from what happens before a change, not after it.

### Every strategy, three ways

"Typical backtest" is today's 50 stocks without fees. "Honest" is the stocks actually in
the index. Turnover is the share of capital bought and sold per year.

| Setting | Family | Typical backtest | Honest, no fees | Honest, after fees | Sharpe after fees | Turnover a year |
|---|---|---:|---:|---:|---:|---:|
| RSI(14) 20/80 | RSI | 10.9% | 9.5% | 9.5% | 0.49 | 0.3× |
| SMA 100/250 | Golden cross | 14.2% | 9.6% | 9.4% | 0.40 | 1.1× |
| EMA 12/26 | EMA crossover | 16.0% | 10.8% | 9.0% | 0.43 | 8.2× |
| EMA 9/21 | EMA crossover | 16.3% | 11.2% | 8.9% | 0.42 | 10.6× |
| RSI(14) 35/65 | RSI | 10.9% | 9.6% | 8.8% | 0.33 | 3.5× |
| RSI(14) 30/70 | RSI | 10.5% | 9.0% | 8.6% | 0.31 | 1.9× |
| EMA 20/50 | EMA crossover | 14.8% | 9.6% | 8.5% | 0.37 | 4.7× |
| Supertrend(7,3) | Supertrend | 14.2% | 9.6% | 8.2% | 0.35 | 6.6× |
| Supertrend(10,3) | Supertrend | 14.0% | 9.6% | 8.2% | 0.35 | 6.5× |
| Supertrend(20,3) | Supertrend | 13.9% | 9.6% | 8.2% | 0.34 | 6.6× |
| Supertrend(14,3) | Supertrend | 13.7% | 9.6% | 8.1% | 0.34 | 6.6× |
| SMA 20/100 | Golden cross | 13.6% | 8.8% | 8.0% | 0.30 | 3.5× |
| Golden cross 50/200 | Golden cross | 12.7% | 8.2% | 7.8% | 0.27 | 1.6× |
| Price above SMA 50 | Trend filter | 16.5% | 11.3% | 7.5% | 0.27 | 17.0× |
| Price above SMA 200 | Trend filter | 14.0% | 9.3% | 7.5% | 0.25 | 8.4× |
| Price above SMA 100 | Trend filter | 15.3% | 10.0% | 7.4% | 0.25 | 12.1× |
| Supertrend(10,2) | Supertrend | 13.9% | 9.6% | 7.0% | 0.21 | 11.6× |
| 52-week high breakout | Breakout | 10.4% | 7.2% | 6.9% | 0.25 | 1.4× |
| Breakout 20/10 | Breakout | 11.5% | 8.3% | 6.6% | 0.17 | 7.9× |
| Breakout 55/20 | Breakout | 10.4% | 6.9% | 6.1% | 0.10 | 3.9× |
| MACD(12,26,9) | MACD | 13.7% | 10.2% | 6.0% | 0.09 | 19.6× |
| RSI(14) 30/50 | RSI | 6.3% | 6.5% | 5.9% | 0.07 | 2.9× |
| EMA 5/13 | EMA crossover | 14.6% | 9.7% | 5.7% | 0.05 | 18.5× |
| Bollinger(20,2.5) | Bollinger | 6.0% | 6.0% | 5.0% | −0.04 | 4.4× |
| Bollinger(20,2) | Bollinger | 6.3% | 5.8% | 4.1% | −0.12 | 8.2× |
| MACD(8,17,9) | MACD | 13.0% | 9.5% | 4.0% | −0.14 | 25.4× |
| Bollinger(10,1.5) | Bollinger | 9.1% | 7.5% | 3.1% | −0.22 | 21.1× |
| MACD(5,35,5) | MACD | 14.2% | 9.8% | 2.6% | −0.31 | 34.1× |
| **Buy-and-hold, honest, after fees** | | | | **11.8%** | **0.44** | |

![Every strategy, three ways](../img/survivorship_strategies.png)

The median setting loses 4.3 points a year to the survivor correction and another 1.4
points to fees. Trend-following families (trend filter, EMA and SMA crossovers,
Supertrend) lose about 4.3 to 5.1 points on average to the correction. Mean-reversion
families lose the least (RSI 1.0, Bollinger 0.7). A plausible reason: trend rules hold
stocks while they are rising, and the survivor universe is made of stocks that rose,
while mean-reversion rules buy briefly after falls.

The strategies do fall less in crashes: the worst fall after fees ranges from −8% to −34%
across the 28 settings, against −40% for buy-and-hold. Much of that comes from sitting in
cash part of the time.

### Luck, overfitting and choosing in advance

- **Deflated Sharpe ratio.** The best after-fee setting, RSI(14) 20/80, has a Sharpe of
  0.49 above cash. The best of 28 skill-free tries would reach about 0.42 by luck, so the
  probability that its edge is real is 58%. Counting all 28 as fully independent tries
  raises the luck bar to 0.64 and lowers the probability to 32%.
- **Probability of backtest overfitting.** Across 252 ways of splitting the history in
  half, the best setting in one half finished below the median in the other half 24% of
  the time. The slope of second-half Sharpe on first-half Sharpe was −0.79: settings that
  looked better earlier tended to do worse later.
- **Walk-forward.** Each year from April 2019, the setting with the best Sharpe over the
  previous 3 years was held for the next year, with switching costs charged. This earned
  4.6% a year with a Sharpe of −0.02 (95% interval −0.73 to 0.93), against 12.2% for
  buy-and-hold over the same years. The chosen setting had a negative Sharpe in 3 of the 8
  periods held.

## Limitations

- **Dividends are not included.** Prices are adjusted for splits, bonuses and the
  corporate actions listed, but not for dividends. Buy-and-hold collects every dividend
  while the strategies hold stocks only part of the time, so including dividends would
  widen the gap against the strategies.
- **Daily rebalancing to equal slots is not charged.** A real fund would trade a little
  more than modelled.
- **Membership comes from secondary sources.** NSE's own press releases could not be
  downloaded. Every change has two independent sources, and the rebuilt index passes the
  50-stock check on every day and tracks the real index closely.
- **Small rights issues and all dividends are not adjusted.** Three sessions are missing
  in the source (11 May 2022 and the 2019 and 2020 Diwali muhurat sessions); their moves
  are counted on the next trading day for every stock.
- **Short index stays of demerged companies are not modelled** (see Data and method).
- **Scope.** One market, one decade, long-only, daily data, and 28 settings. Intraday
  strategies, short selling and other universes (Nifty 500, small caps) are not covered.
  The survivor effect is likely larger in broader indices with more turnover, but this
  study does not test that.

## Reproduce it

```bash
pip install -e ".[dev]"
honest-alpha survivorship --out survivorship.html --json survivorship.json
python scripts/build_nifty50_panel.py    # optional: rebuild the price file from source
```

The headline numbers were also recomputed by a separate script that does not use the
project's code: plain loops over the raw files, its own membership walk, fee formula and
cash interest, and the "price above SMA 200" and RSI(14) 20/80 rules coded from scratch.
Buy-and-hold both ways, both strategies with and without fees, cash, the group
decomposition and the before/after-change medians all matched the study to within 0.01
percentage points (the two compute the length of the period in slightly different ways).
The Deflated Sharpe ratio, recomputed from its published formula, matched exactly.
