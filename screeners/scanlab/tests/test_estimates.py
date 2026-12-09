from datetime import date

from scanlab.estimates import EstimateHistory
from scanlab.models import EstimateSnapshot


class Source:
    def __init__(self):
        self.value = {"2027-06-30": (10.0, 100.0), "2028-06-30": (12.0, 120.0)}
        self.calls = 0
        self.today = "2026-11-05"

    def consensus(self, symbol):
        self.calls += 1
        return EstimateSnapshot(symbol, self.today, dict(self.value))


def test_revision_needs_history_then_measures_change(tmp_path):
    path = tmp_path / "e.json.gz"
    src = Source()
    h = EstimateHistory(src, path, today=date(2026, 11, 5))
    assert h.revision("X", 30, 1) is None           # only today's snapshot
    h.save()

    src.today, src.value = "2026-12-09", {"2027-06-30": (10.4, 101.0), "2028-06-30": (12.0, 120.0)}
    h2 = EstimateHistory(src, path, today=date(2026, 12, 9))
    rev = h2.revision("X", 30, 1)
    assert rev.period == "2027-06-30" and rev.then_taken == "2026-11-05"
    assert abs(rev.eps_change - 0.04) < 1e-9 and abs(rev.revenue_change - 0.01) < 1e-9


def test_snapshot_older_than_window_is_ignored(tmp_path):
    path = tmp_path / "e.json.gz"
    src = Source()
    src.today = "2026-09-01"
    h = EstimateHistory(src, path, today=date(2026, 9, 1))
    h.current("X")
    h.save()
    src.today = "2026-12-09"
    assert EstimateHistory(src, path, today=date(2026, 12, 9)).revision("X", 30, 1) is None  # 99 days old


def test_refresh_only_stale_and_one_fetch_per_day(tmp_path):
    src = Source()
    src.today = "2026-12-09"
    h = EstimateHistory(src, tmp_path / "e.json.gz", today=date(2026, 12, 9))
    assert h.refresh_stale(["A", "B"]) == 2
    assert h.refresh_stale(["A", "B"]) == 0
    h.current("A")
    assert src.calls == 2


def test_fiscal_year_selection():
    snap = EstimateSnapshot("X", "2026-12-09", {"2026-06-30": (1, 1), "2027-06-30": (2, 2), "2028-06-30": (3, 3)})
    assert snap.fiscal_year(1) == "2027-06-30" and snap.fiscal_year(2) == "2028-06-30"
