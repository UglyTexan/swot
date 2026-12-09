"""Scan #2: Retail Capitulation / Institutional Absorption pocket pivot.

All four technical rule groups are evaluated on TODAY's bar (#7, as written).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from scanlab import metrics
from scanlab.briefing import Briefing
from scanlab.fundamental_data import FundamentalData
from scanlab.models import CriterionResult, PriceBars
from scanlab.scans.base import ListSpec, ScanContext, Suggestion, criterion
from scanlab.scans.pocket_pivot.settings import PocketPivotSettings

TECHNICAL = (
    "price_above_sma50", "sma50_above_sma200", "weekly_macd_hist_rising",   # trend integrity
    "supply_exhaustion_days",                                               # supply exhaustion
    "up_close", "near_10_or_21_ema", "pocket_pivot_volume",                 # pocket pivot trigger
    "wick_undercut", "close_in_upper_60pct",                                # downside wick rejection
)
REVISIONS = ("eps_revision_30d", "revenue_revision_30d")


def ema(series: pd.Series, length: int) -> pd.Series:
    return series.ewm(span=length, adjust=False).mean()


def weekly_macd_histogram(close: pd.Series, fast: int, slow: int, signal: int,
                          include_partial: bool) -> pd.Series:
    weekly = close.resample("W-FRI").last().dropna()
    if not include_partial and len(weekly) and weekly.index[-1] > close.index[-1]:
        weekly = weekly.iloc[:-1]  # drop the unfinished week
    line = ema(weekly, fast) - ema(weekly, slow)
    return line - ema(line, signal)


def pocket_pivot_trigger(frame: pd.DataFrame, s: PocketPivotSettings) -> pd.DataFrame:
    """Per-day trigger components: up close, near an EMA, volume above max down-day volume."""
    close, volume = frame["close"], frame["volume"]
    prev = close.shift(1)
    down_vol = volume.where(close < prev)
    max_down = down_vol.shift(1).rolling(s.downday_lookback, min_periods=1).max()
    dist = pd.concat([(close / ema(close, s.ema_fast) - 1).abs(),
                      (close / ema(close, s.ema_slow) - 1).abs()], axis=1).min(axis=1)
    vol_ok = (volume > max_down) | (max_down.isna() & s.pass_if_no_downday)
    return pd.DataFrame({
        "up_close": close > prev,
        "near_ema": dist <= s.max_ema_distance,
        "volume_ok": vol_ok,
        "distance": dist,
        "volume_ratio": volume / max_down,
    })


class PocketPivotScan:
    name = "pocket_pivot"
    settings_type = PocketPivotSettings

    def __init__(self, settings: PocketPivotSettings | None = None) -> None:
        self._s = settings or PocketPivotSettings()

    @property
    def settings(self) -> PocketPivotSettings:
        return self._s

    @property
    def bars_required(self) -> int:
        s = self._s
        return max(s.slow_sma + 1, s.volume_lookback + s.supply_window + 1, (s.macd_slow + s.macd_signal) * 5 + 10)

    @property
    def universe_min_market_cap(self) -> float:
        return self._s.universe_min_market_cap

    def lists(self) -> dict[str, ListSpec]:
        return {
            "T": ListSpec("Technical: trend + weekly tide, supply exhaustion, pocket pivot, wick rejection",
                          TECHNICAL),
            "F": ListSpec("Full spec: technical + positive 30-day EPS and revenue revisions (FY1)",
                          TECHNICAL, REVISIONS),
        }

    # ------------------------------------------------------------------ record
    def record(self, bars: PriceBars, ctx: ScanContext) -> dict[str, float | None]:
        """Logged, never filtered: (#7) sessions since the last pocket-pivot trigger (0 = today)
        and 20-day average dollar volume (no liquidity floor in this scan, item 8)."""
        f = bars.frame
        adv = metrics.avg_dollar_volume(f["close"], f["volume"], 20) if len(bars) >= 20 else None
        out: dict[str, float | None] = {"adv_usd_20d": adv}
        if len(bars) < self._s.ema_slow + self._s.downday_lookback + 1:
            return out | {"days_since_pocket_pivot": None}
        trig = pocket_pivot_trigger(bars.frame, self._s).tail(self._s.pivot_record_lookback + 1)
        hits = (trig["up_close"] & trig["near_ema"] & trig["volume_ok"]).to_numpy()[::-1]
        idx = np.flatnonzero(hits)
        return out | {"days_since_pocket_pivot": float(idx[0]) if len(idx) else None}

    # --------------------------------------------------------------- technical
    def technical(self, bars: PriceBars, ctx: ScanContext) -> list[CriterionResult]:
        s = self._s
        if len(bars) < self.bars_required:
            return [criterion("history_length", float(len(bars)), False, f">= {self.bars_required} bars")]
        f = bars.frame
        close, high, low, volume = f["close"], f["high"], f["low"], f["volume"]
        c = float(close.iloc[-1])
        out: list[CriterionResult] = []

        # Trend integrity: price > 50 SMA > 200 SMA, weekly MACD histogram rising
        sma50 = float(metrics.sma(close, s.fast_sma).iloc[-1])
        sma200 = float(metrics.sma(close, s.slow_sma).iloc[-1])
        out.append(criterion("price_above_sma50", c / sma50 - 1, c > sma50, "> 0"))
        out.append(criterion("sma50_above_sma200", sma50 / sma200 - 1, sma50 > sma200, "> 0"))
        hist = weekly_macd_histogram(close, s.macd_fast, s.macd_slow, s.macd_signal, s.weekly_include_partial_week)
        slope = float(hist.iloc[-1] - hist.iloc[-2]) if len(hist) >= 2 else None
        out.append(criterion("weekly_macd_hist_rising", slope, slope is not None and slope > 0,
                             "this week > last week"))

        # Supply exhaustion: >= 3 of the 5 sessions before today below the 30th pct of 60d log volume
        logv = np.log(volume.clip(lower=1.0))
        ref = logv.iloc[-1 - s.volume_lookback:-1]
        cutoff = float(ref.quantile(s.supply_percentile))
        window = logv.iloc[-1 - s.supply_window:-1]
        quiet = int((window < cutoff).sum())
        out.append(criterion("supply_exhaustion_days", float(quiet), quiet >= s.supply_min_days,
                             f">= {s.supply_min_days} of prior {s.supply_window} below "
                             f"{s.supply_percentile:.0%} pct of {s.volume_lookback}d log volume"))

        # Pocket pivot trigger (today)
        trig = pocket_pivot_trigger(f, s).iloc[-1]
        ret1 = c / float(close.iloc[-2]) - 1
        out.append(criterion("up_close", ret1, bool(trig["up_close"]), "close > prior close"))
        out.append(criterion("near_10_or_21_ema", float(trig["distance"]), bool(trig["near_ema"]),
                             f"within {s.max_ema_distance:.0%} of {s.ema_fast} or {s.ema_slow} EMA"))
        ratio = trig["volume_ratio"]
        out.append(criterion("pocket_pivot_volume", None if pd.isna(ratio) else float(ratio), bool(trig["volume_ok"]),
                             f"volume > max down-day volume of prior {s.downday_lookback}"))

        # Downside wick rejection (today)
        ema21 = float(ema(close, s.ema_slow).iloc[-1])
        lo, prev_lo, hi = float(low.iloc[-1]), float(low.iloc[-2]), float(high.iloc[-1])
        undercut = min(lo / prev_lo - 1, lo / ema21 - 1)
        out.append(criterion("wick_undercut", undercut, undercut < 0, "low < prior low or < 21 EMA"))
        pos = (c - lo) / (hi - lo) if hi > lo else None
        out.append(criterion("close_in_upper_60pct", pos, pos is not None and pos >= s.wick_min_close_position,
                             f">= {s.wick_min_close_position:.0%} of day's range"))
        return out

    # ------------------------------------------------------------- fundamental
    def fundamental(self, data: FundamentalData, bars: PriceBars) -> list[CriterionResult]:
        s = self._s
        rev = data.revision(s.revision_days, s.revision_fiscal_year)
        if rev is None:
            return []  # (#1a) pending: not enough estimate history yet
        eps, sales = rev.eps_change, rev.revenue_change
        label = f"FY{s.revision_fiscal_year} {rev.period}: {rev.then_taken} -> {rev.now_taken}"
        return [
            criterion("eps_revision_30d", eps, eps is not None and eps > 0, f"> 0 ({label})"),
            criterion("revenue_revision_30d", sales, sales is not None and sales > 0, f"> 0 ({label})"),
        ]

    # ------------------------------------------------------------------ suggest
    def suggest(self, briefing: Briefing) -> Suggestion:
        """No regime-dependent settings were specified for this scan."""
        return Suggestion(self._s, f"{briefing.label}: no adjustable settings for this scan")
