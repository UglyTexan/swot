"""Pure metric calculations. Every function is deterministic and side-effect free."""

from __future__ import annotations

import math
from collections.abc import Sequence

import pandas as pd

from scanlab.models import Quarter


def ttm(quarters: Sequence[Quarter], attr: str, offset: int = 0) -> float:
    """Sum of four quarters starting at `offset` (0 = latest TTM, 4 = prior-year TTM)."""
    window = quarters[offset : offset + 4]
    if len(window) < 4:
        raise ValueError(f"need {offset + 4} quarters for TTM, have {len(quarters)}")
    return float(sum(getattr(q, attr) for q in window))


def safe_ratio(numerator: float, denominator: float) -> float | None:
    """None when the denominator is non-positive: the ratio carries no meaning."""
    if denominator <= 0:
        return None
    return numerator / denominator


def interest_coverage(ebit: float, interest_expense: float) -> float:
    """Zero interest expense = no debt service burden = infinite coverage."""
    if interest_expense <= 0:
        return math.inf
    return ebit / interest_expense


def period_return(close: pd.Series, sessions: int) -> float:
    return float(close.iloc[-1] / close.iloc[-1 - sessions] - 1.0)


def sma(close: pd.Series, length: int) -> pd.Series:
    return close.rolling(length).mean()


def is_rising(series: pd.Series, lookback: int) -> bool:
    return bool(series.iloc[-1] > series.iloc[-1 - lookback])


def proximity_to_high(high: pd.Series, close: pd.Series, lookback: int) -> float:
    """Farley proximity: last close as a fraction of the trailing high."""
    return float(close.iloc[-1] / high.iloc[-lookback:].max())


def avg_dollar_volume(close: pd.Series, volume: pd.Series, window: int) -> float:
    return float((close * volume).iloc[-window:].mean())


def drawdown_from_high(close: pd.Series, lookback: int) -> float:
    """Last close vs trailing high, as a negative fraction (-0.05 = 5% below)."""
    return float(close.iloc[-1] / close.iloc[-lookback:].max() - 1.0)
