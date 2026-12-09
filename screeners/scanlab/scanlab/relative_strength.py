"""Relative strength: shared by every scan and recorded on every run.

Two measures:
- Excess return (RS margin): stock return minus benchmark return over a window, in
  return units (0.03 = 3 percentage points). Recorded per benchmark and window.
- RS rating: 1-99 percentile of a weighted 12-month performance score across the
  scanned universe (40% last quarter, 20% each for the three quarters before it).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import pandas as pd

from scanlab import metrics

RECORDED_WINDOWS: tuple[int, ...] = (5, 10, 20, 50)
_RATING_QUARTERS = (63, 126, 189, 252)
_RATING_WEIGHTS = (0.4, 0.2, 0.2, 0.2)


def benchmark_returns(closes: Mapping[str, pd.Series], windows: Sequence[int]) -> dict[str, dict[int, float]]:
    return {sym: {w: metrics.period_return(c, w) for w in windows} for sym, c in closes.items()}


def excess_returns(close: pd.Series, bench: Mapping[str, Mapping[int, float]],
                   windows: Sequence[int]) -> dict[str, float]:
    """{'rs_20d_vs_SPY': 0.051, ...} for every benchmark/window pair."""
    out: dict[str, float] = {}
    for w in windows:
        stock = metrics.period_return(close, w)
        for sym, rets in bench.items():
            out[f"rs_{w}d_vs_{sym}"] = stock - rets[w]
    return out


def min_excess(close: pd.Series, bench: Mapping[str, Mapping[int, float]], window: int) -> float:
    """Worst-case margin over all benchmarks: >= X means the stock beat every benchmark by X."""
    stock = metrics.period_return(close, window)
    return min(stock - rets[window] for rets in bench.values())


def performance_score(close: pd.Series) -> float | None:
    """Weighted performance for the RS rating; None with under a year of history."""
    if len(close) <= _RATING_QUARTERS[-1]:
        return None
    return sum(wt * metrics.period_return(close, n) for wt, n in zip(_RATING_WEIGHTS, _RATING_QUARTERS))


def ratings(scores: Mapping[str, float | None]) -> dict[str, float | None]:
    """Percentile rank 1-99 among symbols that have a score."""
    valid = pd.Series({k: v for k, v in scores.items() if v is not None}, dtype=float)
    if len(valid) > 1:
        ranked = ((valid.rank() - 1) / (len(valid) - 1) * 98 + 1).round()
    else:
        ranked = pd.Series(50.0, index=valid.index)
    return {k: (float(ranked[k]) if k in ranked.index else None) for k in scores}
