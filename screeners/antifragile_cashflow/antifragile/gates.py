"""Screening rules. Each gate turns plain data into a list of CriterionResult."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from antifragile import metrics
from antifragile.config import Thresholds
from antifragile.models import CriterionResult, FundamentalSnapshot, PriceBars


class FundamentalGate:
    """Cash-flow quality and balance-sheet insulation."""

    def __init__(self, thresholds: Thresholds) -> None:
        self._t = thresholds

    def evaluate(self, snap: FundamentalSnapshot) -> list[CriterionResult]:
        t, q = self._t, snap.quarters
        ocf, ni = metrics.ttm(q, "operating_cash_flow"), metrics.ttm(q, "net_income")
        fcf, rev = metrics.ttm(q, "free_cash_flow"), metrics.ttm(q, "revenue")
        fcf_prior, rev_prior = metrics.ttm(q, "free_cash_flow", 4), metrics.ttm(q, "revenue", 4)
        ebit, interest = metrics.ttm(q, "operating_income"), metrics.ttm(q, "interest_expense")

        # Negative NI makes OCF/NI meaningless; treat as a fail, not a pass.
        accrual = metrics.safe_ratio(ocf, ni)
        fcf_yield = metrics.safe_ratio(fcf, snap.market_cap)
        margin = metrics.safe_ratio(fcf, rev)
        margin_prior = metrics.safe_ratio(fcf_prior, rev_prior)
        margin_delta = None if margin is None or margin_prior is None else margin - margin_prior
        # Negative equity = balance sheet already impaired; fail it.
        d_to_e = metrics.safe_ratio(snap.total_debt, snap.total_equity)
        coverage = metrics.interest_coverage(ebit, interest)

        expansion_ok = (not t.require_fcf_margin_expansion) or (
            margin_delta is not None and margin_delta > 0
        )
        return [
            _crit("ocf_to_ni_ttm", accrual, accrual is not None and accrual >= t.min_ocf_to_net_income,
                  f">= {t.min_ocf_to_net_income}"),
            _crit("fcf_yield_ttm", fcf_yield, fcf_yield is not None and fcf_yield >= t.min_fcf_yield,
                  f">= {t.min_fcf_yield:.1%}"),
            _crit("fcf_margin_yoy_delta", margin_delta, expansion_ok, "> 0"),
            _crit("debt_to_equity", d_to_e, d_to_e is not None and d_to_e < t.max_debt_to_equity,
                  f"< {t.max_debt_to_equity}"),
            _crit("interest_coverage_ttm", None if math.isinf(coverage) else coverage,
                  coverage > t.min_interest_coverage, f"> {t.min_interest_coverage}x"),
        ]


@dataclass(frozen=True)
class MarketRegime:
    """Benchmark returns per window, e.g. {"SPY": {10: -0.021, 20: -0.034}}."""

    benchmark_returns: Mapping[str, Mapping[int, float]]
    require_all_negative: bool

    def is_negative(self, window: int) -> bool:
        flags = [r[window] < 0 for r in self.benchmark_returns.values()]
        return all(flags) if self.require_all_negative else any(flags)

    def summary(self) -> str:
        parts = [
            f"{sym} " + " ".join(f"{w}d={r:+.2%}" for w, r in sorted(rets.items()))
            for sym, rets in self.benchmark_returns.items()
        ]
        return "; ".join(parts)


class TechnicalGate:
    """Relative-strength divergence, structural floor, liquidity."""

    def __init__(self, thresholds: Thresholds, regime: MarketRegime | None) -> None:
        """`regime=None` skips the benchmark-must-be-negative requirement."""
        self._t = thresholds
        self._regime = regime

    def evaluate(self, bars: PriceBars) -> list[CriterionResult]:
        t = self._t
        if len(bars) < t.bars_required:
            return [CriterionResult("history_length", False, float(len(bars)), f">= {t.bars_required} bars")]
        close, high, volume = bars.frame["close"], bars.frame["high"], bars.frame["volume"]
        results: list[CriterionResult] = []

        for w in t.return_windows:
            ret = metrics.period_return(close, w)
            regime_ok = self._regime is None or self._regime.is_negative(w)
            label = f">= {t.min_stock_return:.0%}" + ("" if self._regime is None else " & benchmarks < 0")
            results.append(_crit(f"return_{w}d", ret, ret >= t.min_stock_return and regime_ok, label))

        last = float(close.iloc[-1])
        for length in (t.fast_sma, t.slow_sma):
            line = metrics.sma(close, length)
            ok = last > line.iloc[-1] and metrics.is_rising(line, t.sma_slope_lookback)
            results.append(_crit(f"pct_above_sma{length}", last / line.iloc[-1] - 1, ok,
                                 f"> 0 & SMA rising over {t.sma_slope_lookback}d"))

        prox = metrics.proximity_to_high(high, close, t.high_lookback)
        results.append(_crit("proximity_52w_high", prox, prox >= t.min_proximity_to_high,
                             f">= {t.min_proximity_to_high:.0%}"))

        adv = metrics.avg_dollar_volume(close, volume, t.adv_window)
        results.append(_crit(f"adv_usd_{t.adv_window}d", adv, adv >= t.min_avg_dollar_volume,
                             f">= ${t.min_avg_dollar_volume / 1e6:.0f}M"))
        return results


def _crit(name: str, value: float | None, passed: bool, threshold: str) -> CriterionResult:
    return CriterionResult(name=name, passed=bool(passed), value=value, threshold=threshold)
