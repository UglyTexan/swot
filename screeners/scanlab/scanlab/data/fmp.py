"""Financial Modeling Prep adapters (stable API: https://site.financialmodelingprep.com/developer/docs)."""

from __future__ import annotations

import threading
import time
from datetime import date, timedelta
from typing import Any

import pandas as pd
import requests

from scanlab.models import EarningsSurprise, EstimateSnapshot, FundamentalSnapshot, PriceBars, Quarter
from scanlab.ports import DataUnavailable, SourceUnauthorized

BASE_URL = "https://financialmodelingprep.com/stable"
EXCHANGES: tuple[str, ...] = ("NYSE", "NASDAQ", "AMEX")


class FmpClient:
    """HTTP client: auth header, rate limit, retry on 429/5xx, fatal on 401/403."""

    def __init__(self, api_key: str = "proxy-injected", calls_per_minute: int = 300,
                 timeout: float = 30.0, max_retries: int = 4,
                 session: requests.Session | None = None) -> None:
        """
        The key travels in the `apikey` header. In the cloud environment the network
        proxy overwrites that header with the stored FMP credential, so the default
        placeholder is correct there; locally, pass a real key or set FMP_API_KEY.
        """
        self._key = api_key
        self._interval = 60.0 / calls_per_minute
        self._timeout = timeout
        self._retries = max_retries
        self._session = session or requests.Session()
        self._lock = threading.Lock()
        self._next_slot = 0.0
        self.calls = 0

    def get(self, endpoint: str, **params: Any) -> Any:
        headers = {"apikey": self._key}
        status = None
        for attempt in range(self._retries + 1):
            self._throttle()
            try:
                resp = self._session.get(f"{BASE_URL}/{endpoint}", params=params, headers=headers,
                                         timeout=self._timeout)
            except requests.RequestException as exc:
                status = type(exc).__name__
                time.sleep(2 ** attempt)
                continue
            self.calls += 1
            status = resp.status_code
            if status in (401, 403):
                raise SourceUnauthorized(f"FMP rejected the API key ({status}): {resp.text[:200]}")
            if status == 429 or status >= 500:
                time.sleep(2 ** attempt)
                continue
            resp.raise_for_status()
            payload = resp.json()
            if isinstance(payload, dict) and "Error Message" in payload:
                raise DataUnavailable(f"FMP {endpoint}: {payload['Error Message']}")
            return payload
        raise DataUnavailable(f"FMP {endpoint}: retries exhausted ({status})")

    def _throttle(self) -> None:
        with self._lock:
            now = time.monotonic()
            wait = self._next_slot - now
            self._next_slot = max(now, self._next_slot) + self._interval
        if wait > 0:
            time.sleep(wait)


class FmpPriceSource:
    def __init__(self, client: FmpClient) -> None:
        self._client = client

    def daily_bars(self, symbol: str, sessions: int) -> PriceBars:
        start = date.today() - timedelta(days=int(sessions * 1.45) + 10)
        rows = self._client.get("historical-price-eod/full", symbol=symbol, **{"from": start.isoformat()})
        if isinstance(rows, dict):  # legacy shape {"historical": [...]}
            rows = rows.get("historical", [])
        if not rows:
            raise DataUnavailable(f"{symbol}: no price history")
        frame = (pd.DataFrame(rows)[["date", "high", "low", "close", "volume"]]
                 .assign(date=lambda d: pd.to_datetime(d["date"]))
                 .sort_values("date").set_index("date").astype(float))
        return PriceBars(symbol, frame.tail(sessions))


class FmpFundamentalsSource:
    QUARTERS_NEEDED = 8   # current TTM + prior-year TTM
    QUARTERS_FETCHED = 12  # 3 years, for gross-margin stability (scan #4)

    def __init__(self, client: FmpClient) -> None:
        self._client = client

    def fundamentals(self, symbol: str) -> FundamentalSnapshot:
        n, fetch = self.QUARTERS_NEEDED, self.QUARTERS_FETCHED
        income = self._client.get("income-statement", symbol=symbol, period="quarter", limit=fetch)
        cash = self._client.get("cash-flow-statement", symbol=symbol, period="quarter", limit=fetch)
        balance = self._client.get("balance-sheet-statement", symbol=symbol, period="quarter", limit=1)
        quote = self._client.get("quote", symbol=symbol)
        if not (income and cash and balance and quote):
            raise DataUnavailable(f"{symbol}: incomplete fundamentals")

        cash_by_date = {row["date"]: row for row in cash}
        quarters = tuple(
            self._to_quarter(inc, cash_by_date[inc["date"]])
            for inc in income if inc["date"] in cash_by_date
        )
        if len(quarters) < n:
            raise DataUnavailable(f"{symbol}: only {len(quarters)} aligned quarters, need {n}")

        bs = balance[0]
        return FundamentalSnapshot(
            symbol=symbol,
            quarters=quarters,
            total_debt=_num(bs, "totalDebt"),
            total_equity=_num(bs, "totalStockholdersEquity") or _num(bs, "totalEquity"),
            market_cap=_num(quote[0], "marketCap"),
            price_at_market_cap=_num(quote[0], "price"),
            cash=_num(bs, "cashAndCashEquivalents"),
        )

    @staticmethod
    def _to_quarter(inc: dict, cf: dict) -> Quarter:
        ocf = _num(cf, "operatingCashFlow")
        fcf = cf.get("freeCashFlow")
        return Quarter(
            period_end=inc["date"],
            revenue=_num(inc, "revenue"),
            net_income=_num(inc, "netIncome"),
            operating_income=_num(inc, "operatingIncome"),
            interest_expense=abs(_num(inc, "interestExpense")),  # sign varies by filer
            operating_cash_flow=ocf,
            # FMP reports capex as a negative number
            free_cash_flow=float(fcf) if fcf is not None else ocf + _num(cf, "capitalExpenditure"),
            pretax_income=_opt(inc, "incomeBeforeTax"),
            income_tax=_opt(inc, "incomeTaxExpense"),
            gross_profit=_opt(inc, "grossProfit"),
        )


