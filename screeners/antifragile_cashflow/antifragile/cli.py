"""Command line entry point: python -m antifragile.cli --help"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

import pandas as pd

from antifragile.config import Thresholds
from antifragile.fmp import FmpClient, FmpFundamentalsSource, FmpPriceSource, FmpUniverseSource
from antifragile.screener import AntiFragileScreener


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Anti-Fragile Cash Flow & Negative-Breadth Divergence screener")
    p.add_argument("--symbols", nargs="*", help="explicit tickers; default = FMP universe")
    p.add_argument("--min-market-cap", type=float, default=1e9, help="universe pre-filter (USD)")
    p.add_argument("--ignore-regime", action="store_true",
                   help="do not require SPY/QQQ to be negative (find candidates in any tape)")
    p.add_argument("--any-benchmark", action="store_true",
                   help="regime holds if ANY benchmark is negative (default: ALL)")
    p.add_argument("--full-report", action="store_true",
                   help="fetch fundamentals for every ticker, not only technical passes")
    p.add_argument("--out", default="antifragile_results.csv")
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--calls-per-minute", type=int, default=300, help="match your FMP plan")
    p.add_argument("-v", "--verbose", action="store_true")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")

    thresholds = Thresholds(universe_min_market_cap=args.min_market_cap,
                            require_all_benchmarks_negative=not args.any_benchmark)
    client = FmpClient(os.environ.get("FMP_API_KEY", "proxy-injected"), calls_per_minute=args.calls_per_minute)
    screener = AntiFragileScreener(FmpPriceSource(client), FmpFundamentalsSource(client),
                                   thresholds, max_workers=args.workers)

    regime = screener.market_regime()
    print(f"Benchmarks: {regime.summary()}")
    windows_negative = {w: regime.is_negative(w) for w in thresholds.return_windows}
    print(f"Negative-breadth regime: {windows_negative}")
    if not args.ignore_regime and not all(windows_negative.values()):
        print("Regime not active: benchmark divergence cannot pass. Use --ignore-regime to scan anyway.")

    symbols = args.symbols or FmpUniverseSource(client, thresholds).symbols()
    print(f"Screening {len(symbols)} symbols...")
    results = screener.run(symbols, None if args.ignore_regime else regime, full_report=args.full_report)

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame([r.as_row() for r in results])
    frame.sort_values(["passed", "symbol"], ascending=[False, True]).to_csv(args.out, index=False)
    winners = [r for r in results if r.passed]
    print(f"\n{len(winners)} passed / {len(results)} screened -> {args.out}")
    for r in winners:
        print(f"\n{r.symbol}")
        for c in r.criteria:
            print(f"  {c.describe()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
