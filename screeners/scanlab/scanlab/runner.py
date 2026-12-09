"""Generic scan execution: benchmarks -> technical -> fundamentals -> RS rating."""

from __future__ import annotations

import dataclasses
import logging
import threading
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import pandas as pd

from scanlab import relative_strength, sectors
from scanlab.models import ScreenResult
from scanlab.earnings import EarningsCalendar
from scanlab.fundamental_data import FundamentalData
from scanlab.ports import DataUnavailable, EarningsHistorySource, EtfHoldingsSource, FundamentalsSource, PriceSource, RevisionSource, SourceUnauthorized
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
                 industries: Mapping[str, str] | None = None,
                 holdings: EtfHoldingsSource | None = None,
                 benchmarks: Sequence[str] = ("SPY", "QQQ"), max_workers: int = 8,
                 progress_every: int = 250) -> None:
        self._prices = prices
        self._fundamentals = fundamentals
        self._revisions = revisions
        self._earnings = earnings
        self._earnings_history = earnings_history
        self._sectors = dict(sectors or {})
        self._industries = dict(industries or {})
        self._holdings = holdings
        self._benchmarks = tuple(benchmarks)
        self._workers = max_workers
        self._progress_every = progress_every

    def context(self) -> tuple[ScanContext, str]:
        sessions = max(relative_strength.RECORDED_WINDOWS) + 1
        bars = {b: self._prices.daily_bars(b, sessions) for b in self._benchmarks}
        closes = {b: v.close for b, v in bars.items()}
        ctx = ScanContext(relative_strength.benchmark_returns(closes, relative_strength.RECORDED_WINDOWS))
        return ctx, bars[self._benchmarks[0]].as_of

    def _enrich(self, scan: Scan, ctx: ScanContext, symbols: Sequence[str], sessions: int) -> ScanContext:
        """Context only some scans need: profiles always; RS ratings and a sector gate on request."""
        profiles = {s: (self._sectors.get(s), self._industries.get(s)) for s in symbols}
        ratings: dict[str, float | None] = {}
        if getattr(scan, "needs_rs_rating", False):
            def score(sym: str) -> tuple[str, float | None]:
                try:
                    return sym, relative_strength.performance_score(self._prices.daily_bars(sym, sessions).close)
                except SourceUnauthorized:
                    raise
                except Exception:
                    return sym, None
            with ThreadPoolExecutor(max_workers=self._workers) as pool:
                ratings = relative_strength.ratings(dict(pool.map(score, symbols)))
        gate = None
        if hasattr(scan, "group_specs"):
            specs = scan.group_specs()
            closes = {}
            for etf in sectors.specs_etfs(specs):
                try:
                    closes[etf] = self._prices.daily_bars(etf, 130).close
                except DataUnavailable as exc:
                    log.warning("sector gate: %s unavailable: %s", etf, exc)
            members = {}
            for etf in sectors.specs_holdings(specs) if self._holdings else ():
                try:
                    members[etf] = self._holdings.holdings(etf)
                except SourceUnauthorized:
                    raise
                except Exception as exc:
                    log.warning("sector gate: holdings of %s unavailable: %s", etf, exc)
            gate = scan.build_gate(closes, members)
        return dataclasses.replace(ctx, profiles=profiles, rs_ratings=ratings, sector_gate=gate)

    def run(self, scan: Scan, symbols: Sequence[str], full_report: bool = False) -> RunOutput:
        ctx, as_of = self.context()
        ctx = self._enrich(scan, ctx, symbols, max(scan.bars_required, RS_HISTORY, FETCH_SESSIONS))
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
