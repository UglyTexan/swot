import numpy as np
import pandas as pd
import pytest

from scanlab import metrics
from scanlab.fundamental_data import FundamentalData
from scanlab.models import EarningsSurprise, FundamentalSnapshot, PriceBars, Quarter
from scanlab.scans.base import ScanContext
from scanlab.scans.volatility_compression.scan import VolatilityCompressionScan
from fakes import FakeFundamentals

SCAN = VolatilityCompressionScan()
CTX = ScanContext({})


def coil_bars(pullback=-0.006, inside=True) -> PriceBars:
    """Noisy base, impulse leg up, orderly pullback, then a quiet coil ending in an inside day."""
    rng = np.random.default_rng(7)
    n = 300
    rets = rng.normal(0.0005, 0.01, n)
    rets[255:285] = 0.008
    rets[285:294] = pullback
    rets[294:] = rng.normal(0, 0.0015, 6)
    close = 100 * np.exp(np.cumsum(rets))
    hl = np.full(n, 0.006)
    hl[-1] = 0.001
    f = pd.DataFrame({"high": close * (1 + hl), "low": close * (1 - hl), "close": close, "volume": 1e6},
                     index=pd.bdate_range(end="2026-12-08", periods=n))
    if inside:
        f.iloc[-1, 0] = min(f.high.iloc[-1], f.high.iloc[-2] * 0.9999)
        f.iloc[-1, 1] = max(f.low.iloc[-1], f.low.iloc[-2] * 1.0001)
    else:  # wide outside day
        f.iloc[-1, 0] = f.high.iloc[-2] * 1.01
        f.iloc[-1, 1] = f.low.iloc[-2] * 0.99
    return PriceBars("VC", f)


def by_name(results):
    return {c.name: c for c in results}


def test_coil_passes_all_technical_rules():
    r = by_name(SCAN.technical(coil_bars(), CTX))
    assert all(c.passed for c in r.values()), [c.describe() for c in r.values()]
    assert 0.20 < r["retracement_20_45"].value < 0.45


def test_deep_pullback_fails_retracement():
    r = by_name(SCAN.technical(coil_bars(pullback=-0.02), CTX))
    assert r["retracement_20_45"].value > 0.45 and not r["retracement_20_45"].passed


def test_outside_day_fails_id_nr4():
    r = by_name(SCAN.technical(coil_bars(inside=False), CTX))
    assert not r["inside_day_or_nr4"].passed


def test_swing_high_today_fails_retracement():
    f = coil_bars().frame.copy()
    f.iloc[-1, 0] = f.high.max() * 1.01
    rt = metrics.retracement(f, 20, 40)
    assert rt.swing_high_age == 0
    assert not by_name(SCAN.technical(PriceBars("VC", f), CTX))["retracement_20_45"].passed


def test_wilder_atr_constant_range():
    f = pd.DataFrame({"high": [11.0] * 30, "low": [9.0] * 30, "close": [10.0] * 30})
    assert metrics.wilder_atr(f, 14).iloc[-1] == pytest.approx(2.0)


def test_narrow_range_ties_fail():
    f = pd.DataFrame({"high": [12, 12, 12, 11.0], "low": [10, 10, 10, 10.0]})
    assert metrics.is_narrow_range(f, 4)
    f.loc[3, "high"] = 12.0
    assert not metrics.is_narrow_range(f, 4)


def q(ebit=100.0, pretax=100.0, tax=21.0):
    return Quarter("2026-09-30", 1000, 79, ebit, 0, 90, 80, pretax_income=pretax, income_tax=tax)


def snap(quarters, debt=500.0, equity=2000.0, cash=500.0):
    return FundamentalSnapshot("VC", tuple(quarters), debt, equity, 1e4, 0.0, cash=cash)


