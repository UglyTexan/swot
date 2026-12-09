"""Sector / industry-group gate for scan #4. Pure calculations on ETF closes; no I/O.

Each group has an equal-weight ETF (primary, benchmarked to RSP) and, for the 11 GICS sectors, a
cap-weight SPDR (benchmarked to SPY). Comparing the two exposes mega-cap skew.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

import pandas as pd

from scanlab import metrics

EW_BENCHMARK, CW_BENCHMARK = "RSP", "SPY"


@dataclass(frozen=True)
class GroupSpec:
    name: str
    ew: str | None                    # equal-weight ETF (primary)
    cw: str | None = None             # cap-weight ETF
    sector: str | None = None         # FMP sector mapped to this group
    industries: tuple[str, ...] = ()  # FMP industries mapped to this group
    holdings: tuple[str, ...] = ()    # ETFs whose current holdings define membership (themes)


@dataclass(frozen=True)
class EtfState:
    symbol: str
    ret_1m: float
    ret_3m: float
    rel_1m: float          # vs its benchmark (RSP for equal weight, SPY for cap weight)
    rel_3m: float
    pct_vs_sma50: float

    @property
    def strict(self) -> bool:
        return self.pct_vs_sma50 > 0 and self.ret_1m > 0

    @property
    def loose(self) -> bool:
        return self.pct_vs_sma50 > 0 or self.ret_1m > 0


@dataclass(frozen=True)
class GroupState:
    spec: GroupSpec
    ew: EtfState | None
    cw: EtfState | None
    rank_score: float = 0.0   # mean percentile of 1m and 3m relative performance (1 = best)

    def strict(self, basis: str) -> bool:
        ew, cw = self.ew is not None and self.ew.strict, self.cw is not None and self.cw.strict
        if basis == "cw":
            return cw if self.cw is not None else ew
        if basis == "either":
            return ew or cw
        return ew if self.ew is not None else cw   # "ew": equal weight decides

    @property
    def loose(self) -> bool:
        return any(e is not None and e.loose for e in (self.ew, self.cw))

    @property
    def status(self) -> str:
        """broad = EW passes, CW fails (strength beneath the mega-caps); megacap = the reverse."""
        if self.ew is None or self.cw is None:
            return "pass" if (self.ew or self.cw) and (self.ew or self.cw).strict else "fail"
        return {(True, True): "confirmed", (True, False): "broad",
                (False, True): "megacap", (False, False): "fail"}[(self.ew.strict, self.cw.strict)]

    @property
    def ew_minus_cw_1m(self) -> float | None:
        return None if self.ew is None or self.cw is None else self.ew.ret_1m - self.cw.ret_1m


def etf_state(symbol: str, close: pd.Series, bench: pd.Series, m1: int, m3: int, sma_len: int) -> EtfState:
    r1, r3 = metrics.period_return(close, m1), metrics.period_return(close, m3)
    return EtfState(symbol, r1, r3, r1 - metrics.period_return(bench, m1), r3 - metrics.period_return(bench, m3),
                    float(close.iloc[-1] / metrics.sma(close, sma_len).iloc[-1] - 1))


class SectorGate:
    def __init__(self, groups: list[GroupState], basis: str,
                 holdings: Mapping[str, set[str]] | None = None) -> None:
        self.groups = groups
        self.basis = basis
        ordered = sorted(groups, key=lambda g: g.rank_score)
        self._rank_pos = {g.spec.name: i for i, g in enumerate(ordered)}
        self._by_symbol: dict[str, list[GroupState]] = {}
        for g in groups:
            members = set().union(*((holdings or {}).get(e, set()) for e in g.spec.holdings))
            for sym in members:
                self._by_symbol.setdefault(sym, []).append(g)
        self._by_sector = {g.spec.sector: g for g in groups if g.spec.sector}
        self._by_industry: dict[str, list[GroupState]] = {}
        for g in groups:
            for ind in g.spec.industries:
                self._by_industry.setdefault(ind, []).append(g)

    @classmethod
    def build(cls, specs: list[GroupSpec], closes: Mapping[str, pd.Series], basis: str,
              holdings: Mapping[str, set[str]] | None = None,
              m1: int = 21, m3: int = 63, sma_len: int = 50) -> "SectorGate":
        def state(sym: str | None, bench: str) -> EtfState | None:
            if sym is None or sym not in closes or len(closes[sym]) <= max(m3, sma_len):
                return None
            return etf_state(sym, closes[sym], closes[bench], m1, m3, sma_len)

        groups = [GroupState(s, state(s.ew, EW_BENCHMARK), state(s.cw, CW_BENCHMARK)) for s in specs]
        primary = {g.spec.name: (g.ew or g.cw) for g in groups}
        rel = pd.DataFrame({n: {"r1": e.rel_1m, "r3": e.rel_3m} for n, e in primary.items() if e}).T
        if len(rel):
            score = rel.rank(pct=True, ascending=False).mean(axis=1)
            groups = [GroupState(g.spec, g.ew, g.cw, float(score.get(g.spec.name, 1.0))) for g in groups]
        return cls(groups, basis, holdings)

    def groups_for(self, symbol: str, sector: str | None, industry: str | None) -> list[GroupState]:
        out = [self._by_sector[sector]] if sector in self._by_sector else []
        return out + self._by_industry.get(industry or "", []) + self._by_symbol.get(symbol, [])

    def qualifies(self, symbol: str, sector: str | None, industry: str | None) -> tuple[bool, bool, str]:
        """(strict, loose, names of the passing groups) over the stock's sector, industry and themes."""
        gs = self.groups_for(symbol, sector, industry)
        strict = [g.spec.name for g in gs if g.strict(self.basis)]
        loose = [g.spec.name for g in gs if g.loose]
        return bool(strict), bool(loose), ",".join(strict or loose)

    def in_top(self, group: GroupState, fraction: float) -> bool:
        return self._rank_pos[group.spec.name] < math.ceil(len(self.groups) * fraction)

    def leaders(self, symbol: str, sector: str | None, industry: str | None,
                fraction: float, statuses: tuple[str, ...]) -> list[str]:
        """The stock's groups that pass the gate, rank in the top `fraction`, and have a listed status."""
        return [g.spec.name for g in self.groups_for(symbol, sector, industry)
                if g.strict(self.basis) and g.status in statuses and self.in_top(g, fraction)]

    # ------------------------------------------------------------- reporting
    def records(self) -> list[dict]:
        rows = []
        for g in sorted(self.groups, key=lambda g: g.rank_score):
            row = {"group": g.spec.name, "rank": self._rank_pos[g.spec.name] + 1, "rank_score": round(g.rank_score, 3), "status": g.status,
                   "qualifies": g.strict(self.basis), "ew_minus_cw_1m": g.ew_minus_cw_1m}
            for tag, e in (("ew", g.ew), ("cw", g.cw)):
                row.update({f"{tag}_etf": e.symbol if e else None,
                            f"{tag}_ret_1m": e.ret_1m if e else None, f"{tag}_rel_1m": e.rel_1m if e else None,
                            f"{tag}_rel_3m": e.rel_3m if e else None,
                            f"{tag}_vs_sma50": e.pct_vs_sma50 if e else None})
            rows.append(row)
        return rows

    def render(self) -> str:
        f = pd.DataFrame(self.records())
        pct = [c for c in f.columns if c.startswith(("ew_", "cw_")) and not c.endswith("_etf")] + ["ew_minus_cw_1m"]
        for c in set(pct):
            f[c] = f[c].map(lambda v: "" if v is None or pd.isna(v) else f"{v:+.1%}")
        cols = ["rank", "group", "qualifies", "status", "ew_etf", "ew_ret_1m", "ew_rel_1m", "ew_rel_3m", "ew_vs_sma50",
                "cw_etf", "cw_ret_1m", "cw_rel_1m", "cw_vs_sma50", "ew_minus_cw_1m"]
        n = int(f["qualifies"].sum())
        return (f"SECTOR GATE (basis: {self.basis}; equal weight vs RSP, cap weight vs SPY; "
                f"ranked by 1m+3m relative): {n}/{len(f)} groups qualify\n" + f[cols].fillna("").to_string(index=False))


def specs_etfs(specs: list[GroupSpec]) -> set[str]:
    return {e for s in specs for e in (s.ew, s.cw) if e} | {EW_BENCHMARK, CW_BENCHMARK}


def specs_holdings(specs: list[GroupSpec]) -> set[str]:
    return {e for s in specs for e in s.holdings}
