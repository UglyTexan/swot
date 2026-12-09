"""Orchestration: universe -> technical gate -> fundamental gate."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor

from antifragile import metrics
from antifragile.config import Thresholds
from antifragile.gates import FundamentalGate, MarketRegime, TechnicalGate
from antifragile.models import ScreenResult
from antifragile.ports import DataUnavailable, FundamentalsSource, PriceSource, SourceUnauthorized

log = logging.getLogger(__name__)


class AntiFragileScreener:
    def __init__(
        self,
        prices: PriceSource,
        fundamentals: FundamentalsSource,
        thresholds: Thresholds | None = None,
        max_workers: int = 8,
    ) -> None:
        self._prices = prices
        self._fundamentals = fundamentals
        self._t = thresholds or Thresholds()
        self._max_workers = max_workers

    def market_regime(self) -> MarketRegime:
        returns = {}
        for sym in self._t.benchmarks:
            close = self._prices.daily_bars(sym, max(self._t.return_windows) + 1).frame["close"]
            returns[sym] = {w: metrics.period_return(close, w) for w in self._t.return_windows}
        return MarketRegime(returns, self._t.require_all_benchmarks_negative)

    def run(
        self,
        symbols: Iterable[str],
        regime: MarketRegime | None,
        full_report: bool = False,
    ) -> list[ScreenResult]:
        """
        regime: pass `market_regime()` to enforce benchmark divergence, or None to skip it.
        full_report: evaluate fundamentals even for technical failures (costs ~4x API calls).
        """
        technical = TechnicalGate(self._t, regime)
        fundamental = FundamentalGate(self._t)

        def screen_one(symbol: str) -> ScreenResult:
            result = ScreenResult(symbol)
            try:
                result.criteria += technical.evaluate(self._prices.daily_bars(symbol, self._t.bars_required))
                if result.passed or full_report:
                    result.criteria += fundamental.evaluate(self._fundamentals.fundamentals(symbol))
            except SourceUnauthorized:
                raise
            except (DataUnavailable, ValueError) as exc:
                result.error = str(exc)
            except Exception as exc:  # one bad ticker must not kill the scan
                log.warning("%s: unexpected error: %s", symbol, exc)
                result.error = f"{type(exc).__name__}: {exc}"
            return result

        with ThreadPoolExecutor(max_workers=self._max_workers) as pool:
            return list(pool.map(screen_one, symbols))
