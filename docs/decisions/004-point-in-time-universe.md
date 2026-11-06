# ADR 004: A point-in-time NIFTY 50 universe for multi-stock tests

**Status:** Accepted

## Context

The original auditor worked on one price series, and its README listed survivorship bias
as untested because point-in-time index membership for NSE is not freely available as a
dataset. Testing retail strategies "on Nifty 50 stocks" needs three things the single-asset
engine did not have:

1. which stocks were in the index on each day,
2. prices for every one of them, including stocks that were later merged, renamed or
   delisted, and
3. a portfolio engine that spreads capital across many stocks and charges index changes
   as trades.

## Decisions

### Membership: walk back from today, and check every step

`data/nifty50_changes.csv` lists each change (effective date, added, removed, sources).
`point_in_time_members` starts from today's 50 members and undoes the changes one by one,
newest first. At every step, each added stock must currently be a member and each removed
stock must not be; otherwise the function stops with "Inconsistent change log". A wrong or
missing change almost always breaks this check or the member count, so errors are loud.

Alternatives rejected:

- **Scraping NSE's historical constituent files.** Not reachable from this environment,
  and the files are not published for every date.
- **Inferring membership from market value ranks.** It would reproduce NSE's rules only
  approximately and would hide real decisions such as the 2016–17 period with 51 members.

### Prices: recover deleted files from git history, pin every commit

The price source (eod2_data) deletes a stock's file after a delisting or rename, which
would quietly rebuild the survivor universe. The build script uses a partial git clone
(`--filter=blob:none`) and reads each deleted file from the last commit that had it.
Every file, including the current ones, is pinned to an exact commit, so a later change
to the source cannot change the study. Renamed stocks are joined across the rename
(Zomato + Eternal, Tata Motors + TMPV).

### Corporate actions: adjust from price-discovery prices

eod2_data adjusts splits and bonuses but not demergers. Without an adjustment, the Tata
Motors demerger (₹660.75 to ₹400 overnight) looks like a 39% crash, which would help any
strategy that happened to be out of the stock. For each demerger, prices before the
ex-date are multiplied by (price-discovery open on the ex-date) / (previous close). This
is the same ratio the exchange uses to set the new reference price. The Bharti Airtel
rights issue uses the theoretical ex-rights price. A test checks that none of these dates
still shows a move larger than 5%.

### Portfolio: equal slots, cash earns the repo rate

Capital is split into N equal slots, one per member that day. A slot holds its stock when
the signal is on and cash otherwise. This keeps the comparison fair across strategies with
different exposure: a strategy that is in the market 30% of the time is not scaled up to
100%.

- **Index changes are trades.** When a stock leaves the index, its slot is sold, and the
  new member's slot is bought, with full charges. Buy-and-hold pays these too.
- **Daily drift back to 1/N is not charged.** Charging it would need share counts and
  would add a small, nearly identical cost to every strategy. This is listed as a
  limitation.
- **Idle cash earns the RBI repo rate.** Without this, a strategy that sits in cash half
  the time is punished for something an investor would not suffer, since a liquid fund
  pays close to the repo rate. Sharpe ratios are measured on return above the same rate.
  The study refuses to start before the first rate in the file, so cash never silently
  earns 0%. `--no-cash-interest` turns this off. The main conclusions hold
  either way: with no interest on cash, 0 of 28 settings beat buy-and-hold on return and
  2 (instead of 1) beat it on Sharpe.

### Time: calendar years, not 252-day years

NSE trades about 247 days a year (244 to 250 a year from 2017 to 2025 in this data). Annualising a
return as if there were 252 would overstate every yearly figure by 0.2 to 0.4 points
here, and "₹1 became ₹3.28 in 10.6 years" would not match the quoted yearly return. So
yearly returns (CAGR) are measured over calendar time, and cash interest accrues over
calendar days, including weekends, at the rate in force at the previous close. Sharpe
ratios keep the usual √252 convention, which changes them by about 1%.

### Lookahead checks for panels

`panel_truncation_test` runs a strategy on the full panel and on the panel cut at several
dates, and counts past signals that change. Every one of the 28 retail settings is tested
in CI, together with a planted leak that must be caught.

## Consequences

- The survivorship study is reproducible from files in the repository with one command,
  and the price file can be rebuilt from source with one script.
- An independent re-implementation (plain loops over the raw files, its own membership
  walk, fee formula and cash interest, and two strategies coded from scratch) matched the
  engine's numbers to within 0.01 percentage points.
- The universe engine is generic: another index needs only a change log, a current
  member list and a price panel.
- Known gaps: dividends, small rights issues, and unpriced daily rebalancing (see the
  research note's limitations).
