"""Loading and validating price data.

Every number the auditor produces depends on the price series being clean, so
loading is strict: dates must be unique and sorted, prices must be positive,
and missing values are reported rather than silently filled.
"""

from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd


class DataError(ValueError):
    """Raised when a price series fails validation."""


def validate_prices(prices: pd.Series) -> pd.Series:
    """Check a price series and return a clean copy.

    Rules:
      * index must be a DatetimeIndex with no duplicates,
      * index is sorted oldest -> newest,
      * prices must be finite and strictly positive,
      * at least 2 observations.
    """
    if not isinstance(prices.index, pd.DatetimeIndex):
        raise DataError("Price index must be dates (DatetimeIndex).")
    prices = prices.astype(float).sort_index()
    if prices.index.has_duplicates:
        dups = prices.index[prices.index.duplicated()].unique()[:5]
        raise DataError(f"Duplicate dates found, e.g. {list(map(str, dups))}")
    n_missing = int(prices.isna().sum())
    if n_missing:
        raise DataError(
            f"{n_missing} missing prices. Clean the file first; the auditor "
            "does not guess missing values because guessing can leak information."
        )
    if not np.isfinite(prices.to_numpy()).all() or (prices <= 0).any():
        raise DataError("Prices must be finite and strictly positive.")
    if len(prices) < 2:
        raise DataError("Need at least 2 prices.")
    return prices


def load_csv(
    path: str | Path,
    price_col: str = "Close",
    date_col: str = "Date",
    name: str | None = None,
    dayfirst: bool | None = None,
) -> pd.Series:
    """Load one price column from a CSV file (e.g. Nifty 50, MCX copper).

    ``dayfirst``: True for DD-MM-YYYY (the usual Indian / NSE / MCX format),
    False for MM-DD-YYYY. Leave as None to detect it; ambiguous files raise an
    error instead of being guessed, because a wrong guess silently scrambles
    the order of the data.
    """
    df = pd.read_csv(path)
    df.columns = df.columns.astype(str).str.strip()  # e.g. "Close " in exchange downloads
    for col in (date_col, price_col):
        if col not in df.columns:
            raise DataError(f"Column '{col}' not found. Available: {list(df.columns)}")
    dates = parse_dates(df[date_col], dayfirst)
    prices = pd.to_numeric(
        df[price_col].astype(str).str.replace(",", "", regex=False), errors="coerce"
    )  # Indian files often write 23,842.65
    s = pd.Series(
        prices.to_numpy(),
        index=pd.DatetimeIndex(dates, name="Date"),
        name=name or Path(path).stem,
    )
    return validate_prices(s)


def parse_dates(raw: pd.Series, dayfirst: bool | None = None) -> pd.Series:
    """Parse a date column safely (see ``load_csv``)."""
    text = raw.astype(str).str.strip()

    # Year-first dates (2026-04-13, 2026/04/13) are never ambiguous. Read them
    # as such: pandas would otherwise swap month and day when asked dayfirst=True.
    if text.str.fullmatch(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}([ T].*)?").all():
        out = pd.to_datetime(text.str.replace(r"[/.]", "-", regex=True), format="ISO8601",
                             errors="coerce")
        if out.isna().any():
            raise DataError(f"Could not read the date '{text[out.isna()].iloc[0]}'.")
        return out

    def attempt(df_flag: bool) -> pd.Series:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return pd.to_datetime(text, dayfirst=df_flag, format="mixed", errors="coerce")

    if dayfirst is not None:
        out = attempt(dayfirst)
        if out.isna().any():
            bad = text[out.isna()].iloc[0]
            raise DataError(f"Could not read the date '{bad}'.")
        return out

    month_first, day_first = attempt(False), attempt(True)
    ok_m, ok_d = not month_first.isna().any(), not day_first.isna().any()
    if ok_m and ok_d and month_first.equals(day_first):
        return month_first  # e.g. ISO dates 2026-04-13: no ambiguity
    if ok_m and ok_d:
        # Both readings are valid dates. Prefer the one that is in time order.
        mono_m = month_first.is_monotonic_increasing or month_first.is_monotonic_decreasing
        mono_d = day_first.is_monotonic_increasing or day_first.is_monotonic_decreasing
        if mono_d and not mono_m:
            return day_first
        if mono_m and not mono_d:
            return month_first
        raise DataError(
            "Dates are ambiguous (e.g. 01-02-2026 could be 1 Feb or 2 Jan). "
            "Pass dayfirst=True for DD-MM-YYYY or dayfirst=False for MM-DD-YYYY "
            "(CLI: --dayfirst / --monthfirst)."
        )
    if ok_d:
        return day_first
    if ok_m:
        return month_first
    bad = text[month_first.isna() & day_first.isna()]
    raise DataError(f"Could not read the date '{bad.iloc[0] if len(bad) else text.iloc[0]}'.")


def synthetic_prices(
    n: int = 2520,
    daily_drift: float = 0.0,
    daily_vol: float = 0.01,
    seed: int = 0,
    start_price: float = 100.0,
    start_date: str = "2010-01-01",
) -> pd.Series:
    """A random-walk price series (geometric Brownian motion).

    With ``daily_drift=0`` there is nothing to predict: any strategy that looks
    profitable on this data is profitable by luck. That makes it the perfect
    "known answer" test data.
    """
    rng = np.random.default_rng(seed)
    log_returns = rng.normal(daily_drift - 0.5 * daily_vol**2, daily_vol, n - 1)
    path = start_price * np.exp(np.concatenate([[0.0], np.cumsum(log_returns)]))
    idx = pd.bdate_range(start_date, periods=n, name="Date")
    return pd.Series(path, index=idx, name="synthetic")
