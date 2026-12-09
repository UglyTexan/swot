"""Scan #4 parameters: Equal-Weight vs Cap-Weight Sector Rotation Constituent Drill-Down.

Implements the spec with the 10 interpretations approved 2026-12-09, and equal weight as the
primary sector gate (user direction, 2026-12-09).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SectorRotationSettings:
    # --- 1. Sector gate --------------------------------------------------------------------------
    gate_basis: str = "ew"             # "ew": equal-weight ETF decides; "cw": cap weight; "either"
    month_sessions: int = 21
    quarter_sessions: int = 63
    gate_sma: int = 50                 # above 50-day SMA AND positive 1-month return

    # --- 2. Constituent filter ---------------------------------------------------------------------
    min_rs_rating: float = 85.0
    min_pct_above_sma200: float = 0.08
    slow_sma: int = 200

    # --- 3. Fundamental quality ----------------------------------------------------------------------
    margin_quarters: int = 12          # current-quarter margin >= mean of the latest 12 (incl. current)

    min_revenue_ttm: float = 100_000_000.0   # (a) below this, or current-quarter numerator <= 0: not meaningful -> fail

    # --- Final short list A (b; approved 2026-12-09): F + group leadership + RS -------------------
    a_min_rs_rating: float = 90.0
    a_top_fraction: float = 1 / 3              # group ranks in the top third of the gate table
    a_statuses: tuple[str, ...] = ("broad", "confirmed")   # backed by equal weight

    adv_window: int = 20
    universe_min_market_cap: float = 1_000_000_000.0
