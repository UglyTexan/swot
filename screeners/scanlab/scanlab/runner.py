"""Generic scan execution: benchmarks -> technical -> fundamentals -> RS rating."""

from __future__ import annotations

import logging
import threading
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import pandas as pd

from scanlab import relative_strength
from scanlab.models import ScreenResult
from scanlab.earnings import EarningsCalendar
from scanlab.fundamental_data import FundamentalData
from scanlab.ports import DataUnavailable, EarningsHistorySource, FundamentalsSource, PriceSource, RevisionSource, SourceUnauthorized
from scanlab.scans.base import ListSpec, Scan, ScanContext

log = logging.getLogger(__name__)
RS_HISTORY = 253      # sessions for the 12-month RS rating
FETCH_SESSIONS = 400  # fetched per symbol (weekly indicators need ~80 weeks); cached per day


@dataclass
class RunOutput:
    as_of: str
    lists: dict[str, ListSpec]
    context: ScanContext
    results: list[ScreenResult]

    def frame(self) -> pd.DataFrame:
        flat = {k: v.all for k, v in self.lists.items()}
        return pd.DataFrame([r.as_row(flat) for r in self.results])

    def members(self, list_name: str) -> list[ScreenResult]:
        names = self.lists[list_name].all
        return [r for r in self.results if r.passes(names)]


class ScanRunner:
    def __init__(self, prices: PriceSource, fundamentals: FundamentalsSource,
                 revisions: RevisionSource | None = None,
                 earnings: EarningsCalendar | None = None,
                 earnings_history: EarningsHistorySource | None = None,
                 sectors: Mapping[str, str] | None = None,
                 benchmarks: Sequence[str] = ("SPY", "QQQ"), max_workers: int = 8,
                 progress_every: int = 250) -> None:
        self._prices = prices
        self._fundamentals = fundamentals
        self._revisions = revisions
        self._earnings = earnings
        self._earnings_history = earnings_history
        self._sectors = dict(sectors or {})
        self._benchmarks = tuple(benchmarks)
        self._workers = max_workers
        self._progress_every = progress_every

    def context(self) -> tuple[ScanContext, str]:
        sessions = max(relative_strength.RECORDED_WINDOWS) + 1
        bars = {b: self._prices.daily_bars(b, sessions) for b in self._benchmarks}
        closes = {b: v.close for b, v in bars.items()}
        ctx = ScanContext(relative_strength.benchmark_returns(closes, relative_strength.RECORDED_WINDOWS))
        return ctx, bars[self._benchmarks[0]].as_of

    def run(self, scan: Scan, symbols: Sequence[str], full_report: bool = False) -> RunOutput:
        ctx, as_of = self.context()
        timing = self._earnings.timing(as_of) if self._earnings else None
        lists = scan.lists()
        sessions = max(scan.bars_required, RS_HISTORY, FETCH_SESSIONS)
        done, lock = [0], threading.Lock()
        scores: dict[str, float | None] = {}

        def screen_one(symbol: str) -> ScreenResult:
            result = ScreenResult(symbol)
            result.recorded["sector"] = self._sectors.get(symbol)
            if timing is not None:
                result.recorded.update(timing.record(symbol))
            try:
                bars = self._prices.daily_bars(symbol, sessions)
                result.recorded["close"] = float(bars.close.iloc[-1])
                if len(bars) > max(relative_strength.RECORDED_WINDOWS):
                    result.recorded.update(relative_strength.excess_returns(
                        bars.close, ctx.benchmark_returns, relative_strength.RECORDED_WINDOWS))
                scores[symbol] = relative_strength.performance_score(bars.close)
                result.recorded.update(scan.record(bars, ctx))
                result.add(scan.technical(bars, ctx))
                if full_report or any(result.passes(spec.technical) for spec in lists.values()):
                    if any(spec.fundamental for spec in lists.values()):
                        data = FundamentalData(symbol, self._fundamentals, self._revisions,
                                               self._earnings_history, self._sectors.get(symbol))
                        result.add(scan.fundamental(data, bars))
            except SourceUnauthorized:
                raise
            except (DataUnavailable, ValueError) as exc:
                result.error = str(exc)
            except Exception as exc:  # one bad ticker must not kill the scan
                log.warning("%s: unexpected error: %s", symbol, exc)
                result.error = f"{type(exc).__name__}: {exc}"
            with lock:
                done[0] += 1
                if self._progress_every and done[0] % self._progress_every == 0:
                    log.info("progress: %d/%d", done[0], len(symbols))
            return result

        with ThreadPoolExecutor(max_workers=self._workers) as pool:
            results = list(pool.map(screen_one, symbols))

        rating = relative_strength.ratings(scores)
        for r in results:
            r.recorded["rs_rating"] = rating.get(r.symbol)
        return RunOutput(as_of, lists, ctx, results)
