import math

from antifragile.config import Thresholds
from antifragile.gates import FundamentalGate, MarketRegime, TechnicalGate
from fakes import quarter, snapshot, trending_bars

T = Thresholds()


def by_name(results):
    return {r.name: r for r in results}


# ---------------- Fundamental gate ----------------

def test_quality_company_passes_all_fundamentals():
    r = by_name(FundamentalGate(T).evaluate(snapshot()))
    assert all(c.passed for c in r.values()), [c.describe() for c in r.values()]
    assert math.isclose(r["ocf_to_ni_ttm"].value, 1.30)
    assert math.isclose(r["fcf_yield_ttm"].value, 440 / 8000)
    assert math.isclose(r["debt_to_equity"].value, 0.20)
    assert math.isclose(r["interest_coverage_ttm"].value, 30.0)


def test_accrual_heavy_earnings_fail():
    r = by_name(FundamentalGate(T).evaluate(snapshot(recent=quarter(ocf=105.0))))
    assert not r["ocf_to_ni_ttm"].passed


def test_negative_net_income_fails_rather_than_passing_on_sign_flip():
    r = by_name(FundamentalGate(T).evaluate(snapshot(recent=quarter(ni=-50.0, ocf=-80.0))))
    assert not r["ocf_to_ni_ttm"].passed and r["ocf_to_ni_ttm"].value is None


def test_fcf_margin_contraction_fails():
    r = by_name(FundamentalGate(T).evaluate(snapshot(prior=quarter(fcf=120.0))))
    assert not r["fcf_margin_yoy_delta"].passed


def test_low_fcf_yield_fails():
    r = by_name(FundamentalGate(T).evaluate(snapshot(mcap=20_000.0)))
    assert not r["fcf_yield_ttm"].passed


def test_leverage_and_negative_equity_fail():
    assert not by_name(FundamentalGate(T).evaluate(snapshot(debt=700.0)))["debt_to_equity"].passed
    assert not by_name(FundamentalGate(T).evaluate(snapshot(equity=-10.0)))["debt_to_equity"].passed


def test_weak_interest_coverage_fails_and_debt_free_passes():
    weak = by_name(FundamentalGate(T).evaluate(snapshot(recent=quarter(interest=25.0))))
    assert not weak["interest_coverage_ttm"].passed  # 150/25 = 6x
    free = by_name(FundamentalGate(T).evaluate(snapshot(recent=quarter(interest=0.0))))
    assert free["interest_coverage_ttm"].passed and free["interest_coverage_ttm"].value is None


# ---------------- Technical gate ----------------

RISK_OFF = MarketRegime({"SPY": {10: -0.02, 20: -0.04}, "QQQ": {10: -0.03, 20: -0.05}}, True)
RISK_ON = MarketRegime({"SPY": {10: 0.01, 20: 0.02}, "QQQ": {10: -0.01, 20: -0.02}}, True)


def test_leader_holding_highs_in_down_tape_passes():
    r = TechnicalGate(T, RISK_OFF).evaluate(trending_bars(last_leg=0.0005))
    assert all(c.passed for c in r), [c.describe() for c in r]


def test_stock_falling_with_market_fails_divergence():
    r = by_name(TechnicalGate(T, RISK_OFF).evaluate(trending_bars(last_leg=-0.002)))
    assert not r["return_10d"].passed and not r["return_20d"].passed


def test_regime_all_vs_any():
    assert not RISK_ON.is_negative(10)
    assert MarketRegime(RISK_ON.benchmark_returns, require_all_negative=False).is_negative(10)
    r = by_name(TechnicalGate(T, RISK_ON).evaluate(trending_bars(last_leg=0.0005)))
    assert not r["return_10d"].passed


def test_ignore_regime():
    r = TechnicalGate(T, None).evaluate(trending_bars(last_leg=0.0005))
    assert all(c.passed for c in r)


def test_far_from_high_fails_proximity():
    # rally then 15% flat-ish drawdown -> below 90% of high, below 50SMA too
    r = by_name(TechnicalGate(T, None).evaluate(trending_bars(last_leg=-0.008, last_leg_len=20)))
    assert not r["proximity_52w_high"].passed


def test_illiquid_fails():
    r = by_name(TechnicalGate(T, None).evaluate(trending_bars(volume=10_000.0)))
    assert not r["adv_usd_20d"].passed


def test_insufficient_history():
    r = TechnicalGate(T, None).evaluate(trending_bars(n=100))
    assert len(r) == 1 and not r[0].passed and r[0].name == "history_length"


def test_falling_sma_fails_structure():
    # long downtrend then a sharp short pop above the SMAs: 200 SMA still falling
    r = by_name(TechnicalGate(T, None).evaluate(trending_bars(drift=-0.001, last_leg=0.02, last_leg_len=10)))
    assert not r["pct_above_sma200"].passed
