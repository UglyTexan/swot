"""The contract every scan implements. Scans contain rules only: no I/O."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar, Protocol

from scanlab.briefing import Briefing
from scanlab.fundamental_data import FundamentalData
from scanlab.models import CriterionResult, PriceBars


@dataclass(frozen=True)
class ListSpec:
    """A named output list = the criteria a symbol must pass to be on it."""

    description: str
    technical: tuple[str, ...]
    fundamental: tuple[str, ...] = ()
    rank_by_list: str | None = None  # sort members by how many of that list's rules they pass

    @property
    def all(self) -> tuple[str, ...]:
        return self.technical + self.fundamental


@dataclass(frozen=True)
class ScanContext:
    benchmark_returns: Mapping[str, Mapping[int, float]]  # {"SPY": {10: -0.02, ...}}
    profiles: Mapping[str, tuple[str | None, str | None]] = field(default_factory=dict)  # symbol -> (sector, industry)
    rs_ratings: Mapping[str, float | None] = field(default_factory=dict)  # filled only for scans that filter on RS
    sector_gate: Any = None   # scanlab.sectors.SectorGate, for scans that declare group_specs()


@dataclass(frozen=True)
class Suggestion:
    settings: Any
    rationale: str


class Scan(Protocol):
    name: ClassVar[str]
    settings_type: ClassVar[type]

    def __init__(self, settings: Any) -> None: ...

    @property
    def settings(self) -> Any: ...

    @property
    def bars_required(self) -> int: ...

    @property
    def universe_min_market_cap(self) -> float: ...

    def lists(self) -> dict[str, ListSpec]: ...

    def technical(self, bars: PriceBars, ctx: ScanContext) -> list[CriterionResult]: ...

    def fundamental(self, data: FundamentalData, bars: PriceBars) -> list[CriterionResult]:
        """Return no criterion for a rule whose data is not available yet (e.g. pending history)."""
        ...

    def record(self, bars: PriceBars, ctx: ScanContext) -> dict[str, float | None]:
        """Extra metrics logged for every symbol, never filtered on. Return {} if none."""
        ...

    def suggest(self, briefing: Briefing) -> Suggestion: ...


def settings_to_dict(settings: Any) -> dict:
    return dataclasses.asdict(settings)


def settings_from_dict(settings_type: type, values: Mapping[str, Any]) -> Any:
    """Build a settings dataclass, coercing JSON lists back to tuples, rejecting unknown keys."""
    fields = {f.name: f for f in dataclasses.fields(settings_type)}
    unknown = set(values) - set(fields)
    if unknown:
        raise ValueError(f"unknown settings for {settings_type.__name__}: {sorted(unknown)}")
    coerced = {k: tuple(v) if isinstance(v, list) else v for k, v in values.items()}
    return settings_type(**coerced)


def criterion(name: str, value: float | None, passed: bool, threshold: str) -> CriterionResult:
    return CriterionResult(name=name, passed=bool(passed), value=value, threshold=threshold)