class FmpEstimatesSource:
    """Today's annual consensus (EPS, revenue) for the next fiscal years."""

    def __init__(self, client: FmpClient, years_ahead: int = 3) -> None:
        self._client = client
        self._years = years_ahead

    def consensus(self, symbol: str) -> EstimateSnapshot:
        today = date.today().isoformat()
        rows = self._client.get("analyst-estimates", symbol=symbol, period="annual", limit=10) or []
        upcoming = sorted((r for r in rows if r.get("date", "") >= today), key=lambda r: r["date"])
        periods = {r["date"]: (_opt(r, "epsAvg"), _opt(r, "revenueAvg")) for r in upcoming[: self._years]}
        return EstimateSnapshot(symbol, today, periods)


class FmpEtfHoldingsSource:
    """Current constituents of an ETF."""

    def __init__(self, client: FmpClient) -> None:
        self._client = client

    def holdings(self, etf: str) -> set[str]:
        rows = self._client.get("etf/holdings", symbol=etf) or []
        return {r["asset"] for r in rows if r.get("asset")}


class FmpEarningsHistorySource:
    """Reported quarters with actual and estimated EPS, most recent first."""

    def __init__(self, client: FmpClient) -> None:
        self._client = client

    def surprises(self, symbol: str) -> list[EarningsSurprise]:
        today = date.today().isoformat()
        rows = self._client.get("earnings", symbol=symbol, limit=12) or []
        reported = [r for r in rows if r.get("epsActual") is not None and r.get("date", "") <= today]
        reported.sort(key=lambda r: r["date"], reverse=True)
        return [EarningsSurprise(r["date"], float(r["epsActual"]), _opt(r, "epsEstimated")) for r in reported]


class FmpEarningsCalendarSource:
    """Earnings report dates, one calendar day per call (a day stays far below FMP's 4000-row cap)."""

    def __init__(self, client: FmpClient) -> None:
        self._client = client

    def reporting_on(self, day: date) -> set[str]:
        d = day.isoformat()
        rows = self._client.get("earnings-calendar", **{"from": d, "to": d}) or []
        return {r["symbol"] for r in rows if r.get("symbol") and r.get("date") == d}


class FmpUniverseSource:
    """US common stocks above a market-cap floor, via the company screener."""

    def __init__(self, client: FmpClient, min_market_cap: float, exchanges: tuple[str, ...] = EXCHANGES,
                 limit: int = 6000) -> None:
        self._client = client
        self._min_cap = min_market_cap
        self._exchanges = exchanges
        self._limit = limit
        self._rows: list[dict] | None = None

    def symbols(self) -> list[str]:
        return sorted({r["symbol"] for r in self._fetch() if r.get("symbol")})

    def industries(self) -> dict[str, str]:
        return {r["symbol"]: r["industry"] for r in self._fetch() if r.get("symbol") and r.get("industry")}

    def sectors(self) -> dict[str, str]:
        return {r["symbol"]: r["sector"] for r in self._fetch() if r.get("symbol") and r.get("sector")}

    def _fetch(self) -> list[dict]:
        if self._rows is not None:
            return self._rows
        rows = self._client.get(
            "company-screener",
            marketCapMoreThan=int(self._min_cap),
            exchange=",".join(self._exchanges),
            isEtf="false", isFund="false", isActivelyTrading="true",
            limit=self._limit,
        ) or []
        self._rows = rows
        return rows


class FmpMarketSnapshotSource:
    def __init__(self, client: FmpClient, exchanges: tuple[str, ...] = EXCHANGES) -> None:
        self._client = client
        self._exchanges = exchanges

    def exchange_quotes(self, symbols: set[str]) -> pd.DataFrame:
        rows = []
        for ex in self._exchanges:
            rows += self._client.get("batch-exchange-quote", exchange=ex, short="false")
        frame = pd.DataFrame(rows)
        frame = frame[frame["symbol"].isin(symbols)].drop_duplicates("symbol").set_index("symbol")
        cols = ["price", "dayHigh", "dayLow", "yearHigh", "yearLow", "priceAvg50", "priceAvg200"]
        return frame[cols].apply(pd.to_numeric, errors="coerce")

    def index_history(self, symbol: str, sessions: int) -> pd.Series:
        start = date.today() - timedelta(days=int(sessions * 1.45) + 10)
        rows = self._client.get("historical-price-eod/light", symbol=symbol, **{"from": start.isoformat()})
        s = pd.Series({pd.Timestamp(r["date"]): float(r["price"]) for r in rows}).sort_index()
        return s.tail(sessions)

    def treasury_10y(self, sessions: int) -> pd.Series:
        start = date.today() - timedelta(days=int(sessions * 1.6) + 10)
        rows = self._client.get("treasury-rates", **{"from": start.isoformat()})
        s = pd.Series({pd.Timestamp(r["date"]): float(r["year10"]) for r in rows if r.get("year10") is not None})
        return s.sort_index().tail(sessions)


def _opt(row: dict, key: str) -> float | None:
    value = row.get(key)
    return float(value) if value is not None else None


def _num(row: dict, key: str) -> float:
    value = row.get(key)
    return float(value) if value is not None else 0.0
