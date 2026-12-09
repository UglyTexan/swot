"""Lazy per-symbol access to non-price data. A scan asks only for what its rules use."""

from __future__ import annotations

from scanlab.models import FundamentalSnapshot, Revision
from scanlab.ports import DataUnavailable, FundamentalsSource, RevisionSource


class FundamentalData:
    def __init__(self, symbol: str, statements: FundamentalsSource,
                 revisions: RevisionSource | None = None) -> None:
        self.symbol = symbol
        self._statements_src = statements
        self._revisions_src = revisions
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
