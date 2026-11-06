# ADR 002: Modelling Indian transaction costs

**Status:** Accepted

## Context

Most open-source backtesters either ignore costs or apply one flat percentage. Indian
delivery trades have an asymmetric, partly fixed cost structure:

- STT of 0.1% on **both** buy and sell (delivery). Budget 2026 changed F&O rates, not delivery.
- Stamp duty of 0.015% on the **buy** side only.
- NSE transaction charge of ₹307 per crore (0.00307%), SEBI fee of ₹10 per crore, and 18% GST on those.
- A **fixed** DP (depository) charge per sell, in rupees, not a percentage (₹15.34 incl. GST at Zerodha; it differs by broker).
- Slippage: not a statutory charge, but real.

Sources checked in Nov 2026: NSE circular NSE/FA/73061 (27 Feb 2026, transaction charges
from 1 Mar 2026); NSE's investor page on STT and other levies; Zerodha's published charges
page. The first version of this model used 0.00322% and ₹15.93 taken from a third-party
calculator blog. Checking against the primary sources corrected both. The rounded totals
did not change.

## Decision

- Costs are a fraction of capital, charged on the day the position changes.
- Buy and sell rates are computed separately: `buy_rate = 0.169%` and `sell_rate = 0.154%`
  with default slippage.
- The fixed DP charge is converted to a fraction using `capital_inr` (default ₹10 lakh). A
  smaller account pays a larger percentage, which is realistic.
- Slippage is a single configurable number (default 5 bps per side), clearly labelled as
  an assumption in the report.
- The model is a frozen dataclass with every rate exposed, so it can be audited and
  overridden: `IndianEquityDeliveryCosts(stt_buy=..., slippage=...)`.
- `walk_forward()` **requires** a cost model argument. An earlier version defaulted to zero
  costs, and a test showed this silently dropped the cost of switching strategies between
  folds.

## Consequences

- Results are specific to delivery trades. ETFs, futures (MCX or NSE F&O) and intraday
  trades need their own cost classes with the same interface (`cost_fraction`,
  `describe`).
- Rates are as of Nov 2026 and need re-checking when tax rules change.
- No market-impact model: costs do not grow with trade size. That is acceptable for
  liquid index exposure at retail size, not for large orders in small caps.
