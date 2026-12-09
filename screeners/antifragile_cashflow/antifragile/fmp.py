"""Financial Modeling Prep adapters (stable API: https://site.financialmodelingprep.com/developer/docs)."""

from __future__ import annotations

import threading
import time
from datetime import date, timedelta
from typing import Any

import pandas as pd
import requests

from antifragile.config import Thresholds
from antifragile.models import FundamentalSnapshot, PriceBars, Quarter
from antifragile.ports import DataUnavailable, SourceUnauthorized

BASE_URL = "https://financialmodelingprep.com/stable"


class FmpClient:
    """Thin HTTP client: auth, rate limit, retry on 429/5xx."""

    def __init__(self, api_key: str = "proxy-injected", calls_per_minute: int = 300,
                 timeout: float = 20.0, max_retries: int = 4,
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

    def get(self, endpoint: str, **params: Any) -> Any:
        headers = {"apikey": self._key}
        for attempt in range(self._retries + 1):
            self._throttle()
            resp = self._session.get(f"{BASE_URL}/{endpoint}", params=params, headers=headers,
                                     timeout=self._timeout)
            if resp.status_code == 429 or resp.status_code >= 500:
                time.sleep(2 ** attempt)
                continue
            if resp.status_code in (401, 403):
                raise SourceUnauthorized(f"FMP rejected the API key ({resp.status_code}): {resp.text[:200]}")
            resp.raise_for_status()
            payload = resp.json()
            if isinstance(payload, dict) and "Error Message" in payload:
                raise DataUnavailable(f"FMP {endpoint}: {payload['Error Message']}")
            return payload
        raise DataUnavailable(f"FMP {endpoint}: retries exhausted ({resp.status_code})")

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
        # ~1.45 calendar days per session plus holiday buffer
        start = date.today() - timedelta(days=int(sessions * 1.45) + 10)
        rows = self._client.get("historical-price-eod/full", symbol=symbol, **{"from": start.isoformat()})
        if isinstance(rows, dict):  # legacy shape {"historical": [...]}
            rows = rows.get("historical", [])
        if not rows:
            raise DataUnavailable(f"{symbol}: no price history")
        frame = (pd.DataFrame(rows)[["date", "high", "close", "volume"]]
                 .assign(date=lambda d: pd.to_datetime(d["date"]))
                 .sort_values("date").set_index("date").astype(float))
        return PriceBars(symbol, frame.tail(sessions))


class FmpFundamentalsSource:
    QUARTERS_NEEDED = 8  # current TTM + prior-year TTM

    def __init__(self, client: FmpClient) -> None:
        self._client = client

    def fundamentals(self, symbol: str) -> FundamentalSnapshot:
        n = self.QUARTERS_NEEDED
        income = self._client.get("income-statement", symbol=symbol, period="quarter", limit=n)
        cash = self._client.get("cash-flow-statement", symbol=symbol, period="quarter", limit=n)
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
        )


class FmpUniverseSource:
    """US common stocks pre-filtered by market cap, via the company screener."""

    def __init__(self, client: FmpClient, thresholds: Thresholds, limit: int = 5000) -> None:
        self._client = client
        self._t = thresholds
        self._limit = limit

    def symbols(self) -> list[str]:
        rows = self._client.get(
            "company-screener",
            marketCapMoreThan=int(self._t.universe_min_market_cap),
            exchange=",".join(self._t.universe_exchanges),
            isEtf="false", isFund="false", isActivelyTrading="true",
            limit=self._limit,
        )
        return sorted({r["symbol"] for r in rows if r.get("symbol")})


def _num(row: dict, key: str) -> float:
    value = row.get(key)
    return float(value) if value is not None else 0.0
