import json

import pandas as pd
import pytest

from scanlab import relative_strength as rs
from scanlab.briefing import CHOPPY, CORRECTION, PULLBACK, STRONG_UPTREND, BenchmarkState, Breadth, classify
from scanlab.data.cache import CachedFundamentalsSource, CachedPriceSource
from scanlab.data.fmp import FmpFundamentalsSource, FmpPriceSource
from scanlab.history import RunStore, SettingsStore
from scanlab.ports import SourceUnauthorized
from scanlab.runner import ScanRunner
from scanlab.scans.antifragile.scan import AntifragileScan
from scanlab.scans.antifragile.settings import AntifragileSettings
from fakes import FakeFundamentals, FakePrices, snapshot, trending_bars


def build_runner():
    prices = FakePrices({
        "SPY": trending_bars("SPY", last_leg=-0.002),
        "QQQ": trending_bars("QQQ", last_leg=-0.003),
        "GOOD": trending_bars("GOOD", last_leg=0.0005),
        "WEAK": trending_bars("WEAK", last_leg=-0.002),
    })
    funds = FakeFundamentals({"GOOD": snapshot(), "WEAK": snapshot()})
    return ScanRunner(prices, funds, max_workers=2), funds


def test_runner_lists_records_rs_and_fetches_fundamentals_lazily():
    runner, funds = build_runner()
    out = runner.run(AntifragileScan(), ["GOOD", "WEAK", "MISSING"])
    frame = out.frame().set_index("symbol")
    assert frame.loc["GOOD", "in_list_A"] and frame.loc["GOOD", "in_list_B"]
    assert not frame.loc["WEAK", "in_list_A"] and not frame.loc["WEAK", "in_list_B"]
    assert isinstance(frame.loc["MISSING", "error"], str)
    assert funds.calls == ["GOOD"]
    # RS recorded for every evaluated symbol, filter or not
    for col in ("rs_5d_vs_SPY", "rs_20d_vs_QQQ", "rs_50d_vs_SPY", "rs_rating"):
        assert col in frame and pd.notna(frame.loc["WEAK", col])
    assert frame.loc["GOOD", "rs_rating"] >= frame.loc["WEAK", "rs_rating"]


def test_auth_failure_aborts_run():
    class Denied:
        def daily_bars(self, symbol, sessions):
            raise SourceUnauthorized("bad key")
    with pytest.raises(SourceUnauthorized):
        ScanRunner(Denied(), FakeFundamentals({}), max_workers=1).run(AntifragileScan(), ["AAA"])


def test_rs_ratings_rank_1_to_99():
    r = rs.ratings({"a": 0.5, "b": 0.1, "c": -0.2, "d": None})
    assert r["a"] == 99 and r["c"] == 1 and r["d"] is None


def test_min_excess_is_worst_case_over_benchmarks():
    close = trending_bars(drift=0.0, last_leg=0.0).close  # flat -> 0 return
    assert rs.min_excess(close, {"SPY": {20: -0.04}, "QQQ": {20: -0.01}}, 20) == pytest.approx(0.01)


def _bench(vs50, vs200, dd):
    return BenchmarkState("SPY", {}, vs50, vs200, dd)


@pytest.mark.parametrize("spy,breadth50,label", [
    (_bench(0.02, 0.10, -0.01), 0.60, STRONG_UPTREND),
    (_bench(-0.01, 0.05, -0.055), 0.40, PULLBACK),
    (_bench(-0.05, -0.01, -0.08), 0.30, CORRECTION),
    (_bench(-0.05, 0.02, -0.12), 0.30, CORRECTION),
    (_bench(0.02, 0.10, -0.01), 0.40, CHOPPY),
])
def test_regime_classification(spy, breadth50, label):
    assert classify(spy, Breadth(100, breadth50, 0.5, 0, 0)) == label


def test_settings_store_roundtrip(tmp_path):
    store = SettingsStore(tmp_path)
    s, meta = store.load("antifragile", AntifragileSettings)
    assert s == AntifragileSettings() and "defaults" in meta["source"]
    store.approve("antifragile", AntifragileSettings(a_rs_margin_20d=0.05), "manual", "test")
    s2, meta2 = store.load("antifragile", AntifragileSettings)
    assert s2.a_rs_margin_20d == 0.05 and s2.benchmarks == ("SPY", "QQQ") and meta2["source"] == "manual"


def test_run_store_roundtrip(tmp_path):
    store = RunStore(tmp_path)
    frame = pd.DataFrame({"symbol": ["A"], "close": [1.0], "error": [None]})
    store.save("antifragile", "2026-12-08", AntifragileSettings(), {"label": PULLBACK}, frame)
    recs = store.load_all("antifragile")
    assert len(recs) == 1 and recs[0].briefing["label"] == PULLBACK and recs[0].frame.loc[0, "symbol"] == "A"


def test_price_cache_avoids_second_fetch(tmp_path):
    calls = []
    class Inner:
        def daily_bars(self, symbol, sessions):
            calls.append(symbol)
            return trending_bars(symbol)
    cached = CachedPriceSource(Inner(), tmp_path)
    cached.daily_bars("X", 250)
    cached.daily_bars("X", 100)
    assert calls == ["X"]


def test_fundamentals_cache_persists_and_expires(tmp_path):
    path = tmp_path / "f.json.gz"
    inner = FakeFundamentals({"X": snapshot(price=50.0)})
    c = CachedFundamentalsSource(inner, path, ttl_days=7)
    first = c.fundamentals("X")
    c.save()
    c2 = CachedFundamentalsSource(inner, path, ttl_days=7)
    assert c2.fundamentals("X") == first and inner.calls == ["X"]
    c3 = CachedFundamentalsSource(inner, path, ttl_days=0)
    c3.fundamentals("X")
    assert inner.calls == ["X", "X"]


class StubClient:
    def __init__(self, responses):
        self.responses = responses

    def get(self, endpoint, **params):
        return self.responses[endpoint]


def test_fmp_fundamentals_mapping():
    dates = [f"2026-{m:02d}-28" for m in range(12, 4, -1)]
    income = [{"date": d, "revenue": 1000, "netIncome": 100, "operatingIncome": 150, "interestExpense": -5} for d in dates]
    cash = [{"date": d, "operatingCashFlow": 130, "capitalExpenditure": -20} for d in dates]
    snap = FmpFundamentalsSource(StubClient({
        "income-statement": income, "cash-flow-statement": cash,
        "balance-sheet-statement": [{"totalDebt": 200, "totalStockholdersEquity": 1000}],
        "quote": [{"marketCap": 8000, "price": 40}],
    })).fundamentals("X")
    assert len(snap.quarters) == 8 and snap.quarters[0].interest_expense == 5
    assert snap.quarters[0].free_cash_flow == 110 and snap.price_at_market_cap == 40


def test_fmp_price_payload_shapes():
    rows = [{"date": "2026-12-01", "high": 11, "low": 9, "close": 10, "volume": 5},
            {"date": "2026-12-02", "high": 12, "low": 10, "close": 11, "volume": 6}]
    for payload in (rows, {"historical": rows}):
        bars = FmpPriceSource(StubClient({"historical-price-eod/full": payload})).daily_bars("X", 10)
        assert list(bars.close) == [10.0, 11.0]
