"""Scan #1: Anti-Fragile Cash Flow & Negative-Breadth Divergence."""

from __future__ import annotations

import dataclasses
import math

from scanlab import metrics, relative_strength
from scanlab.briefing import CHOPPY, CORRECTION, PULLBACK, STRONG_UPTREND, Briefing
from scanlab.fundamental_data import FundamentalData
from scanlab.models import CriterionResult, PriceBars
from scanlab.scans.base import ListSpec, ScanContext, Suggestion, criterion
from scanlab.scans.antifragile.settings import AntifragileSettings

FUNDAMENTALS = ("ocf_to_ni_ttm", "fcf_yield_ttm", "fcf_margin_yoy_delta", "debt_to_equity",
                "interest_coverage_ttm", "non_financial")

# List A RS margins suggested per regime: (10d, 20d). Starting points for discussion.
_RS_PRESETS = {
    STRONG_UPTREND: (0.01, 0.03, "benchmarks rising: demand real outperformance on both windows"),
    PULLBACK: (0.00, 0.03, "pullback: 20d outperformance is the main test; 10d need only match the benchmarks"),
    CORRECTION: (0.02, 0.05, "broad decline: require a wider margin so only genuine leaders qualify"),
    CHOPPY: (0.01, 0.03, "no clear trend: modest margin on both windows"),
}