def test_roic_formula_and_edge_cases():
    # NOPAT = 400 * 0.79 = 316; invested capital = 500 + 2000 - 500 = 2000
    assert metrics.roic(snap([q()] * 8)) == pytest.approx(0.158)
    assert metrics.roic(snap([q(tax=80.0)] * 4)) == pytest.approx(400 * 0.5 / 2000)   # tax clamp 50%
    assert metrics.roic(snap([q()] * 4, equity=-1000.0)) is None                      # negative capital
    assert metrics.roic(snap([q(pretax=None)] * 4)) is None                           # missing input


class FakeSurprises:
    def __init__(self, rows):
        self.rows = rows

    def surprises(self, symbol):
        return self.rows


def beat(a, e):
    return EarningsSurprise("2026-10-01", a, e)


def fundamentals(rows, quarters=None):
    data = FundamentalData("VC", FakeFundamentals({"VC": snap(quarters or [q()] * 8)}),
                           earnings_history=FakeSurprises(rows))
    return by_name(SCAN.fundamental(data, coil_bars()))


def test_four_beats_and_roic_pass():
    r = fundamentals([beat(1.1, 1.0)] * 4 + [beat(0.5, 1.0)])
    assert r["roic_ttm"].passed and r["eps_surprise_streak_4q"].passed


def test_match_or_missing_estimate_breaks_streak():
    assert not fundamentals([beat(1.1, 1.0)] * 3 + [beat(1.0, 1.0)])["eps_surprise_streak_4q"].passed
    assert not fundamentals([beat(1.1, 1.0)] * 3 + [beat(1.1, None)])["eps_surprise_streak_4q"].passed
    assert not fundamentals([beat(1.1, 1.0)] * 3)["eps_surprise_streak_4q"].passed


def test_low_roic_fails():
    assert not fundamentals([beat(1.1, 1.0)] * 4, [q(ebit=50.0)] * 8)["roic_ttm"].passed


def test_record_has_trend_context():
    rec = SCAN.record(coil_bars(), CTX)
    for k in ("pct_above_sma50", "sma50_rising", "pct_above_sma200", "sma200_rising", "adv_usd_20d", "inside_day", "nr4"):
        assert k in rec and rec[k] is not None


def test_stalking_list_is_wider_than_strict():
    # deep-ish pullback (~50%) fails the strict 20-45% band but sits inside the 15-60% stalking band
    r = by_name(SCAN.technical(coil_bars(pullback=-0.012), CTX))
    assert not r["retracement_20_45"].passed
    assert r["s_retracement_15_60"].passed, r["s_retracement_15_60"].describe()


def test_stalking_fundamentals_accept_three_beats():
    r = fundamentals([beat(1.1, 1.0)] * 3 + [beat(0.9, 1.0)])
    assert r["s_eps_beats"].passed and not r["eps_surprise_streak_4q"].passed


def test_pending_deal_flag():
    f = coil_bars().frame.copy()
    f["close"] = 32.2
    f["high"], f["low"] = 32.25, 32.15
    assert SCAN.record(PriceBars("D", f), CTX)["possible_pending_deal"] == 1.0
    assert SCAN.record(coil_bars(), CTX)["possible_pending_deal"] == 0.0


def test_list_order_and_ranking():
    lists = SCAN.lists()
    assert list(lists) == ["S", "T", "F"] and lists["S"].rank_by_list == "F"


def test_financials_judged_on_roe():
    # ROIC would be inflated by cash; ROE = TTM net income 4*79=316 / equity 2000 = 15.8%
    data = FundamentalData("VC", FakeFundamentals({"VC": snap([q()] * 8, cash=2400.0)}),
                           earnings_history=FakeSurprises([beat(1.1, 1.0)] * 4), sector="Financial Services")
    r = by_name(SCAN.fundamental(data, coil_bars()))
    assert r["roic_ttm"].value == pytest.approx(0.158) and "ROE" in r["roic_ttm"].threshold


def test_below_200d_fails_strict_uptrend():
    f = coil_bars().frame.copy()
    f[["high", "low", "close"]] *= np.linspace(2.0, 1.0, len(f))[:, None]  # long decline
    assert not by_name(SCAN.technical(PriceBars("VC", f), CTX))["above_sma200"].passed
