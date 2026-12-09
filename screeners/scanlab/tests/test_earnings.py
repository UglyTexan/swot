from datetime import date, timedelta

from scanlab.earnings import EarningsCalendar, EarningsTiming


def test_timing_since_and_until():
    t = EarningsTiming({"X": [date(2026, 10, 27), date(2027, 2, 16)]}, date(2026, 12, 8))
    assert t.record("X") == {"days_since_earnings": 42.0, "days_to_earnings": 70.0}


def test_report_on_as_of_counts_as_since_zero():
    t = EarningsTiming({"X": [date(2026, 12, 8)]}, date(2026, 12, 8))
    assert t.record("X") == {"days_since_earnings": 0.0, "days_to_earnings": None}


def test_unknown_symbol_is_none():
    assert EarningsTiming({}, date(2026, 12, 8)).record("Y") == {
        "days_since_earnings": None, "days_to_earnings": None}


class FakeCalendar:
    def __init__(self, days):
        self.days, self.calls = days, 0

    def reporting_on(self, day):
        self.calls += 1
        return self.days.get(day, set())


def test_calendar_builds_index_and_caches_past_days(tmp_path):
    today = date.today()
    src = FakeCalendar({today - timedelta(days=3): {"A"}, today + timedelta(days=5): {"A", "B"}})
    cal = EarningsCalendar(src, tmp_path, past_days=10, future_days=10, workers=2)
    rec = cal.timing(today.isoformat())
    assert rec.record("A") == {"days_since_earnings": 3.0, "days_to_earnings": 5.0}
    assert rec.record("B") == {"days_since_earnings": None, "days_to_earnings": 5.0}
    first = src.calls
    cal.timing(today.isoformat())
    assert src.calls - first == 11  # only today + 10 future days refetched
