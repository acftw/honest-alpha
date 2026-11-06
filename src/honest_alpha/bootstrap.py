"""Bootstrap confidence intervals for the Sharpe ratio.

We resample the return history many times in blocks of consecutive days
(blocks keep the "calm weeks / crazy weeks" structure of markets) and
recompute the Sharpe each time. The spread of those results shows how much
the Sharpe could change by luck of the draw.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .metrics import PERIODS_PER_YEAR


@dataclass
class BootstrapCI:
    sharpe: float
    low: float
    high: float
    prob_negative: float  # share of resamples with Sharpe <= 0
    n_boot: int
    block: int


def sharpe_ci(
    returns,
    n_boot: int = 2000,
    block: int = 21,
    level: float = 0.95,
    seed: int = 7,
) -> BootstrapCI:
    """Circular block bootstrap CI for the annualised Sharpe ratio."""
    r = np.asarray(returns, dtype=float)
    n = r.size
    if n < block * 2:
        raise ValueError("Too few observations for the block size")
    rng = np.random.default_rng(seed)
    n_blocks = int(np.ceil(n / block))
    starts = rng.integers(0, n, size=(n_boot, n_blocks))
    offsets = np.arange(block)
    idx = ((starts[:, :, None] + offsets) % n).reshape(n_boot, -1)[:, :n]
    samples = r[idx]
    sd = samples.std(axis=1, ddof=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        boot = np.where(sd > 0, samples.mean(axis=1) / sd, 0.0) * np.sqrt(PERIODS_PER_YEAR)
    alpha = (1 - level) / 2
    point = r.mean() / r.std(ddof=1) * np.sqrt(PERIODS_PER_YEAR)
    return BootstrapCI(
        sharpe=float(point),
        low=float(np.quantile(boot, alpha)),
        high=float(np.quantile(boot, 1 - alpha)),
        prob_negative=float(np.mean(boot <= 0)),
        n_boot=n_boot,
        block=block,
    )
