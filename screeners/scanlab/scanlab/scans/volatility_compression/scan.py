"""Scan #3: Low-Beta Volatility Compression (HV6 / HV100) leader scan.

All technical rules are evaluated on the latest completed session.
"""

from __future__ import annotations

from scanlab import metrics
from scanlab.briefing import Briefing
from scanlab.fundamental_data import FundamentalData
from scanlab.models import CriterionResult, PriceBars
from scanlab.scans.base import ListSpec, ScanContext, Suggestion, criterion
from scanlab.scans.volatility_compression.settings import VolatilityCompressionSettings

TECHNICAL = ("natr_14", "hv6_hv100_ratio", "inside_day_or_nr4", "retracement_20_45", "above_sma200")
FUNDAMENTAL = ("roic_ttm", "eps_surprise_streak_4q")
STALK_TECHNICAL = ("s_natr", "s_hv_ratio", "s_inside_day_or_nr4_3d", "s_retracement_15_60", "s_above_sma200")
STALK_FUNDAMENTAL = ("s_roic", "s_eps_beats")


class VolatilityCompressionScan:
    name = "volatility_compression"
    settings_type = VolatilityCompressionSettings

    def __init__(self, settings: VolatilityCompressionSettings | None = None) -> None:
        self._s = settings or VolatilityCompressionSettings()

    @property
    def settings(self) -> VolatilityCompressionSettings:
        return self._s

    @property
    def bars_required(self) -> int:
        s = self._s
        return max(s.hv_long + 1, s.swing_lookback + s.impulse_lookback + 1, s.atr_length * 10)

    @property
    def universe_min_market_cap(self) -> float:
        return self._s.universe_min_market_cap

    def lists(self) -> dict[str, ListSpec]:
        return {
            "S": ListSpec("Stalking: loosened rules for visual review, ranked by strict rules passed",
                          STALK_TECHNICAL, STALK_FUNDAMENTAL, rank_by_list="F"),
            "T": ListSpec("Technical: NATR ceiling, HV6/HV100 compression + ID/NR4, orderly retracement, > 200d SMA",
                          TECHNICAL),
            "F": ListSpec("Full spec: technical + ROIC (ROE for financials) >= 15% and 4 straight EPS beats",
                          TECHNICAL, FUNDAMENTAL),
        }

    # ------------------------------------------------------------------ record
    def record(self, bars: PriceBars, ctx: ScanContext) -> dict[str, float | None]:
        """Logged, never filtered: trend context (#2), liquidity, and ID/NR4 detail."""
        s, f = self._s, bars.frame
        close = f["close"]
        out: dict[str, float | None] = {
            "adv_usd_20d": metrics.avg_dollar_volume(close, f["volume"], s.adv_window) if len(f) >= s.adv_window else None,
        }
        for length, tag in ((s.fast_sma, "sma50"), (s.slow_sma, "sma200")):
            if len(f) >= length + s.sma_slope_lookback:
                ma = metrics.sma(close, length)
                out[f"pct_above_{tag}"] = float(close.iloc[-1] / ma.iloc[-1] - 1)
                out[f"{tag}_rising"] = float(metrics.is_rising(ma, s.sma_slope_lookback))
            else:
                out[f"pct_above_{tag}"] = out[f"{tag}_rising"] = None
        if len(f) >= max(s.deal_range_window, s.atr_length * 2):
            win = close.iloc[-s.deal_range_window:]
            natr = metrics.wilder_atr(f, s.atr_length).iloc[-1] / close.iloc[-1] * 100
            out["possible_pending_deal"] = float(win.max() / win.min() - 1 < s.deal_max_range
                                                 and natr < s.deal_max_natr_pct)
        if len(f) >= s.narrow_range_n:
            out["inside_day"] = float(metrics.is_inside_day(f))
            out["nr4"] = float(metrics.is_narrow_range(f, s.narrow_range_n))
        return out

    # --------------------------------------------------------------- technical
    def technical(self, bars: PriceBars, ctx: ScanContext) -> list[CriterionResult]:
        s = self._s
        if len(bars) < self.bars_required:
            return [criterion("history_length", float(len(bars)), False, f">= {self.bars_required} bars")]
        f = bars.frame
        close = f["close"]

        natr = float(metrics.wilder_atr(f, s.atr_length).iloc[-1] / close.iloc[-1] * 100)
        hv_l = metrics.historical_volatility(close, s.hv_long)
        ratio = metrics.historical_volatility(close, s.hv_short) / hv_l if hv_l > 0 else None
        inside, nr = metrics.is_inside_day(f), metrics.is_narrow_range(f, s.narrow_range_n)
        rt = metrics.retracement(f, s.swing_lookback, s.impulse_lookback)
        rt_ok = (rt.fraction is not None and rt.swing_high_age >= 1
                 and s.min_retracement < rt.fraction < s.max_retracement)
        s_rt_ok = (rt.fraction is not None and rt.swing_high_age >= 1
                   and s.s_min_retracement < rt.fraction < s.s_max_retracement)
        recent_id_nr4 = any(metrics.is_inside_day(f.iloc[: len(f) - k]) or
                            metrics.is_narrow_range(f.iloc[: len(f) - k], s.narrow_range_n)
                            for k in range(s.s_id_nr4_sessions))
        above200 = float(close.iloc[-1] / metrics.sma(close, s.slow_sma).iloc[-1] - 1) \
            if len(f) >= s.slow_sma else None
        stalk = [
            criterion("s_natr", natr, natr < s.s_max_natr_pct, f"< {s.s_max_natr_pct}%"),
            criterion("s_hv_ratio", ratio, ratio is not None and ratio < s.s_max_hv_ratio, f"< {s.s_max_hv_ratio}"),
            criterion("s_inside_day_or_nr4_3d", float(recent_id_nr4), recent_id_nr4,
                      f"ID or NR4 within last {s.s_id_nr4_sessions} sessions"),
            criterion("s_retracement_15_60", rt.fraction, s_rt_ok,
                      f"{s.s_min_retracement:.0%} < x < {s.s_max_retracement:.0%} of impulse"),
            criterion("s_above_sma200", above200,
                      (not s.s_require_above_sma200) or (above200 is not None and above200 > 0), "close > 200-day SMA"),
        ]
        return stalk + [
            criterion("natr_14", natr, natr < s.max_natr_pct, f"< {s.max_natr_pct}%"),
            criterion("hv6_hv100_ratio", ratio, ratio is not None and ratio < s.max_hv_ratio, f"< {s.max_hv_ratio}"),
            criterion("inside_day_or_nr4", float(inside) + 2 * float(nr), inside or nr,
                      "1=inside day, 2=NR4, 3=both"),
            criterion("above_sma200", above200, above200 is not None and above200 > 0,
                      "close > 200-day SMA (uptrend; added 2026-12-09 at user request)"),
            criterion("retracement_20_45", rt.fraction, rt_ok,
                      f"{s.min_retracement:.0%} < x < {s.max_retracement:.0%} of impulse, swing high >= 1 day old"),
        ]

    # ------------------------------------------------------------- fundamental
    def fundamental(self, data: FundamentalData, bars: PriceBars) -> list[CriterionResult]:
        s = self._s
        snap = data.statements()
        if data.is_financial:  # ROIC is meaningless for banks/insurers: judge them on ROE instead
            r = metrics.safe_ratio(metrics.ttm(snap.quarters, "net_income"), snap.total_equity)
            basis = "ROE (financial)"
        else:
            r = metrics.roic(snap, s.max_tax_rate)
            basis = "ROIC"
        recent = data.surprises()[: s.surprise_quarters]
        beats = sum(x.beat for x in recent)
        return [
            criterion("s_roic", r, r is not None and r >= s.s_min_roic, f"{basis} >= {s.s_min_roic:.0%}"),
            criterion("s_eps_beats", float(beats), beats >= s.s_min_beats,
                      f">= {s.s_min_beats} beats in last {s.surprise_quarters} quarters"),
            criterion("roic_ttm", r, r is not None and r >= s.min_roic, f"{basis} >= {s.min_roic:.0%}"),
            criterion("eps_surprise_streak_4q", float(beats),
                      len(recent) == s.surprise_quarters and beats == s.surprise_quarters,
                      f"actual EPS > estimate in each of the last {s.surprise_quarters} quarters"),
        ]

    def suggest(self, briefing: Briefing) -> Suggestion:
        return Suggestion(self._s, "No market-based adjustments for this scan: tested as written.")
