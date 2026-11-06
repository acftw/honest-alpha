from pathlib import Path

import pytest

from honest_alpha.data import load_csv, synthetic_prices

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def random_walk():
    """10 years of skill-free prices: nothing here is predictable."""
    return synthetic_prices(n=2520, daily_drift=0.0, daily_vol=0.01, seed=42)


@pytest.fixture(scope="session")
def nifty():
    return load_csv(ROOT / "data" / "nifty50.csv", name="NIFTY 50")
