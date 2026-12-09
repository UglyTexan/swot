"""Plain data carriers. No I/O, no business rules."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass(frozen=True)
class Quarter:
    """One fiscal quarter, fields normalised to positive conventions."""

    period_end: str
    revenue: float
    net_income: float
    operating_income: float
    interest_expense: float   # positive number = cost
    operating_cash_flow: float
    free_cash_flow: float
    pretax_income: float | None = None   # for the effective tax rate (ROIC); None = not captured
    income_tax: float | None = None
    gross_profit: float | None = None    # for gross-margin stability (scan #4)


@dataclass(frozen=True)
class FundamentalSnapshot:
    symbol: str
    quarters: tuple[Quarter, ...]  # most recent first
    total_debt: float
    total_equity: float
    market_cap: float
    price_at_market_cap: float = 0.0  # share price when market_cap was observed
    cash: float | None = None         # cash and equivalents, latest balance sheet (ROIC)

    def market_cap_at(self, price: float) -> float:
        """Market cap re-based to `price`, so cached snapshots stay current."""
        if self.price_at_market_cap > 0 and price > 0:
            return self.market_cap * price / self.price_at_market_cap
        return self.market_cap


@dataclass(frozen=True)
class EarningsSurprise:
    """One reported quarter: actual vs consensus EPS (estimate may be missing)."""

    date: str
    eps_actual: float
    eps_estimate: float | None

    @property
    def beat(self) -> bool:
        return self.eps_estimate is not None and self.eps_actual > self.eps_estimate


@dataclass(frozen=True)
class PriceBars:
    """Daily bars ascending by date. Columns: high, low, close, volume."""

    symbol: str
    frame: pd.DataFrame

    def __len__(self) -> int:
        return len(self.frame)

    @property
    def close(self) -> pd.Series:
        return self.frame["close"]

    @property
    def as_of(self) -> str:
        return self.frame.index[-1].strftime("%Y-%m-%d")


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
    """Everything known about one symbol in one run."""

    symbol: str
    criteria: dict[str, CriterionResult] = field(default_factory=dict)
    recorded: dict[str, float | None] = field(default_factory=dict)  # always-logged metrics (RS etc.)
    error: str | None = None

    def add(self, results: list[CriterionResult]) -> None:
        for r in results:
            self.criteria[r.name] = r

    def passes(self, names: tuple[str, ...]) -> bool:
        """True only if every named criterion was evaluated and passed."""
        return self.error is None and all(n in self.criteria and self.criteria[n].passed for n in names)

    def as_row(self, lists: dict[str, tuple[str, ...]]) -> dict[str, object]:
        row: dict[str, object] = {"symbol": self.symbol}
        row.update({f"in_list_{k}": self.passes(v) for k, v in lists.items()})
        row.update(self.recorded)
        for c in self.criteria.values():
            row[c.name] = c.value
            row[f"{c.name}_ok"] = c.passed
        row["error"] = self.error
        return row


@dataclass(frozen=True)
class EstimateSnapshot:
    """Consensus estimates for upcoming fiscal years, as seen on one day."""

    symbol: str
    taken: str                                            # YYYY-MM-DD
    periods: dict[str, tuple[float | None, float | None]]  # fiscal period end -> (EPS, revenue)

    def fiscal_year(self, n: int) -> str | None:
        """Period key of FY<n> (1 = current fiscal year: first period ending on/after `taken`)."""
        upcoming = sorted(k for k in self.periods if k >= self.taken)
        return upcoming[n - 1] if len(upcoming) >= n else None


@dataclass(frozen=True)
class Revision:
    """Change in consensus for one fiscal period between two snapshots."""

    period: str
    then_taken: str
    now_taken: str
    eps_then: float | None
    eps_now: float | None
    revenue_then: float | None
    revenue_now: float | None

    @staticmethod
    def _change(now: float | None, then: float | None) -> float | None:
        if now is None or then is None or then == 0:
            return None
        return (now - then) / abs(then)

    @property
    def eps_change(self) -> float | None:
        return self._change(self.eps_now, self.eps_then)

    @property
    def revenue_change(self) -> float | None:
        return self._change(self.revenue_now, self.revenue_then)
