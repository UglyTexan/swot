"""Interfaces the core depends on. Data adapters (FMP, IBKR, ...) implement these."""

from __future__ import annotations

from typing import Protocol

import pandas as pd

from scanlab.models import FundamentalSnapshot, PriceBars


class FundamentalsSource(Protocol):
    def fundamentals(self, symbol: str) -> FundamentalSnapshot: ...


class PriceSource(Protocol):
    def daily_bars(self, symbol: str, sessions: int) -> PriceBars: ...


class UniverseSource(Protocol):
    def symbols(self) -> list[str]: ...


class MarketSnapshotSource(Protocol):
    """Market-wide inputs for the briefing."""

    def exchange_quotes(self, symbols: set[str]) -> pd.DataFrame:
        """Columns: price, dayHigh, dayLow, yearHigh, yearLow, priceAvg50, priceAvg200."""
        ...

    def index_history(self, symbol: str, sessions: int) -> pd.Series:
        """Daily closes, ascending."""
        ...

    def treasury_10y(self, sessions: int) -> pd.Series:
        """10-year yield in percent, ascending by date."""
        ...


class DataUnavailable(Exception):
    """A symbol lacks the data needed to evaluate it."""


class SourceUnauthorized(Exception):
    """Credentials rejected. Fatal for the whole run, never swallowed per symbol."""
