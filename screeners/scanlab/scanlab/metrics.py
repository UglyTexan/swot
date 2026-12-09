"""Pure metric calculations. Every function is deterministic and side-effect free."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from scanlab.models import FundamentalSnapshot, Quarter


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


# --------------------------------------------------------------- scan #3 measures
def roic(snap: FundamentalSnapshot, max_tax_rate: float = 0.50) -> float | None:
    """TTM operating income x (1 - effective tax rate) / (total debt + equity - cash).

    Tax rate = TTM income tax / TTM pretax income, clamped to [0, max_tax_rate].
    None when inputs are missing or invested capital is not positive.
    """
    q = snap.quarters[:4]
    if len(q) < 4 or snap.cash is None or any(x.pretax_income is None or x.income_tax is None for x in q):
        return None
    pretax = sum(x.pretax_income for x in q)
    tax = sum(x.income_tax for x in q)
    rate = min(max(tax / pretax, 0.0), max_tax_rate) if pretax > 0 else 0.0
    nopat = sum(x.operating_income for x in q) * (1.0 - rate)
    return safe_ratio(nopat, snap.total_debt + snap.total_equity - snap.cash)


def wilder_atr(frame: pd.DataFrame, length: int) -> pd.Series:
    """Wilder ATR (RMA of true range, seeded with an SMA), as TradingView's ta.atr."""
    high, low, prev = frame["high"], frame["low"], frame["close"].shift(1)
    tr = pd.concat([high - low, (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1)
    tr.iloc[0] = high.iloc[0] - low.iloc[0]
    values = tr.to_numpy(dtype=float)
    out = np.full(len(values), np.nan)
    if len(values) >= length:
        out[length - 1] = values[:length].mean()
        for i in range(length, len(values)):
            out[i] = (out[i - 1] * (length - 1) + values[i]) / length
    return pd.Series(out, index=frame.index)


def historical_volatility(close: pd.Series, length: int) -> float:
    """Sample stdev of the last `length` daily log returns (not annualised; ratios cancel it)."""
    rets = np.log(close / close.shift(1)).iloc[-length:]
    return float(rets.std(ddof=1))


def is_inside_day(frame: pd.DataFrame) -> bool:
    h, l = frame["high"], frame["low"]
    return bool(h.iloc[-1] < h.iloc[-2] and l.iloc[-1] > l.iloc[-2])


def is_narrow_range(frame: pd.DataFrame, n: int = 4) -> bool:
    """Today's range strictly smaller than each of the prior n-1 sessions (ties fail)."""
    rng = (frame["high"] - frame["low"]).iloc[-n:].to_numpy()
    return bool((rng[-1] < rng[:-1]).all())


@dataclass(frozen=True)
class Retracement:
    fraction: float | None     # (swing high - close) / (swing high - impulse low)
    swing_high_age: int        # sessions since the swing high (0 = today)
    swing_high: float
    impulse_low: float


def retracement(frame: pd.DataFrame, swing_lookback: int, impulse_lookback: int) -> Retracement:
    """Swing high = highest high of the last `swing_lookback` sessions (latest if tied);
    impulse low = lowest low in the `impulse_lookback` sessions before it."""
    high, low, close = frame["high"].to_numpy(), frame["low"].to_numpy(), frame["close"].to_numpy()
    n = len(high)
    window = high[n - swing_lookback:]
    pos = n - swing_lookback + (len(window) - 1 - int(np.argmax(window[::-1])))
    start = max(0, pos - impulse_lookback)
    if pos - start < 1:
        return Retracement(None, n - 1 - pos, float(high[pos]), float("nan"))
    imp_low = float(low[start:pos].min())
    leg = high[pos] - imp_low
    frac = float((high[pos] - close[-1]) / leg) if leg > 0 else None
    return Retracement(frac, n - 1 - pos, float(high[pos]), imp_low)


def margin_stability(quarters: Sequence[Quarter], numerator: str, n: int = 12) -> tuple[float, float] | None:
    """(current-quarter margin, mean margin over the latest n quarters incl. current).

    None when fewer than n quarters, a missing numerator, or non-positive revenue.
    """
    q = quarters[:n]
    if len(q) < n or any(getattr(x, numerator) is None or x.revenue <= 0 for x in q):
        return None
    margins = [getattr(x, numerator) / x.revenue for x in q]
    return margins[0], sum(margins) / n
