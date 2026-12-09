"""Scan #3 parameters: Low-Beta Volatility Compression (HV6 / HV100) leader scan.

Values implement the specification as written, with the 10 interpretations approved
on 2026-12-09 (see README). No suggestions adjust these.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class VolatilityCompressionSettings:
    # --- Normalised volatility ceiling (#3) ------------------------------------
    atr_length: int = 14                   # Wilder ATR
    max_natr_pct: float = 2.2              # ATR / close x 100 < 2.2

    # --- Volatility compression (#4, #5) ---------------------------------------
    hv_short: int = 6                      # log-return stdev, sessions
    hv_long: int = 100
    max_hv_ratio: float = 0.55             # HV6 / HV100 < 0.55
    narrow_range_n: int = 4                # NR4; inside day OR NR4 on the latest session

    # --- Orderly retracement (#6) ----------------------------------------------
    swing_lookback: int = 20               # swing high = highest high of the last 20 sessions
    impulse_lookback: int = 40             # impulse low = lowest low in the 40 sessions before it
    min_retracement: float = 0.20          # strictly between 20% and 45%
    max_retracement: float = 0.45

    # --- Fundamental anchor (#7, #8) -------------------------------------------
    min_roic: float = 0.15                 # >= 15%
    max_tax_rate: float = 0.50             # effective tax rate clamp
    surprise_quarters: int = 4             # each of the last 4 reported: actual EPS > estimate

    # --- Stalking list S (wide funnel stage; added 2026-12-09 at user request) ----
    s_max_natr_pct: float = 3.0
    s_max_hv_ratio: float = 0.75
    s_id_nr4_sessions: int = 3             # inside day or NR4 on any of the last 3 sessions
    s_min_retracement: float = 0.15        # 15% < x < 60% (the spec's 60% outer bound)
    s_max_retracement: float = 0.60
    s_require_above_sma200: bool = True    # the concept's "broader uptrend"
    s_min_roic: float = 0.10
    s_min_beats: int = 3                   # of the last 4 reported quarters

    # --- Pending-deal flag (recorded, never filtered) ---------------------------
    deal_range_window: int = 20            # close range over 20 sessions ...
    deal_max_range: float = 0.025          # ... under 2.5%
    deal_max_natr_pct: float = 0.8         # ... with NATR under 0.8%

    # --- Recorded only (#2) -------------------------------------------------------
    fast_sma: int = 50
    slow_sma: int = 200
    sma_slope_lookback: int = 20
    adv_window: int = 20

    # --- Universe (#9) ---------------------------------------------------------
    universe_min_market_cap: float = 1_000_000_000.0
