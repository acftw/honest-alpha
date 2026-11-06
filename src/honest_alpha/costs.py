"""Transaction cost models.

Costs are expressed as a *fraction of capital* paid on the day the position
changes. A change in position of +0.5 means buying 50% of capital's worth.

Default rates are NSE equity delivery charges for a zero-brokerage discount
broker, checked in Nov 2026 against primary sources:
  * NSE circular NSE/FA/73061 (27 Feb 2026): cash-market transaction charge
    Rs 307 per crore each side (Rs 306.99 + Rs 0.01 IPFT), from 1 Mar 2026.
  * NSE investor page on levies: STT 0.1% each side for delivery (unchanged
    from 1 Apr 2026), stamp duty 0.015% buy side, SEBI fee Rs 10 per crore.
  * Zerodha charges page: Rs 0 delivery brokerage; DP charge Rs 15.34 per scrip
    per sell, GST included. DP charges differ between brokers.
Rates change: verify them against your broker's current charge list.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class ZeroCosts:
    """The fantasy world most backtests live in."""

    def buy_rate(self) -> float:
        return 0.0

    def sell_rate(self) -> float:
        return 0.0

    def cost_fraction(self, position_change: pd.Series) -> pd.Series:
        return pd.Series(0.0, index=position_change.index)

    def describe(self) -> dict:
        return {"model": "ZeroCosts"}


@dataclass(frozen=True)
class IndianEquityDeliveryCosts:
    """NSE cash-market delivery trade costs (all rates as decimals).

    brokerage      : broker fee (0 for delivery at most discount brokers)
    stt_buy/sell   : Securities Transaction Tax, 0.1% each side for delivery
    exchange_txn   : NSE transaction charge, Rs 307 per crore = 0.00307%
    sebi_fee       : SEBI turnover fee, Rs 10 per crore = 0.0001%
    stamp_buy      : stamp duty, 0.015% on the buy side only
    gst            : 18% GST on brokerage + exchange + SEBI charges
    slippage       : price you lose to the bid-ask spread and market impact
                     (an assumption, not a statutory charge)
    dp_charge_inr  : depository charge per sell transaction, Rs (incl. GST)
    capital_inr    : account size, needed to turn the fixed DP charge into a %
    """

    brokerage: float = 0.0
    stt_buy: float = 0.001
    stt_sell: float = 0.001
    exchange_txn: float = 0.0000307
    sebi_fee: float = 0.000001
    stamp_buy: float = 0.00015
    gst: float = 0.18
    slippage: float = 0.0005
    dp_charge_inr: float = 15.34
    capital_inr: float = 1_000_000.0

    def _gst_base(self) -> float:
        return self.brokerage + self.exchange_txn + self.sebi_fee

    def buy_rate(self) -> float:
        """Cost of buying, as a fraction of the amount bought."""
        return (
            self.brokerage
            + self.stt_buy
            + self.exchange_txn
            + self.sebi_fee
            + self.stamp_buy
            + self.gst * self._gst_base()
            + self.slippage
        )

    def sell_rate(self) -> float:
        """Cost of selling, as a fraction of the amount sold (excl. DP charge)."""
        return (
            self.brokerage
            + self.stt_sell
            + self.exchange_txn
            + self.sebi_fee
            + self.gst * self._gst_base()
            + self.slippage
        )

    def round_trip_rate(self) -> float:
        """Total cost of buying and later selling, ignoring the fixed DP charge."""
        return self.buy_rate() + self.sell_rate()

    def cost_fraction(self, position_change: pd.Series) -> pd.Series:
        """Cost paid each day, as a fraction of capital."""
        bought = position_change.clip(lower=0.0)
        sold = (-position_change).clip(lower=0.0)
        dp = (sold > 0).astype(float) * (self.dp_charge_inr / self.capital_inr)
        return bought * self.buy_rate() + sold * self.sell_rate() + dp

    def describe(self) -> dict:
        return {
            "model": "IndianEquityDeliveryCosts",
            "buy_rate_pct": round(self.buy_rate() * 100, 4),
            "sell_rate_pct": round(self.sell_rate() * 100, 4),
            "round_trip_pct": round(self.round_trip_rate() * 100, 4),
            "slippage_assumption_pct": self.slippage * 100,
            "capital_inr": self.capital_inr,
        }