class AntifragileScan:
    name = "antifragile"
    settings_type = AntifragileSettings

    def __init__(self, settings: AntifragileSettings | None = None) -> None:
        self._s = settings or AntifragileSettings()

    @property
    def settings(self) -> AntifragileSettings:
        return self._s

    @property
    def bars_required(self) -> int:
        s = self._s
        return max(s.slow_sma + s.sma_slope_lookback, s.high_lookback, max(s.b_return_windows) + 1, 21)

    @property
    def universe_min_market_cap(self) -> float:
        return self._s.universe_min_market_cap

    def lists(self) -> dict[str, ListSpec]:
        adv = f"adv_usd_{self._s.adv_window}d"
        return {
            "A": ListSpec("In play (wide): RS margin vs SPY/QQQ, rising 200SMA, within 15% of high",
                          ("rs_margin_10d", "rs_margin_20d", f"pct_above_sma{self._s.slow_sma}",
                           "proximity_52w_high_wide", adv), FUNDAMENTALS),
            "B": ListSpec("As specified: benchmarks negative, rising 50/200SMA, within 10% of high",
                          tuple(f"return_{w}d" for w in self._s.b_return_windows)
                          + (f"pct_above_sma{self._s.fast_sma}", f"pct_above_sma{self._s.slow_sma}",
                             "proximity_52w_high", adv), FUNDAMENTALS),
        }

    # ------------------------------------------------------------------ technical
    def technical(self, bars: PriceBars, ctx: ScanContext) -> list[CriterionResult]:
        s = self._s
        if len(bars) < self.bars_required:
            return [criterion("history_length", float(len(bars)), False, f">= {self.bars_required} bars")]
        close, high, volume = bars.close, bars.frame["high"], bars.frame["volume"]
        bench = {k: v for k, v in ctx.benchmark_returns.items() if k in s.benchmarks}
        out: list[CriterionResult] = []

        # List B: absolute return >= 0 while benchmarks are negative (as specified)
        for w in s.b_return_windows:
            ret = metrics.period_return(close, w)
            flags = [r[w] < 0 for r in bench.values()]
            regime = all(flags) if s.b_require_all_benchmarks_negative else any(flags)
            out.append(criterion(f"return_{w}d", ret, ret >= s.b_min_stock_return and regime,
                                 f">= {s.b_min_stock_return:.0%} & benchmarks < 0"))

        # List A: RS margin over every benchmark
        for w, margin in ((10, s.a_rs_margin_10d), (20, s.a_rs_margin_20d)):
            m = relative_strength.min_excess(close, bench, w)
            out.append(criterion(f"rs_margin_{w}d", m, m >= margin, f">= {margin:+.1%} vs each benchmark"))

        last = float(close.iloc[-1])
        for length in (s.fast_sma, s.slow_sma):
            line = metrics.sma(close, length)
            ok = last > line.iloc[-1] and metrics.is_rising(line, s.sma_slope_lookback)
            out.append(criterion(f"pct_above_sma{length}", last / line.iloc[-1] - 1, ok,
                                 f"> 0 & SMA rising over {s.sma_slope_lookback}d"))

        prox = metrics.proximity_to_high(high, close, s.high_lookback)
        out.append(criterion("proximity_52w_high", prox, prox >= s.b_min_proximity_to_high,
                             f">= {s.b_min_proximity_to_high:.0%}"))
        out.append(criterion("proximity_52w_high_wide", prox, prox >= s.a_min_proximity_to_high,
                             f">= {s.a_min_proximity_to_high:.0%}"))

        adv = metrics.avg_dollar_volume(close, volume, s.adv_window)
        out.append(criterion(f"adv_usd_{s.adv_window}d", adv, adv >= s.min_avg_dollar_volume,
                             f">= ${s.min_avg_dollar_volume / 1e6:.0f}M"))
        return out

    # ---------------------------------------------------------------- fundamental
    def record(self, bars: PriceBars, ctx: ScanContext) -> dict[str, float | None]:
        return {}

    def fundamental(self, data: FundamentalData, bars: PriceBars) -> list[CriterionResult]:
        snap = data.statements()
        s, q = self._s, snap.quarters
        ocf, ni = metrics.ttm(q, "operating_cash_flow"), metrics.ttm(q, "net_income")
        fcf, rev = metrics.ttm(q, "free_cash_flow"), metrics.ttm(q, "revenue")
        fcf_prior, rev_prior = metrics.ttm(q, "free_cash_flow", 4), metrics.ttm(q, "revenue", 4)
        ebit, interest = metrics.ttm(q, "operating_income"), metrics.ttm(q, "interest_expense")

        accrual = metrics.safe_ratio(ocf, ni)                      # NI <= 0 -> None -> fail
        fcf_yield = metrics.safe_ratio(fcf, snap.market_cap_at(float(bars.close.iloc[-1])))
        margin, margin_prior = metrics.safe_ratio(fcf, rev), metrics.safe_ratio(fcf_prior, rev_prior)
        margin_delta = None if margin is None or margin_prior is None else margin - margin_prior
        d_to_e = metrics.safe_ratio(snap.total_debt, snap.total_equity)  # equity <= 0 -> fail
        coverage = metrics.interest_coverage(ebit, interest)

        expansion_ok = (not s.require_fcf_margin_expansion) or (margin_delta is not None and margin_delta > 0)
        return [
            criterion("ocf_to_ni_ttm", accrual, accrual is not None and accrual >= s.min_ocf_to_net_income,
                      f">= {s.min_ocf_to_net_income}"),
            criterion("fcf_yield_ttm", fcf_yield, fcf_yield is not None and fcf_yield >= s.min_fcf_yield,
                      f">= {s.min_fcf_yield:.1%}"),
            criterion("fcf_margin_yoy_delta", margin_delta, expansion_ok, "> 0"),
            criterion("debt_to_equity", d_to_e, d_to_e is not None and d_to_e < s.max_debt_to_equity,
                      f"< {s.max_debt_to_equity}"),
            criterion("interest_coverage_ttm", None if math.isinf(coverage) else coverage,
                      coverage > s.min_interest_coverage, f"> {s.min_interest_coverage}x"),
            criterion("non_financial", float(not data.is_financial),
                      not (s.exclude_financials and data.is_financial),
                      "not Financial Services (FCF yield, D/E, coverage don't apply)"),
        ]

    # ------------------------------------------------------------------ suggest
    def suggest(self, briefing: Briefing) -> Suggestion:
        """Adjusts List A RS margins only. List B and fundamentals are never touched."""
        m10, m20, why = _RS_PRESETS[briefing.label]
        new = dataclasses.replace(self._s, a_rs_margin_10d=m10, a_rs_margin_20d=m20)
        return Suggestion(new, f"{briefing.label}: {why}")
