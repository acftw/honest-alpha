# Data

## nifty50.csv

NIFTY 50 index, daily Open / High / Low / Close, 17 Sept 2007 to 13 April 2026
(4,554 trading days).

- **Source:** `NIFTY50_stock_history.csv` from the public GitHub repository
  [kalilurrahman/NIFTY_50_STOCK_DATA](https://github.com/kalilurrahman/NIFTY_50_STOCK_DATA),
  originally downloaded from Yahoo Finance (`^NSEI`).
- **Changes made:** kept Date, Open, High, Low, Close; rounded to 2 decimals; dropped the
  Volume and Adj Close columns (Adj Close equals Close for an index).
- **Checks run:** no missing values, no duplicate dates, all prices positive, and High/Low
  consistent with Open/Close on every row. Spot checks against published closes match, for
  example 2,584.00 on 24 Oct 2008, 7,610.25 on 23 Mar 2020, and the 1,379.40-point fall on
  4 June 2024 (23,263.90 → 21,884.50). The largest daily move (+17.7% on 18 May 2009) is
  real: the market hit its upper circuit after the general election result.
- **Licence:** the source repository states no licence. This file is therefore **not**
  covered by this project's MIT licence. It is included, with attribution, so the results
  can be reproduced. If you prefer not to redistribute it, delete it from your copy and
  download NIFTY 50 history yourself from NSE (niftyindices.com) or your broker, and point
  `--date-col` / `--price-col` at that file's column names.

## Files for the survivorship study

### nifty50_panel.csv.gz

Daily Open / High / Low / Close for 78 NSE stocks: every stock that was in the NIFTY 50
at any time since 1 April 2016, plus today's members. 235,272 rows, 1 Jan 2014 to
23 Oct 2026, long format (`Date, Symbol, Open, High, Low, Close`).

- **Source:** the public repository
  [BennyThadikaran/eod2_data](https://github.com/BennyThadikaran/eod2_data), which publishes
  NSE end-of-day data adjusted for splits and bonuses.
- **Deleted stocks recovered:** eod2_data deletes a stock's file when it is delisted or
  renamed. That is a survivorship trap of its own, so `scripts/build_nifty50_panel.py`
  recovers HDFC Ltd, LTIMindtree, Indiabulls Housing Finance, Tata Motors DVR, the old
  Tata Motors and Zomato files from the repository's git history. Every file is pinned to
  an exact commit, so the script always rebuilds the same data.
- **Renames joined:** `TATAMOTORS` = old Tata Motors + TMPV (after the October 2025
  demerger); `ZOMATO` = Zomato + Eternal; `INFRATEL` = Indus Towers.
- **Changes made:** the seven corporate actions in `corporate_actions.csv` (below). One
  trading day, 11 May 2022, is missing from the source for 77 of the 78 stocks;
  `load_panel` drops it for everyone, so that day's move is counted on 12 May. The 2019
  and 2020 Diwali muhurat sessions are also missing for every stock, so their moves fall
  on the next trading day.
- **Checks run:** every stock that was in the index on a given day has a price that day
  (a test checks this for every day since April 2016); no adjusted corporate action still
  looks like a crash; High ≥ Close ≥ Low on every row; the largest daily moves on days a
  stock is used match known events (Yes Bank in 2020, the Adani–Hindenburg fall in 2023,
  the March 2020 crash, SBI's October 2017 rally). Wipro's
  closes in September 2026 match published closes.
- **Licence:** eod2_data states no licence. This file is therefore **not** covered by this
  project's MIT licence. It is included, with attribution, so the study can be reproduced.

### nifty50_changes.csv and nifty50_members_2026-09-30.csv

The 19 NIFTY 50 changes from March 2017 to September 2026, and the 50 members after the
last one. NSE's own index-change press releases could not be downloaded, so every change
has at least two independent sources:

| Code | Source |
|---|---|
| W | Wikipedia, [NIFTY 50](https://en.wikipedia.org/wiki/NIFTY_50), table of index changes |
| E | Enrich Money, [Nifty 50 index replacements 2017–2025](https://enrichmoney.in/blog/nifty-50-index-replacements-trends-returns) |
| BS2017 | Business Standard / Reuters, [NSE adds three firms to Nifty 50, removes four](https://www.business-standard.com/amp/article/reuters/nse-adds-three-members-to-broad-nifty-50-index-removes-four-117082800888_1.html) |
| BS2025 | Business Standard, [IndiGo, Max Healthcare to become part of Nifty 50](https://www.business-standard.com/markets/capital-market-news/indigo-max-healthcare-to-become-part-of-nifty-50-index-125082300533_1.html) |
| AO2026 | Angel One, [BSE to enter Nifty 50, replace Wipro from 30 Sept 2026](https://www.angelone.in/news/market-updates/bse-to-enter-nifty-50-replace-wipro-from-september-30-2026) |
| BT2026 | Business Today, [BSE to replace Wipro in Nifty 50 from 30 September](https://businesstoday.in/markets/stocks/story/bse-to-replace-wipro-in-nifty-50-index-from-september-30-all-you-need-to-know-558467-2026-09-29) |

`effective_date` is the first trading day with the new membership. The log is checked
in code: walking back from today's 50 members, every added stock must be a member and
every removed stock must not be. The rebuilt index has 50 stocks on every day, except 51
from April 2016 to September 2017, when Tata Motors and Tata Motors DVR were both members
(added on 1 April 2016, as [Capitalmind](https://premium.capitalmind.in/2016/02/nse-makes-a-mockery-of-the-nifty-50-by-having-51-stocks/)
reported at the time).

Not modelled: when a member demerges a business, NSE adds the new company to the index
on the ex-date and removes it a few weeks later, once it trades. For example, Jio
Financial Services was in the index from 20 July 2023 and
[left on 7 September 2023](https://www.angelone.in/news/share-market/jio-financial-services-excluded-nse-indices-september-7).
The study keeps that value in the parent stock instead (see `corporate_actions.csv`).

### corporate_actions.csv

Demergers and one large rights issue that eod2_data does not adjust. Prices before the
ex-date are multiplied by `factor`, which comes from the exchange's price-discovery open
on the ex-date (or the theoretical ex-rights price). The derivation and a news source are
in each row.

### rbi_repo_rate.csv

The RBI policy repo rate and the date each change took effect, from September 2015 to the
October 2026 hike to 5.50%. Idle cash in the study earns this rate. Checked against
[Stable Investor's repo rate history](https://stableinvestor.com/2021/10/rbi-repo-rate-history-india.html)
and [BankBazaar's current RBI rates](https://www.bankbazaar.com/finance-tools/emi-calculator/current-rbi-bank-interest-rates.html).

## Adding your own data

Any CSV with a date column and a price column works:

```bash
honest-alpha audit --csv my_file.csv --date-col Date --price-col Close --name "My series"
```

Dates may be ISO (`2026-04-13`) or day-first (`13-04-2026`, `13-Apr-2026`), oldest-first or
newest-first, and prices may contain thousands separators (`23,842.65`). Add `--dayfirst`
for NSE/MCX downloads; if the dates are ambiguous the loader stops instead of guessing.

Ideas:

- **MCX base metals (copper, aluminium, zinc):** continuous futures prices from your
  broker's terminal or the MCX website. Futures need a cost model with CTT and roll costs;
  see ADR 002.
- **A NIFTY ETF** such as NIFTYBEES, which is directly tradable, unlike the index.
- **Single stocks.** Remember that picking stocks that exist *today* adds survivorship bias.

The loader refuses files with missing prices instead of filling them, because guessing a
missing value can itself leak information.
