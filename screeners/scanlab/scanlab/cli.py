"""scanlab command line.

  python -m scanlab brief    --scan antifragile        market briefing + suggested settings
  python -m scanlab approve  --scan antifragile --suggested | --set key=value ...
  python -m scanlab run      --scan antifragile        run with APPROVED settings, save run
  python -m scanlab evaluate --scan antifragile        forward returns + filter attribution
  python -m scanlab estimates --refresh                 save consensus snapshots (revision history)
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

import pandas as pd

from scanlab import evaluate as ev
from scanlab.briefing import BriefingBuilder
from scanlab.data.cache import CachedFundamentalsSource, CachedPriceSource
from scanlab.data.fmp import (FmpClient, FmpEarningsCalendarSource, FmpEarningsHistorySource, FmpEtfHoldingsSource, FmpEstimatesSource, FmpFundamentalsSource, FmpMarketSnapshotSource,
                              FmpPriceSource, FmpUniverseSource)
from scanlab.earnings import EarningsCalendar
from scanlab.estimates import EstimateHistory
from scanlab.history import RunStore, SettingsStore
from scanlab.runner import ScanRunner
from scanlab.scans import get_scan
from scanlab.scans.base import settings_from_dict, settings_to_dict

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache"
FUNDAMENTALS_CACHE = ROOT / "cache" / "fundamentals.json.gz"
ESTIMATES_HISTORY = ROOT / "cache" / "estimates_history.json.gz"
DEFAULT_UNIVERSE_CAP = 1_000_000_000.0


class App:
    """Wires adapters to the core once per invocation."""

    def __init__(self, calls_per_minute: int, workers: int) -> None:
        self.client = FmpClient(os.environ.get("FMP_API_KEY", "proxy-injected"), calls_per_minute=calls_per_minute)
        self.prices = CachedPriceSource(FmpPriceSource(self.client), CACHE / "prices")
        self.fundamentals = CachedFundamentalsSource(FmpFundamentalsSource(self.client), FUNDAMENTALS_CACHE)
        self.market = FmpMarketSnapshotSource(self.client)
        self.estimates = EstimateHistory(FmpEstimatesSource(self.client), ESTIMATES_HISTORY)
        self.earnings = EarningsCalendar(FmpEarningsCalendarSource(self.client), CACHE / "earnings")
        self.settings = SettingsStore(ROOT / "settings")
        self.runs = RunStore(ROOT / "runs")
        self.workers = workers
        self._universes: dict[float, FmpUniverseSource] = {}

    def universe(self, min_cap: float) -> list[str]:
        return self._universe(min_cap).symbols()

    def industries(self, min_cap: float) -> dict[str, str]:
        return self._universe(min_cap).industries()

    def sectors(self, min_cap: float) -> dict[str, str]:
        return self._universe(min_cap).sectors()

    def _universe(self, min_cap: float) -> FmpUniverseSource:
        if min_cap not in self._universes:
            self._universes[min_cap] = FmpUniverseSource(self.client, min_cap)
        return self._universes[min_cap]


def _diff(old, new) -> list[str]:
    a, b = settings_to_dict(old), settings_to_dict(new)
    return [f"    {k}: {a[k]} -> {b[k]}" for k in a if a[k] != b[k]]


def cmd_brief(app: App, args) -> int:
    scan_cls = get_scan(args.scan)
    approved, meta = app.settings.load(args.scan, scan_cls.settings_type)
    scan = scan_cls(approved)
    briefing = BriefingBuilder(app.market).build(set(app.universe(scan.universe_min_market_cap)))
    print(briefing.render())
    sug = scan.suggest(briefing)
    print(f"\nSUGGESTED SETTINGS for '{args.scan}': {sug.rationale}")
    changes = _diff(approved, sug.settings)
    print("\n".join(changes) if changes else "    (matches approved settings: no change)")
    print(f"\nApproved now: {meta.get('source')} {meta.get('approved_at', '')}")
    print(f"To accept:  python -m scanlab approve --scan {args.scan} --suggested")
    return 0


def cmd_approve(app: App, args) -> int:
    scan_cls = get_scan(args.scan)
    approved, _ = app.settings.load(args.scan, scan_cls.settings_type)
    if args.suggested:
        scan = scan_cls(approved)
        briefing = BriefingBuilder(app.market).build(set(app.universe(scan.universe_min_market_cap)))
        sug = scan.suggest(briefing)
        new, source = sug.settings, f"suggested ({sug.rationale})"
    else:
        values = settings_to_dict(approved)
        for kv in args.set or []:
            key, _, raw = kv.partition("=")
            if key not in values:
                raise SystemExit(f"unknown setting '{key}'")
            values[key] = json.loads(raw)
        new, source = settings_from_dict(scan_cls.settings_type, values), "manual"
    changes = _diff(approved, new)
    path = app.settings.approve(args.scan, new, source, args.note or "")
    print(f"Approved -> {path}\n" + ("\n".join(changes) if changes else "    (no change)"))
    return 0


def cmd_run(app: App, args) -> int:
    scan_cls = get_scan(args.scan)
    settings, meta = app.settings.load(args.scan, scan_cls.settings_type)
    scan = scan_cls(settings)
    symbols = args.symbols or app.universe(scan.universe_min_market_cap)

    briefing = BriefingBuilder(app.market).build(set(symbols))
    print(briefing.render())
    print(f"\nSettings: {meta.get('source')} {meta.get('approved_at', '')}")
    sug = scan.suggest(briefing)
    if _diff(settings, sug.settings):
        print(f"NOTE: briefing suggests different settings ({sug.rationale}). Running with APPROVED settings.")

    print(f"\nScreening {len(symbols)} symbols...")
    runner = ScanRunner(app.prices, app.fundamentals, revisions=app.estimates, earnings=app.earnings,
                         earnings_history=FmpEarningsHistorySource(app.client),
                         sectors=app.sectors(scan.universe_min_market_cap),
                         industries=app.industries(scan.universe_min_market_cap),
                         holdings=FmpEtfHoldingsSource(app.client),
                         max_workers=app.workers)
    out = runner.run(scan, symbols, full_report=args.full_report)
    app.fundamentals.save()
    app.estimates.save()

    if out.as_of != briefing.as_of:
        print(f"WARNING: price data as_of {out.as_of} differs from briefing {briefing.as_of}")
    frame = out.frame()
    briefing_dict = briefing.to_dict()
    if out.context.sector_gate is not None:
        print("\n" + out.context.sector_gate.render())
        briefing_dict["sector_gate"] = out.context.sector_gate.records()
    if not args.symbols:  # only full-universe runs enter the evaluation history
        path = app.runs.save(args.scan, out.as_of, settings, briefing_dict, frame,
                             meta={"approval": meta, "api_calls": app.client.calls})
        print(f"\nRun saved -> {path.relative_to(ROOT)}")
    if args.out:
        frame.to_csv(args.out, index=False)

    _print_lists(out, frame, app.estimates.history_days())
    print(f"\nAPI calls: {app.client.calls}  (fundamentals cache hits {app.fundamentals.hits}, "
          f"fetched {app.fundamentals.misses})")
    return 0


def _print_lists(out, frame: pd.DataFrame, estimate_history_days: int) -> None:
    base = ["symbol", "sector", "close", "rs_rating", "rs_10d_vs_SPY", "rs_20d_vs_SPY", "days_since_pocket_pivot",
            "possible_pending_deal"]
    errors = int(frame["error"].notna().sum())
    print(f"\n{len(frame)} screened, {errors} skipped for missing data")
    for name, spec in out.lists.items():
        members = frame[frame[f"in_list_{name}"]]
        pending = [n for n in spec.fundamental if f"{n}_ok" not in frame or frame[f"{n}_ok"].isna().all()]
        note = f"  [PENDING: {', '.join(pending)} need more estimate history ({estimate_history_days}d held)]" if pending else ""
        print(f"\nLIST {name} - {spec.description}: {len(members)} names{note}")
        if len(members):
            cols = [c for c in base + list(spec.all) if c in members]
            order = ["rs_rating"]
            if spec.rank_by_list:
                strict = [f"{c}_ok" for c in out.lists[spec.rank_by_list].all if f"{c}_ok" in members]
                members = members.assign(strict_passed=members[strict].fillna(False).astype(bool).sum(axis=1))
                cols, order = ["strict_passed"] + cols, ["strict_passed", "rs_rating"]
            print(members[cols].sort_values(order, ascending=False).round(3).to_string(index=False))


def cmd_evaluate(app: App, args) -> int:
    scan_cls = get_scan(args.scan)
    records = app.runs.load_all(args.scan)
    if not records:
        print("No saved runs yet.")
        return 0
    settings, _ = app.settings.load(args.scan, scan_cls.settings_type)
    lists = scan_cls(settings).lists()
    symbols = sorted(set().union(*(set(r.frame["symbol"]) for r in records)) | set(ev.BENCHMARKS))
    panel = ev.close_panel(app.prices, symbols, workers=app.workers)
    fwd = ev.forward_returns(records, panel)
    print(f"{len(records)} saved runs ({records[0].as_of} .. {records[-1].as_of})")
    if fwd.empty:
        print(f"No horizon has matured yet (shortest is {min(ev.HORIZONS)} sessions after a run).")
        return 0
    pd.set_option("display.width", 220)
    print("\nLIST PERFORMANCE (mean forward excess return)\n" +
          ev.list_performance(records, fwd, lists).round(4).to_string(index=False))
    attr = ev.attribution(records, fwd, lists)
    print("\nFILTER ATTRIBUTION vs SPY (leave-one-out: passed vs failed among names passing every other rule)\n"
          + attr.round(4).to_string(index=False))
    print("\nREGIME LABEL OUTCOMES (SPY forward return)\n" + ev.regime_outcomes(records, fwd).round(4).to_string(index=False))
    out = ROOT / "runs" / args.scan / f"evaluation_{records[-1].as_of}.csv"
    attr.to_csv(out, index=False)
    print(f"\nSaved -> {out.relative_to(ROOT)}")
    return 0


def cmd_estimates(app: App, args) -> int:
    symbols = app.universe(DEFAULT_UNIVERSE_CAP)
    n = app.estimates.refresh_stale(symbols, workers=app.workers)
    app.estimates.save()
    print(f"Estimate snapshots: refreshed {n} stale of {len(symbols)} symbols "
          f"({app.estimates.fetched} fetched). History held: {app.estimates.history_days()} days.")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="scanlab")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--calls-per-minute", type=int, default=300, help="match your FMP plan")
    p.add_argument("--workers", type=int, default=8)
    sub = p.add_subparsers(dest="cmd", required=True)
    est = sub.add_parser("estimates")
    est.add_argument("--refresh", action="store_true", required=True, help="snapshot stale consensus estimates")
    for name in ("brief", "approve", "run", "evaluate"):
        sp = sub.add_parser(name)
        sp.add_argument("--scan", required=True)
        if name == "approve":
            g = sp.add_mutually_exclusive_group(required=True)
            g.add_argument("--suggested", action="store_true", help="accept today's suggestion")
            g.add_argument("--set", nargs="+", metavar="KEY=VALUE", help="e.g. a_rs_margin_20d=0.04")
            sp.add_argument("--note", help="why this change was made")
        if name == "run":
            sp.add_argument("--symbols", nargs="*", help="ad-hoc list (not saved to history)")
            sp.add_argument("--full-report", action="store_true", help="fundamentals for every symbol")
            sp.add_argument("--out", help="also write results CSV here")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = App(args.calls_per_minute, args.workers)
    commands = {"brief": cmd_brief, "approve": cmd_approve, "run": cmd_run, "evaluate": cmd_evaluate,
                "estimates": cmd_estimates}
    return commands[args.cmd](app, args)


if __name__ == "__main__":
    sys.exit(main())
