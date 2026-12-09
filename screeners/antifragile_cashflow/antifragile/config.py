"""All tunable screen parameters live here, nowhere else."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Thresholds:
    # --- Fundamental gate -------------------------------------------------
    min_ocf_to_net_income: float = 1.10        # TTM OCF / TTM net income
    min_fcf_yield: float = 0.045               # TTM FCF / market cap
    require_fcf_margin_expansion: bool = True  # TTM FCF margin > prior-year TTM
    max_debt_to_equity: float = 0.60           # total debt / equity (latest Q)
    min_interest_coverage: float = 8.0         # TTM EBIT / TTM interest expense

    # --- Technical gate ---------------------------------------------------
    return_windows: tuple[int, ...] = (10, 20)  # sessions
    min_stock_return: float = 0.0               # each window
    benchmarks: tuple[str, ...] = ("SPY", "QQQ")
    require_all_benchmarks_negative: bool = True  # False = any one negative
    fast_sma: int = 50
    slow_sma: int = 200
    sma_slope_lookback: int = 20                # SMA must exceed its value N sessions ago
    high_lookback: int = 252                    # 52 weeks of sessions
    min_proximity_to_high: float = 0.90         # close / 52w high (Farley)
    adv_window: int = 20
    min_avg_dollar_volume: float = 25_000_000.0

    # --- Universe pre-filter (passed to the data source) ------------------
    universe_min_market_cap: float = 1_000_000_000.0
    universe_exchanges: tuple[str, ...] = field(default=("NYSE", "NASDAQ", "AMEX"))

    @property
    def bars_required(self) -> int:
        """Minimum daily bars needed to evaluate every technical criterion."""
        return max(
            self.slow_sma + self.sma_slope_lookback,
            self.high_lookback,
            max(self.return_windows) + 1,
            self.adv_window,
        )
