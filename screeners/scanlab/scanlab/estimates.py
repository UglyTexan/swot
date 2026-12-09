"""Estimate history: daily-ish consensus snapshots, from which revisions are measured.

FMP serves only today's consensus, so history is built by saving snapshots:
- every symbol in the universe is refreshed when its latest snapshot is >= `refresh_days` old
  (`python -m scanlab estimates --refresh`, run daily by the scheduled task);
- a symbol being evaluated for a revision rule gets a fresh snapshot that day.

Revision over N days = today's snapshot vs the newest snapshot that is at least N days old
(and no more than N + `max_extra_days` old, so a "30-day" revision is roughly 30 days).
Stored as one gzip JSON file, committed, so scheduled cloud sessions share the history.
"""

from __future__ import annotations

import gzip
import json
import logging
import threading
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from scanlab.models import EstimateSnapshot, Revision
from scanlab.ports import DataUnavailable, EstimatesSource, SourceUnauthorized

log = logging.getLogger(__name__)


class EstimateHistory:
    def __init__(self, source: EstimatesSource, path: Path, refresh_days: int = 7,
                 keep_days: int = 180, max_extra_days: int = 14, today: date | None = None) -> None:
        self._source = source
        self._path = path
        self._refresh = refresh_days
        self._keep = keep_days
        self._extra = max_extra_days
        self._today = (today or date.today()).isoformat()
        self._lock = threading.Lock()
        self._store: dict[str, list[dict]] = self._load()
        self.fetched = 0

    # ---------------------------------------------------------------- snapshots
    def snapshots(self, symbol: str) -> list[EstimateSnapshot]:
        with self._lock:
            rows = list(self._store.get(symbol, []))
        return [EstimateSnapshot(symbol, r["taken"], {k: tuple(v) for k, v in r["periods"].items()}) for r in rows]

    def current(self, symbol: str) -> EstimateSnapshot:
        """Today's snapshot, fetched once per day per symbol."""
        snaps = self.snapshots(symbol)
        if snaps and snaps[-1].taken == self._today:
            return snaps[-1]
        snap = self._source.consensus(symbol)
        self._record(snap)
        return snap

    def refresh_stale(self, symbols: Iterable[str], workers: int = 8) -> int:
        """Fetch symbols whose newest snapshot is >= refresh_days old (or missing)."""
        cutoff = (date.fromisoformat(self._today) - timedelta(days=self._refresh)).isoformat()
        stale = [s for s in symbols if not (snaps := self.snapshots(s)) or snaps[-1].taken <= cutoff]

        def fetch(sym: str) -> None:
            try:
                self.current(sym)
            except SourceUnauthorized:
                raise
            except Exception as exc:
                log.debug("%s: estimates unavailable: %s", sym, exc)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(fetch, stale))
        return len(stale)

    # ---------------------------------------------------------------- revisions
    def revision(self, symbol: str, days: int, fiscal_year: int) -> Revision | None:
        now = self.current(symbol)
        period = now.fiscal_year(fiscal_year)
        if period is None:
            return None
        t = date.fromisoformat(self._today)
        newest_ok = (t - timedelta(days=days)).isoformat()
        oldest_ok = (t - timedelta(days=days + self._extra)).isoformat()
        older = [s for s in self.snapshots(symbol) if oldest_ok <= s.taken <= newest_ok and period in s.periods]
        if not older:
            return None
        then = older[-1]
        (eps_then, rev_then), (eps_now, rev_now) = then.periods[period], now.periods[period]
        return Revision(period, then.taken, now.taken, eps_then, eps_now, rev_then, rev_now)

    def history_days(self) -> int:
        """Age in days of the oldest snapshot held (0 if none)."""
        with self._lock:
            firsts = [rows[0]["taken"] for rows in self._store.values() if rows]
        if not firsts:
            return 0
        return (date.fromisoformat(self._today) - date.fromisoformat(min(firsts))).days

    # ---------------------------------------------------------------- storage
    def save(self) -> None:
        cutoff = (date.fromisoformat(self._today) - timedelta(days=self._keep)).isoformat()
        with self._lock:
            pruned = {k: [r for r in v if r["taken"] >= cutoff] for k, v in self._store.items()}
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(self._path, "wt") as fh:
                json.dump(pruned, fh, separators=(",", ":"))

    def _record(self, snap: EstimateSnapshot) -> None:
        row = {"taken": snap.taken, "periods": {k: list(v) for k, v in snap.periods.items()}}
        with self._lock:
            rows = self._store.setdefault(snap.symbol, [])
            rows[:] = [r for r in rows if r["taken"] != snap.taken] + [row]
            rows.sort(key=lambda r: r["taken"])
            self.fetched += 1

    def _load(self) -> dict[str, list[dict]]:
        if not self._path.exists():
            return {}
        with gzip.open(self._path, "rt") as fh:
            return json.load(fh)


def require_estimates(snap: EstimateSnapshot) -> EstimateSnapshot:
    if not snap.periods:
        raise DataUnavailable(f"{snap.symbol}: no consensus estimates")
    return snap
