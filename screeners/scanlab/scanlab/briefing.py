"""Pre-scan market briefing: what the tape is saying, and a regime label.

The label is rule-based and documented below so it can be audited and, later,
evaluated against forward returns like any other filter.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from scanlab import metrics
from scanlab.ports import MarketSnapshotSource

BENCHMARKS: tuple[str, ...] = ("SPY", "QQQ")
RETURN_WINDOWS: tuple[int, ...] = (5, 10, 20, 50)

STRONG_UPTREND = "Strong uptrend"
PULLBACK = "Pullback in uptrend"
CORRECTION = "Correction"
CHOPPY = "Choppy"


@dataclass(frozen=True)
class BenchmarkState:
    symbol: str
    returns: dict[int, float]
    pct_vs_sma50: float
    pct_vs_sma200: float
    drawdown_52w: float


@dataclass(frozen=True)
class Breadth:
    universe: int
    pct_above_sma50: float
    pct_above_sma200: float
    new_highs: int
    new_lows: int


@dataclass(frozen=True)
class Briefing:
    as_of: str
    benchmarks: dict[str, BenchmarkState]
    breadth: Breadth
    vix: float
    vix_change_10d: float
    ten_year: float
    ten_year_change_20d_bp: float
    label: str

    def to_dict(self) -> dict:
        return asdict(self)

    def render(self) -> str:
        lines = [f"MARKET BRIEFING  (as of {self.as_of})", ""]
        hdr = "         " + "".join(f"{w:>3}d     " for w in RETURN_WINDOWS) + "vs50SMA  vs200SMA  off52wHigh"
        lines.append(hdr)
        for b in self.benchmarks.values():
            rets = "".join(f"{b.returns[w]:+7.2%}  " for w in RETURN_WINDOWS)
            lines.append(f"  {b.symbol:<5}  {rets}{b.pct_vs_sma50:+7.2%}  {b.pct_vs_sma200:+7.2%}   {b.drawdown_52w:+7.2%}")
        br = self.breadth
        lines += [
            "",
            f"  Breadth ({br.universe} stocks): {br.pct_above_sma50:.1%} above 50SMA, "
            f"{br.pct_above_sma200:.1%} above 200SMA; new 52w highs {br.new_highs} / lows {br.new_lows}",
            f"  VIX {self.vix:.2f} ({self.vix_change_10d:+.2f} over 10d)",
            f"  10Y yield {self.ten_year:.2f}% ({self.ten_year_change_20d_bp:+.0f} bp over 20d)",
            "",
            f"  REGIME LABEL: {self.label}",
        ]
        return "\n".join(lines)


def classify(spy: BenchmarkState, breadth: Breadth) -> str:
    """
    Correction:      SPY >= 10% off its 52w high, or below its 200-day SMA.
    Strong uptrend:  SPY above 50 and 200 SMA, within 3% of high, >= 50% of stocks above 50SMA.
    Pullback:        SPY above 200 SMA but below its 50 SMA or 3-10% off its high.
    Choppy:          anything else.
    """
    if spy.drawdown_52w <= -0.10 or spy.pct_vs_sma200 < 0:
        return CORRECTION
    if spy.pct_vs_sma50 > 0 and spy.drawdown_52w > -0.03 and breadth.pct_above_sma50 >= 0.50:
        return STRONG_UPTREND
    if spy.pct_vs_sma50 <= 0 or spy.drawdown_52w <= -0.03:
        return PULLBACK
    return CHOPPY


class BriefingBuilder:
    def __init__(self, source: MarketSnapshotSource) -> None:
        self._src = source

    def build(self, universe: set[str]) -> Briefing:
        benches = {sym: self._benchmark(sym) for sym in BENCHMARKS}
        breadth = self._breadth(universe)
        vix = self._src.index_history("^VIX", 15)
        tny = self._src.treasury_10y(25)
        spy_hist = self._src.index_history("SPY", 5)
        return Briefing(
            as_of=spy_hist.index[-1].strftime("%Y-%m-%d"),
            benchmarks=benches,
            breadth=breadth,
            vix=float(vix.iloc[-1]),
            vix_change_10d=float(vix.iloc[-1] - vix.iloc[-11]),
            ten_year=float(tny.iloc[-1]),
            ten_year_change_20d_bp=float((tny.iloc[-1] - tny.iloc[-21]) * 100),
            label=classify(benches["SPY"], breadth),
        )

    def _benchmark(self, sym: str) -> BenchmarkState:
        close = self._src.index_history(sym, 260)
        return BenchmarkState(
            symbol=sym,
            returns={w: metrics.period_return(close, w) for w in RETURN_WINDOWS},
            pct_vs_sma50=float(close.iloc[-1] / metrics.sma(close, 50).iloc[-1] - 1),
            pct_vs_sma200=float(close.iloc[-1] / metrics.sma(close, 200).iloc[-1] - 1),
            drawdown_52w=metrics.drawdown_from_high(close, 252),
        )

    def _breadth(self, universe: set[str]) -> Breadth:
        q = self._src.exchange_quotes(universe).dropna(subset=["price"])
        return Breadth(
            universe=len(q),
            pct_above_sma50=float((q["price"] > q["priceAvg50"]).mean()),
            pct_above_sma200=float((q["price"] > q["priceAvg200"]).mean()),
            new_highs=int((q["dayHigh"] >= q["yearHigh"]).sum()),
            new_lows=int((q["dayLow"] <= q["yearLow"]).sum()),
        )
