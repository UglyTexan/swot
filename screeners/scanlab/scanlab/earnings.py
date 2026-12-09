"""Earnings timing per symbol, recorded alongside every scan (never filtered on).

Builds a symbol -> report dates index from a day-by-day earnings calendar. Past days are
cached on disk (they rarely change); upcoming days are fetched fresh on each build.
"""

from __future__ import annotations

import bisect
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from scanlab.ports import EarningsCalendarSource, SourceUnauthorized

log = logging.getLogger(__name__)


class EarningsTiming:
    """Calendar days since the last report and until the next one, relative to an as-of date."""

    def __init__(self, dates: dict[str, list[date]], as_of: date) -> None:
        self._dates = dates
        self._as_of = as_of

    def record(self, symbol: str) -> dict[str, float | None]:
        ds = self._dates.get(symbol, [])
        i = bisect.bisect_right(ds, self._as_of)  # reports dated as_of count as "since" (0 days)
        since = float((self._as_of - ds[i - 1]).days) if i else None
        until = float((ds[i] - self._as_of).days) if i < len(ds) else None
        return {"days_since_earnings": since, "days_to_earnings": until}


class EarningsCalendar:
    def __init__(self, source: EarningsCalendarSource, cache_dir: Path,
                 past_days: int = 100, future_days: int = 100, workers: int = 8) -> None:
        self._source = source
        self._cache = cache_dir
        self._past = past_days
        self._future = future_days
        self._workers = workers

    def timing(self, as_of: str) -> EarningsTiming:
        t = date.fromisoformat(as_of)
        today = date.today()
        days = [t + timedelta(days=k) for k in range(-self._past, self._future + 1)]
        self._cache.mkdir(parents=True, exist_ok=True)

        def load(day: date) -> tuple[date, set[str]]:
            path = self._cache / f"{day.isoformat()}.json"
            if day < today and path.exists():
                return day, set(json.loads(path.read_text()))
            try:
                syms = self._source.reporting_on(day)
            except SourceUnauthorized:
                raise
            except Exception as exc:
                log.warning("earnings calendar %s unavailable: %s", day, exc)
                return day, set()
            if day < today:
                path.write_text(json.dumps(sorted(syms)))
            return day, syms

        with ThreadPoolExecutor(max_workers=self._workers) as pool:
            loaded = list(pool.map(load, days))
        index: dict[str, list[date]] = {}
        for day, syms in loaded:  # days are in order, so each list stays sorted
            for s in syms:
                index.setdefault(s, []).append(day)
        return EarningsTiming(index, t)
