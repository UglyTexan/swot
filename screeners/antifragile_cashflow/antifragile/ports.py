"""Interfaces the screener depends on. Adapters (FMP, IBKR, ...) implement these."""

from __future__ import annotations

from typing import Protocol

from antifragile.models import FundamentalSnapshot, PriceBars


class FundamentalsSource(Protocol):
    def fundamentals(self, symbol: str) -> FundamentalSnapshot: ...


class PriceSource(Protocol):
    def daily_bars(self, symbol: str, sessions: int) -> PriceBars: ...


class UniverseSource(Protocol):
    def symbols(self) -> list[str]: ...


class DataUnavailable(Exception):
    """Raised by adapters when a symbol lacks the data needed to evaluate it."""


class SourceUnauthorized(Exception):
    """Credentials rejected. Fatal for the whole scan, never swallowed per symbol."""
