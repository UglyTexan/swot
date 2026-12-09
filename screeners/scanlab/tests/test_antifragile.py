import dataclasses
import math

from scanlab.briefing import CORRECTION, PULLBACK
from scanlab.scans.antifragile.scan import AntifragileScan
from scanlab.scans.antifragile.settings import AntifragileSettings
from scanlab.scans.base import ScanContext
from fakes import FakeFundamentals, quarter, snapshot, trending_bars
from scanlab.fundamental_data import FundamentalData

SCAN = AntifragileScan()
RISK_OFF = ScanContext({"SPY": {10: -0.02, 20: -0.04}, "QQQ": {10: -0.03, 20: -0.05}})
SPY_UP_10D = ScanContext({"SPY": {10: 0.003, 20: -0.04}, "QQQ": {10: -0.002, 20: -0.04}})
BARS = trending_bars()


def fd(snap):
    return FundamentalData("TEST", FakeFundamentals({"TEST": snap}))


def by_name(results):
    return {r.name: r for r in results}


def passes(results, names):
    r = by_name(results)
    return all(n in r and r[n].passed for n in names)


# ---- fundamentals (rules as specified) ----

def test_quality_company_passes_all_fundamentals():
    r = by_name(SCAN.fundamental(fd(snapshot()), BARS))
    assert all(c.passed for c in r.values())
    assert math.isclose(r["ocf_to_ni_ttm"].value, 1.30)
    assert math.isclose(r["fcf_yield_ttm"].value, 440 / 8000)


def test_fundamental_failures():
    assert not by_name(SCAN.fundamental(fd(snapshot(recent=quarter(ocf=105.0))), BARS))["ocf_to_ni_ttm"].passed
    neg = by_name(SCAN.fundamental(fd(snapshot(recent=quarter(ni=-50.0, ocf=-80.0))), BARS))["ocf_to_ni_ttm"]
    assert not neg.passed and neg.value is None
    assert not by_name(SCAN.fundamental(fd(snapshot(prior=quarter(fcf=120.0))), BARS))["fcf_margin_yoy_delta"].passed
    assert not by_name(SCAN.fundamental(fd(snapshot(mcap=20_000.0)), BARS))["fcf_yield_ttm"].passed
    assert not by_name(SCAN.fundamental(fd(snapshot(debt=700.0)), BARS))["debt_to_equity"].passed
    assert not by_name(SCAN.fundamental(fd(snapshot(equity=-10.0)), BARS))["debt_to_equity"].passed
    assert not by_name(SCAN.fundamental(fd(snapshot(recent=quarter(interest=25.0))), BARS))["interest_coverage_ttm"].passed
    free = by_name(SCAN.fundamental(fd(snapshot(recent=quarter(interest=0.0))), BARS))["interest_coverage_ttm"]
    assert free.passed and free.value is None


def test_cached_market_cap_is_rebased_to_current_price():
    last = float(BARS.close.iloc[-1])
    # cached when price was half of today's -> market cap doubles -> yield halves
    r = by_name(SCAN.fundamental(fd(snapshot(mcap=8000.0, price=last / 2)), BARS))
    assert math.isclose(r["fcf_yield_ttm"].value, 440 / 16000)


# ---- List B: as specified ----

def test_list_b_leader_in_down_tape_passes():
    tech = SCAN.lists()["B"].technical
    assert passes(SCAN.technical(trending_bars(last_leg=0.0005), RISK_OFF), tech)


def test_list_b_blocked_when_one_benchmark_positive():
    tech = SCAN.lists()["B"].technical
    assert not passes(SCAN.technical(trending_bars(last_leg=0.0005), SPY_UP_10D), tech)


def test_list_b_any_benchmark_option():
    scan = AntifragileScan(AntifragileSettings(b_require_all_benchmarks_negative=False))
    assert passes(scan.technical(trending_bars(last_leg=0.0005), SPY_UP_10D), scan.lists()["B"].technical)


# ---- List A: wide RS list ----

def test_list_a_passes_on_rs_margin_even_when_spy_positive():
    tech = SCAN.lists()["A"].technical
    # stock flat-up over last 20 sessions, benchmarks -4% over 20d -> margin ~ +5%
    assert passes(SCAN.technical(trending_bars(last_leg=0.0005), SPY_UP_10D), tech)


def test_list_a_fails_without_margin():
    tech = SCAN.lists()["A"].technical
    weak = ScanContext({"SPY": {10: 0.03, 20: 0.06}, "QQQ": {10: 0.03, 20: 0.06}})
    assert not passes(SCAN.technical(trending_bars(last_leg=0.0005), weak), tech)


def test_list_a_wider_proximity_than_b():
    # ~12% off the high: fails B (90%) but passes A's 85%
    r = by_name(SCAN.technical(trending_bars(last_leg=-0.0064, last_leg_len=20), RISK_OFF))
    assert not r["proximity_52w_high"].passed and r["proximity_52w_high_wide"].passed


def test_illiquid_and_short_history_fail():
    r = by_name(SCAN.technical(trending_bars(volume=10_000.0), RISK_OFF))
    assert not r["adv_usd_20d"].passed
    short = SCAN.technical(trending_bars(n=100), RISK_OFF)
    assert len(short) == 1 and short[0].name == "history_length"


def test_falling_200sma_fails():
    r = by_name(SCAN.technical(trending_bars(drift=-0.001, last_leg=0.02, last_leg_len=10), RISK_OFF))
    assert not r["pct_above_sma200"].passed


# ---- suggestions touch List A only ----

def test_suggestion_changes_only_list_a_rs_margins():
    class B:  # minimal briefing stand-in
        label = CORRECTION
    sug = SCAN.suggest(B())
    before, after = dataclasses.asdict(SCAN.settings), dataclasses.asdict(sug.settings)
    changed = {k for k in before if before[k] != after[k]}
    assert changed <= {"a_rs_margin_10d", "a_rs_margin_20d"} and changed
    B.label = PULLBACK
    assert SCAN.suggest(B()).settings == SCAN.settings  # defaults == pullback preset


def test_financials_cannot_qualify():
    data = FundamentalData("TEST", FakeFundamentals({"TEST": snapshot()}), sector="Financial Services")
    r = by_name(SCAN.fundamental(data, BARS))
    assert not r["non_financial"].passed
    assert by_name(SCAN.fundamental(fd(snapshot()), BARS))["non_financial"].passed
    keep = AntifragileScan(dataclasses.replace(AntifragileSettings(), exclude_financials=False))
    assert by_name(keep.fundamental(data, BARS))["non_financial"].passed
