from antifragile.screener import AntiFragileScreener
from fakes import FakeFundamentals, FakePrices, snapshot, trending_bars


def build():
    prices = FakePrices({
        "SPY": trending_bars("SPY", last_leg=-0.002),
        "QQQ": trending_bars("QQQ", last_leg=-0.003),
        "GOOD": trending_bars("GOOD", last_leg=0.0005),
        "WEAK": trending_bars("WEAK", last_leg=-0.002),
    })
    funds = FakeFundamentals({"GOOD": snapshot(), "WEAK": snapshot()})
    return AntiFragileScreener(prices, funds, max_workers=2), funds


def test_end_to_end_divergence_screen():
    screener, funds = build()
    regime = screener.market_regime()
    assert all(regime.is_negative(w) for w in (10, 20))
    results = {r.symbol: r for r in screener.run(["GOOD", "WEAK", "MISSING"], regime)}
    assert results["GOOD"].passed
    assert not results["WEAK"].passed
    assert results["MISSING"].error and not results["MISSING"].passed
    assert funds.calls == ["GOOD"]  # fundamentals fetched only for technical survivors


def test_full_report_fetches_all_fundamentals():
    screener, funds = build()
    screener.run(["GOOD", "WEAK"], screener.market_regime(), full_report=True)
    assert sorted(funds.calls) == ["GOOD", "WEAK"]


def test_auth_failure_aborts_scan():
    import pytest
    from antifragile.ports import SourceUnauthorized

    class DeniedPrices:
        def daily_bars(self, symbol, sessions):
            raise SourceUnauthorized("bad key")

    screener = AntiFragileScreener(DeniedPrices(), FakeFundamentals({}), max_workers=1)
    with pytest.raises(SourceUnauthorized):
        screener.run(["AAA"], None)
