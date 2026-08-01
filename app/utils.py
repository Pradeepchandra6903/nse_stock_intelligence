"""Shared utilities."""

import logging
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger("nse_intelligence")


def setup_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def to_fyers_symbol(symbol: str) -> str:
    """Convert NSE ticker to Fyers format NSE:SYMBOL-EQ."""
    s = symbol.strip().upper()
    if ":" in s:
        return s
    return f"NSE:{s}-EQ"


def from_fyers_symbol(fyers_sym: str) -> str:
    """Extract bare NSE symbol from Fyers format."""
    s = fyers_sym.upper()
    if ":" in s:
        s = s.split(":")[-1]
    if s.endswith("-EQ"):
        s = s[:-3]
    return s


def percentile_score(series: pd.Series, value: float, inverse: bool = False) -> float:
    """Percentile rank 0-100 within series; inverse flips for lower-is-better metrics."""
    clean = series.dropna()
    if clean.empty or pd.isna(value):
        return float("nan")
    rank = (clean < value).sum() / len(clean) * 100
    if inverse:
        rank = 100 - rank
    return float(np.clip(rank, 0, 100))


def safe_float(val: Any, default: float = float("nan")) -> float:
    try:
        if val is None or (isinstance(val, float) and np.isnan(val)):
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def cagr(values: list[float], years: int) -> float:
    """Compound annual growth rate."""
    if not values or len(values) < 2 or years <= 0:
        return float("nan")
    start, end = values[0], values[-1]
    if start <= 0 or end <= 0:
        return float("nan")
    return (end / start) ** (1 / years) - 1
