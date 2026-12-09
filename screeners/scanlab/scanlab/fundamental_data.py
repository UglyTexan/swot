"""Lazy per-symbol access to non-price data. A scan asks only for what its rules use."""

from __future__ import annotations

from scanlab.models import EarningsSurprise, FundamentalSnapshot, Revision
from scanlab.ports import DataUnavailable, EarningsHistorySource, FundamentalsSource, RevisionSource


FINANCIAL_SECTOR = "Financial Services"  # FMP sector name: banks, insurers, asset managers


class FundamentalData:
    def __init__(self, symbol: str, statements: FundamentalsSource,
                 revisions: RevisionSource | None = None,
                 earnings_history: EarningsHistorySource | None = None,
                 sector: str | None = None) -> None:
        self.symbol = symbol
        self.sector = sector
        self._statements_src = statements
        self._revisions_src = revisions
        self._earnings_src = earnings_history
        self._statements: FundamentalSnapshot | None = None

    def statements(self) -> FundamentalSnapshot:
        if self._statements is None:
            self._statements = self._statements_src.fundamentals(self.symbol)
        return self._statements

    def revision(self, days: int, fiscal_year: int) -> Revision | None:
        """None while estimate history is shorter than `days`."""
        if self._revisions_src is None:
            raise DataUnavailable("no estimate history source configured")
        return self._revisions_src.revision(self.symbol, days, fiscal_year)

    def surprises(self) -> list[EarningsSurprise]:
        """Reported quarters (actual vs estimated EPS), most recent first."""
        if self._earnings_src is None:
            raise DataUnavailable("no earnings history source configured")
        return self._earnings_src.surprises(self.symbol)

    @property
    def is_financial(self) -> bool:
        return self.sector == FINANCIAL_SECTOR
