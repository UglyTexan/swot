"""Scan #2 parameters: Retail Capitulation / Institutional Absorption pocket pivot.

Values implement the specification as written, with the 8 interpretations approved
on 2026-12-09 (see README). No suggestions adjust these.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PocketPivotSettings:
    # --- Trend integrity ------------------------------------------------------
    fast_sma: int = 50
    slow_sma: int = 200
    macd_fast: int = 12                   # weekly MACD, Elder Screen 1
    macd_slow: int = 26
    macd_signal: int = 9
    weekly_include_partial_week: bool = True  # (#2) current week counts, as on a live chart

    # --- Supply exhaustion (#3) ----------------------------------------------
    supply_window: int = 5                # the 5 sessions BEFORE today
    supply_min_days: int = 3
    supply_percentile: float = 0.30       # of log volume over the 60 sessions ending yesterday
    volume_lookback: int = 60

    # --- Pocket pivot trigger --------------------------------------------------
    ema_fast: int = 10
    ema_slow: int = 21
    max_ema_distance: float = 0.02        # (#4) |close / EMA - 1| <= 2%, either EMA
    downday_lookback: int = 10
    pass_if_no_downday: bool = True       # (#5)

    # --- Downside wick rejection (#6) -----------------------------------------
    wick_min_close_position: float = 0.40  # close in upper 60% of the day's range

    # --- Fundamental overlay (#1) ----------------------------------------------
    revision_days: int = 30
    revision_fiscal_year: int = 1         # FY1 = current fiscal year

    # --- Recorded only (#7) ------------------------------------------------------
    pivot_record_lookback: int = 20       # days_since_pocket_pivot looks back this far

    # --- Universe (#8) ---------------------------------------------------------
    universe_min_market_cap: float = 1_000_000_000.0
