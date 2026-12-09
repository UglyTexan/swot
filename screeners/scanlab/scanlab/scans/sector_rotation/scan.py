"""Scan #4: Equal-Weight vs Cap-Weight Sector Rotation Constituent Drill-Down."""

from __future__ import annotations

from collections.abc import Mapping

import pandas as pd

from scanlab import metrics
from scanlab.briefing import Briefing
from scanlab.fundamental_data import FundamentalData
from scanlab.models import CriterionResult, PriceBars
from scanlab.scans.base import ListSpec, ScanContext, Suggestion, criterion
from scanlab.scans.sector_rotation.groups import GROUPS
from scanlab.scans.sector_rotation.settings import SectorRotationSettings
from scanlab.sectors import GroupSpec, SectorGate

TECHNICAL = ("sector_gate", "rs_rating_85", "pct_above_sma200_8")
FUNDAMENTAL = ("margin_stability_12q",)
FINAL_TECHNICAL = ("a_group_leadership", "a_rs_rating_90")


class SectorRotationScan:
    name = "sector_rotation"
    settings_type = SectorRotationSettings
    needs_rs_rating = True

    def __init__(self, settings: SectorRotationSettings | None = None) -> None:
        self._s = settings or SectorRotationSettings()

    @property
    def settings(self) -> SectorRotationSettings:
        return self._s

    @property
    def bars_required(self) -> int:
        return self._s.slow_sma + 1

    @property
    def universe_min_market_cap(self) -> float:
        return self._s.universe_min_market_cap

    def group_specs(self) -> list[GroupSpec]:
        return GROUPS

    def build_gate(self, closes: Mapping[str, pd.Series], holdings: Mapping[str, set[str]]) -> SectorGate:
        s = self._s
        return SectorGate.build(GROUPS, closes, s.gate_basis, holdings, s.month_sessions, s.quarter_sessions,
                                s.gate_sma)

    def lists(self) -> dict[str, ListSpec]:
        return {
            "T": ListSpec("Technical: qualifying group (equal weight), RS >= 85, >= 8% over 200d SMA", TECHNICAL),
            "F": ListSpec("Full spec: technical + current margin >= 12-quarter average (gross; net for financials)",
                          TECHNICAL, FUNDAMENTAL),
            "A": ListSpec("Final: F + a top-third group backed by equal weight (broad/confirmed) + RS >= 90",
                          TECHNICAL + FINAL_TECHNICAL, FUNDAMENTAL),
        }

    def record(self, bars: PriceBars, ctx: ScanContext) -> dict[str, float | str | None]:
        f = bars.frame
        out: dict[str, float | str | None] = {
            "adv_usd_20d": metrics.avg_dollar_volume(f["close"], f["volume"], self._s.adv_window)
            if len(f) >= self._s.adv_window else None}
        gate = ctx.sector_gate
        if gate is not None:
            sector, industry = ctx.profiles.get(bars.symbol, (None, None))
            out["industry"] = industry
            gs = gate.groups_for(bars.symbol, sector, industry)
            out["groups"] = ";".join(f"{g.spec.name}:{g.status}" for g in gs) or None
        return out

    def technical(self, bars: PriceBars, ctx: ScanContext) -> list[CriterionResult]:
        s = self._s
        if len(bars) < self.bars_required:
            return [criterion("history_length", float(len(bars)), False, f">= {self.bars_required} bars")]
        close = bars.close
        above = float(close.iloc[-1] / metrics.sma(close, s.slow_sma).iloc[-1] - 1)
        rating = ctx.rs_ratings.get(bars.symbol)
        sector, industry = ctx.profiles.get(bars.symbol, (None, None))
        gate = ctx.sector_gate
        strict = gate.qualifies(bars.symbol, sector, industry)[0] if gate is not None else False
        leaders = (gate.leaders(bars.symbol, sector, industry, s.a_top_fraction, tuple(s.a_statuses))
                   if gate is not None else [])
        return [
            criterion("a_group_leadership", float(len(leaders)), bool(leaders),
                      f"a passing group in the top {s.a_top_fraction:.0%} with status {'/'.join(s.a_statuses)}"),
            criterion("a_rs_rating_90", rating, rating is not None and rating >= s.a_min_rs_rating,
                      f">= {s.a_min_rs_rating:.0f}"),
            criterion("sector_gate", float(strict), strict,
                      f"a group passes (basis {s.gate_basis}): above 50d SMA AND positive 1-month return"),
            criterion("rs_rating_85", rating, rating is not None and rating >= s.min_rs_rating,
                      f">= {s.min_rs_rating:.0f}"),
            criterion("pct_above_sma200_8", above, above >= s.min_pct_above_sma200, f">= {s.min_pct_above_sma200:.0%}"),
        ]

    def fundamental(self, data: FundamentalData, bars: PriceBars) -> list[CriterionResult]:
        s = self._s
        numerator, basis = ("net_income", "net margin (financial)") if data.is_financial else ("gross_profit", "gross margin")
        q = data.statements().quarters
        m = metrics.margin_stability(q, numerator, s.margin_quarters)
        revenue = metrics.ttm(q, "revenue") if len(q) >= 4 else 0.0
        current = getattr(q[0], numerator) if q else None
        meaningful = revenue >= s.min_revenue_ttm and current is not None and current > 0
        diff = None if m is None else m[0] - m[1]
        return [
            criterion("margin_stability_12q", diff, meaningful and m is not None and diff >= 0,
                      f"{basis}: current >= {s.margin_quarters}q average; needs TTM revenue >= "
                      f"${s.min_revenue_ttm / 1e6:.0f}M and current {numerator} > 0"),
        ]

    def suggest(self, briefing: Briefing) -> Suggestion:
        return Suggestion(self._s, "No market-based adjustments for this scan: tested as written.")
