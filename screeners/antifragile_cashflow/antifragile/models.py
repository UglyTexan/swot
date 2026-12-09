"""Plain data carriers. No I/O, no business rules."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass(frozen=True)
class Quarter:
    """One fiscal quarter, fields already normalised to positive conventions."""

    period_end: str
    revenue: float
    net_income: float
    operating_income: float
    interest_expense: float   # positive number = cost
    operating_cash_flow: float
    free_cash_flow: float


@dataclass(frozen=True)
class FundamentalSnapshot:
    symbol: str
    quarters: tuple[Quarter, ...]  # most recent first, >= 8 for YoY TTM
    total_debt: float              # latest balance sheet
    total_equity: float
    market_cap: float


@dataclass(frozen=True)
class PriceBars:
    """Daily OHLCV, ascending by date. Columns: high, close, volume."""

    symbol: str
    frame: pd.DataFrame

    def __len__(self) -> int:
        return len(self.frame)


@dataclass(frozen=True)
class CriterionResult:
    name: str
    passed: bool
    value: float | None
    threshold: str

    def describe(self) -> str:
        shown = "n/a" if self.value is None else f"{self.value:,.4g}"
        return f"{self.name}={shown} ({self.threshold}) {'PASS' if self.passed else 'FAIL'}"


@dataclass
class ScreenResult:
    symbol: str
    criteria: list[CriterionResult] = field(default_factory=list)
    error: str | None = None

    @property
    def passed(self) -> bool:
        return self.error is None and bool(self.criteria) and all(c.passed for c in self.criteria)

    def as_row(self) -> dict[str, object]:
        row: dict[str, object] = {"symbol": self.symbol, "passed": self.passed}
        for c in self.criteria:
            row[c.name] = c.value
            row[f"{c.name}_ok"] = c.passed
        if self.error:
            row["error"] = self.error
        return row
