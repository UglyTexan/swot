from antifragile.fmp import FmpFundamentalsSource, FmpPriceSource


class StubClient:
    def __init__(self, responses):
        self.responses = responses

    def get(self, endpoint, **params):
        return self.responses[endpoint]


def test_fundamentals_mapping_aligns_quarters_and_normalises_signs():
    dates = [f"2026-{m:02d}-28" for m in range(12, 4, -1)]
    income = [{"date": d, "revenue": 1000, "netIncome": 100, "operatingIncome": 150,
               "interestExpense": -5} for d in dates]
    cash = [{"date": d, "operatingCashFlow": 130, "capitalExpenditure": -20} for d in dates]
    src = FmpFundamentalsSource(StubClient({
        "income-statement": income, "cash-flow-statement": cash,
        "balance-sheet-statement": [{"totalDebt": 200, "totalStockholdersEquity": 1000}],
        "quote": [{"marketCap": 8000}],
    }))
    snap = src.fundamentals("X")
    assert len(snap.quarters) == 8
    q = snap.quarters[0]
    assert q.interest_expense == 5 and q.free_cash_flow == 110
    assert snap.market_cap == 8000 and snap.total_equity == 1000


def test_price_source_accepts_both_payload_shapes():
    rows = [{"date": "2026-12-01", "high": 11, "close": 10, "volume": 5, "open": 9},
            {"date": "2026-12-02", "high": 12, "close": 11, "volume": 6, "open": 10}]
    for payload in (rows, {"historical": rows}):
        bars = FmpPriceSource(StubClient({"historical-price-eod/full": payload})).daily_bars("X", 10)
        assert list(bars.frame["close"]) == [10.0, 11.0]
