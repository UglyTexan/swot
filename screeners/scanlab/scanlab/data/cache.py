"""Caching decorators for data sources.

- Price bars: cached per calendar day (re-fetched daily, shared by briefing, scan, evaluation).
- Fundamentals: cached for `ttl_days` (statements change quarterly). Stored in one gzip JSON
  file so it can be committed and reused by scheduled cloud sessions.
"""

from __future__ import annotations

import dataclasses
import gzip
import json
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from scanlab.models import FundamentalSnapshot, PriceBars, Quarter
from scanlab.ports import FundamentalsSource, PriceSource


class CachedPriceSource:
    def __init__(self, inner: PriceSource, cache_dir: Path) -> None:
        self._inner = inner
        self._dir = cache_dir / date.today().isoformat()
        self._dir.mkdir(parents=True, exist_ok=True)

    def daily_bars(self, symbol: str, sessions: int) -> PriceBars:
        path = self._dir / f"{symbol.replace('^', '_')}.pkl"
        if path.exists():
            frame = pd.read_pickle(path)
            if len(frame) >= sessions:
                return PriceBars(symbol, frame.tail(sessions))
        bars = self._inner.daily_bars(symbol, sessions)
        bars.frame.to_pickle(path)
        return bars


class CachedFundamentalsSource:
    SCHEMA = 3  # 2 = ROIC inputs (pretax income, tax, cash); 3 = gross profit, 12 quarters

    def __init__(self, inner: FundamentalsSource, path: Path, ttl_days: int = 7) -> None:
        self._inner = inner
        self._path = path
        self._ttl = timedelta(days=ttl_days)
        self._lock = threading.Lock()
        self._store: dict[str, dict] = self._load()
        self.hits = 0
        self.misses = 0

    def fundamentals(self, symbol: str) -> FundamentalSnapshot:
        with self._lock:
            entry = self._store.get(symbol)
        if entry and entry.get("schema") == self.SCHEMA and datetime.now() - datetime.fromisoformat(entry["fetched_at"]) < self._ttl:
            self.hits += 1
            return _decode(entry["snapshot"])
        snap = self._inner.fundamentals(symbol)
        self.misses += 1
        with self._lock:
            self._store[symbol] = {"schema": self.SCHEMA,
                                   "fetched_at": datetime.now().isoformat(timespec="seconds"),
                                   "snapshot": dataclasses.asdict(snap)}
        return snap

    def save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, gzip.open(self._path, "wt") as fh:
            json.dump(self._store, fh, separators=(",", ":"))

    def _load(self) -> dict[str, dict]:
        if not self._path.exists():
            return {}
        with gzip.open(self._path, "rt") as fh:
            return json.load(fh)


def _decode(d: dict) -> FundamentalSnapshot:
    return FundamentalSnapshot(
        symbol=d["symbol"], quarters=tuple(Quarter(**q) for q in d["quarters"]),
        total_debt=d["total_debt"], total_equity=d["total_equity"], market_cap=d["market_cap"],
        price_at_market_cap=d.get("price_at_market_cap", 0.0), cash=d.get("cash"),
    )
