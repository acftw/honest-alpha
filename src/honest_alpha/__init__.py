"""honest-alpha: find out whether a trading backtest is real or an illusion."""

from .audit import AuditConfig, AuditReport, run_audit
from .costs import IndianEquityDeliveryCosts, ZeroCosts
from .data import load_csv, synthetic_prices
from .engine import run_backtest
from .strategies import default_grid, momentum, sma_crossover

__all__ = [
    "AuditConfig",
    "AuditReport",
    "IndianEquityDeliveryCosts",
    "ZeroCosts",
    "default_grid",
    "load_csv",
    "momentum",
    "run_audit",
    "run_backtest",
    "sma_crossover",
    "synthetic_prices",
]

__version__ = "0.1.0"
