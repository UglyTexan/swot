"""Scan #1 parameters.

List B = the rules exactly as originally specified. Never changed by suggestions.
List A = the wider "in play" list (approved structure: rising 200SMA, within 15% of
the 52w high, RS margin vs SPY/QQQ instead of "benchmarks must be negative").
Fundamentals are identical for both lists.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AntifragileSettings:
    # --- Fundamental gate (both lists, as specified) ---------------------
    min_ocf_to_net_income: float = 1.10
    min_fcf_yield: float = 0.045
    require_fcf_margin_expansion: bool = True
    max_debt_to_equity: float = 0.60
    min_interest_coverage: float = 8.0

    # --- List B: technical gate as specified ------------------------------
    b_return_windows: tuple[int, ...] = (10, 20)
    b_min_stock_return: float = 0.0
    b_require_all_benchmarks_negative: bool = True
    b_min_proximity_to_high: float = 0.90

    # --- List A: wide "in play" technical gate -----------------------------
    a_rs_margin_10d: float = 0.00   # stock 10d return minus EACH benchmark's, at least this
    a_rs_margin_20d: float = 0.03
    a_min_proximity_to_high: float = 0.85

    # --- Shared technical parameters ---------------------------------------
    benchmarks: tuple[str, ...] = ("SPY", "QQQ")
    fast_sma: int = 50
    slow_sma: int = 200
    sma_slope_lookback: int = 20
    high_lookback: int = 252
    adv_window: int = 20
    min_avg_dollar_volume: float = 25_000_000.0

    # --- Universe -----------------------------------------------------------
    exclude_financials: bool = True   # cash-flow/leverage rules don't apply to banks/insurers (2026-12-09)
    universe_min_market_cap: float = 1_000_000_000.0
