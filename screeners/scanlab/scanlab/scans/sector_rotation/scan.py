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
STALK_TECHNICAL = ("s_sector_gate", "s_rs_rating_70", "s_pct_above_sma200_3")
STALK_FUNDAMENTAL = ("s_margin_stability_12q",)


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
            "S": ListSpec("Stalking: any group above 50d OR up 1m, RS >= 70, >= 3% over 200d, margin ~stable",
                          STALK_TECHNICAL, STALK_FUNDAMENTAL, rank_by_list="F"),
            "T": ListSpec("Technical: qualifying group (equal weight), RS >= 85, >= 8% over 200d SMA", TECHNICAL),
            "F": ListSpec("Full spec: technical + current margin >= 12-quarter average (gross; net for financials)",
                          TECHNICAL, FUNDAMENTAL),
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
        strict, loose = (ctx.sector_gate.qualifies(bars.symbol, sector, industry)[:2]
                         if ctx.sector_gate is not None else (False, False))
        return [
            criterion("s_sector_gate", float(loose), loose, "any of its groups above 50d SMA OR up over 1 month"),
            criterion("s_rs_rating_70", rating, rating is not None and rating >= s.s_min_rs_rating,
                      f">= {s.s_min_rs_rating:.0f}"),
            criterion("s_pct_above_sma200_3", above, above >= s.s_min_pct_above_sma200,
                      f">= {s.s_min_pct_above_sma200:.0%}"),
            criterion("sector_gate", float(strict), strict,
                      f"a group passes (basis {s.gate_basis}): above 50d SMA AND positive 1-month return"),
            criterion("rs_rating_85", rating, rating is not None and rating >= s.min_rs_rating,
                      f">= {s.min_rs_rating:.0f}"),
            criterion("pct_above_sma200_8", above, above >= s.min_pct_above_sma200, f">= {s.min_pct_above_sma200:.0%}"),
        ]

    def fundamental(self, data: FundamentalData, bars: PriceBars) -> list[CriterionResult]:
        s = self._s
        numerator, basis = ("net_income", "net margin (financial)") if data.is_financial else ("gross_profit", "gross margin")
        m = metrics.margin_stability(data.statements().quarters, numerator, s.margin_quarters)
        diff = None if m is None else m[0] - m[1]
        tol = None if m is None else s.s_margin_tolerance * abs(m[1])
        return [
            criterion("s_margin_stability_12q", diff, m is not None and diff >= -tol,
                      f"{basis}: current >= {s.margin_quarters}q avg - {s.s_margin_tolerance:.0%}"),
            criterion("margin_stability_12q", diff, m is not None and diff >= 0,
                      f"{basis}: current >= {s.margin_quarters}q average"),
        ]

    def suggest(self, briefing: Briefing) -> Suggestion:
        return Suggestion(self._s, "No market-based adjustments for this scan: tested as written.")
