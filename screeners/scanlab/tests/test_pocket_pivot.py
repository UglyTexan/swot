import numpy as np
import pandas as pd
import pytest

from scanlab.fundamental_data import FundamentalData
from scanlab.models import PriceBars, Revision
from scanlab.scans.base import ScanContext
from scanlab.scans.pocket_pivot.scan import TECHNICAL, PocketPivotScan, weekly_macd_histogram
from scanlab.scans.pocket_pivot.settings import PocketPivotSettings

SCAN = PocketPivotScan()
CTX = ScanContext({"SPY": {5: 0, 10: 0, 20: 0, 50: 0}, "QQQ": {5: 0, 10: 0, 20: 0, 50: 0}})


def pivot_bars(n=400, **kw) -> PriceBars:
    """Uptrend that accelerates late (weekly MACD rising), quiet volume on the 5 prior days,
    and a final bar that undercuts yesterday's low, closes up near its high on heavy volume."""
    rng = np.random.default_rng(7)
    steps = np.full(n, 0.0008)
    steps[-40:] = 0.0025
    close = 100 * np.cumprod(1 + steps)
    high, low = close * 1.004, close * 0.996
    vol = rng.uniform(0.8e6, 1.6e6, n)
    vol[-6:-1] = kw.get("quiet_volume", 0.3e6)
    # final bar
    close[-1] = close[-2] * kw.get("last_return", 1.004)
    low[-1] = low[-2] * kw.get("undercut", 0.995)
    high[-1] = kw.get("last_high", close[-1] * 1.001)
    vol[-1] = kw.get("last_volume", 3.0e6)
    if kw.get("down_days"):
        for i, v in kw["down_days"]:
            close[i] = close[i - 1] * 0.997
            vol[i] = v
    frame = pd.DataFrame({"high": high, "low": low, "close": close, "volume": vol},
                         index=pd.bdate_range(end="2026-12-08", periods=n))
    return PriceBars("PP", frame)


def results(bars, scan=SCAN):
    return {r.name: r for r in scan.technical(bars, CTX)}


def test_textbook_pocket_pivot_passes_every_technical_rule():
    r = results(pivot_bars())
    failed = [r[n].describe() for n in TECHNICAL if not r[n].passed]
    assert not failed, failed


@pytest.mark.parametrize("kw,rule", [
    ({"quiet_volume": 1.2e6}, "supply_exhaustion_days"),
    ({"last_return": 0.998, "last_high": None}, "up_close"),
    ({"undercut": 1.001}, "wick_undercut"),
    ({"last_volume": 0.5e6, "down_days": [(-4, 0.9e6)]}, "pocket_pivot_volume"),
])
def test_each_rule_can_fail(kw, rule):
    kw = {k: v for k, v in kw.items() if v is not None}
    assert not results(pivot_bars(**kw))[rule].passed


def test_close_low_in_range_fails_wick_position():
    b = pivot_bars()
    b.frame.iloc[-1, b.frame.columns.get_loc("high")] = b.frame["close"].iloc[-1] * 1.05
    assert not results(b)["close_in_upper_60pct"].passed


def test_far_from_emas_fails():
    b = pivot_bars()
    f = b.frame
    f.iloc[-1, f.columns.get_loc("close")] *= 1.06
    f.iloc[-1, f.columns.get_loc("high")] = f["close"].iloc[-1]
    assert not results(b)["near_10_or_21_ema"].passed


def test_no_down_day_passes_by_default_and_fails_when_configured():
    b = pivot_bars()  # steady uptrend: no down day in prior 10 sessions
    assert results(b)["pocket_pivot_volume"].passed
    strict = PocketPivotScan(PocketPivotSettings(pass_if_no_downday=False))
    assert not results(b, strict)["pocket_pivot_volume"].passed


def test_downtrend_fails_trend_integrity():
    b = pivot_bars()
    f = b.frame.copy()
    f[["high", "low", "close"]] = f[["high", "low", "close"]].iloc[::-1].to_numpy()
    r = results(PriceBars("PP", f))
    assert not (r["price_above_sma50"].passed and r["sma50_above_sma200"].passed)


def test_weekly_macd_partial_week_option():
    close = pivot_bars().close
    with_partial = weekly_macd_histogram(close, 12, 26, 9, True)
    completed = weekly_macd_histogram(close.iloc[:-2], 12, 26, 9, False)  # Mon-Thu end -> drop partial
    assert len(with_partial) >= len(completed)


def test_days_since_pocket_pivot_recorded():
    assert SCAN.record(pivot_bars(), CTX)["days_since_pocket_pivot"] == 0


class FakeRevisions:
    def __init__(self, rev):
        self.rev = rev

    def revision(self, symbol, days, fiscal_year):
        return self.rev


def test_revisions_pending_returns_no_criteria():
    data = FundamentalData("PP", statements=None, revisions=FakeRevisions(None))
    assert SCAN.fundamental(data, pivot_bars()) == []


def test_revisions_positive_and_negative():
    up = Revision("2027-06-30", "2026-11-09", "2026-12-09", 10.0, 10.5, 100.0, 101.0)
    r = {c.name: c for c in SCAN.fundamental(FundamentalData("PP", None, FakeRevisions(up)), pivot_bars())}
    assert r["eps_revision_30d"].passed and r["revenue_revision_30d"].passed
    down = Revision("2027-06-30", "2026-11-09", "2026-12-09", 10.0, 9.5, 100.0, 101.0)
    r = {c.name: c for c in SCAN.fundamental(FundamentalData("PP", None, FakeRevisions(down)), pivot_bars())}
    assert not r["eps_revision_30d"].passed and r["revenue_revision_30d"].passed
