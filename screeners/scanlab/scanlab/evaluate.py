"""Does each filter earn its place? Forward returns + leave-one-out attribution.

For every past run and horizon h (sessions), forward return = close h sessions after
the run date / close on the run date - 1, plus the same minus SPY and QQQ.

Leave-one-out test, per list L and criterion c in L:
  population = symbols passing every criterion of L except c
  compare forward excess return of those that passed c vs those that failed c.
If the failed group does as well as the passed group, c is not adding value.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from scanlab.history import RunRecord
from scanlab.ports import PriceSource
from scanlab.scans.base import ListSpec

log = logging.getLogger(__name__)
HORIZONS: tuple[int, ...] = (5, 10, 20)
BENCHMARKS: tuple[str, ...] = ("SPY", "QQQ")


def close_panel(prices: PriceSource, symbols: Sequence[str], sessions: int = 253,
                workers: int = 8) -> pd.DataFrame:
    """Dates x symbols of daily closes (uses the price cache when warm)."""
    def fetch(sym: str) -> tuple[str, pd.Series | None]:
        try:
            return sym, prices.daily_bars(sym, sessions).close
        except Exception as exc:  # missing history just drops the symbol
            log.debug("%s: %s", sym, exc)
            return sym, None

    with ThreadPoolExecutor(max_workers=workers) as pool:
        pairs = list(pool.map(fetch, symbols))
    return pd.DataFrame({s: c for s, c in pairs if c is not None}).sort_index()


def forward_returns(records: Sequence[RunRecord], panel: pd.DataFrame,
                    horizons: Sequence[int] = HORIZONS) -> pd.DataFrame:
    """Long table: as_of, symbol, horizon, fwd_ret, fwd_vs_SPY, fwd_vs_QQQ (only matured horizons)."""
    rows = []
    dates = panel.index
    for rec in records:
        start = pd.Timestamp(rec.as_of)
        if start not in dates:
            continue
        i = dates.get_loc(start)
        for h in horizons:
            if i + h >= len(dates):
                continue
            ret = panel.iloc[i + h] / panel.iloc[i] - 1
            frame = pd.DataFrame({"symbol": ret.index, "fwd_ret": ret.values})
            for b in BENCHMARKS:
                if b in ret:
                    frame[f"fwd_vs_{b}"] = frame["fwd_ret"] - ret[b]
            frame["as_of"], frame["horizon"] = rec.as_of, h
            rows.append(frame)
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def attribution(records: Sequence[RunRecord], fwd: pd.DataFrame, lists: dict[str, ListSpec],
                metric: str = "fwd_vs_SPY") -> pd.DataFrame:
    """One row per (list, criterion, horizon): n/mean/median for passed vs failed, and the spread."""
    if fwd.empty:
        return pd.DataFrame()
    results = pd.concat([r.frame.assign(as_of=r.as_of) for r in records], ignore_index=True)
    merged = fwd.merge(results, on=["as_of", "symbol"], how="inner")
    merged = merged[merged["error"].isna()]
    out = []
    for list_name, spec in lists.items():
        names = [n for n in spec.all if f"{n}_ok" in merged]
        for c in names:
            others = [f"{n}_ok" for n in names if n != c]
            pop = merged[merged[others].fillna(False).astype(bool).all(axis=1)] if others else merged
            pop = pop[pop[f"{c}_ok"].notna()]  # not evaluated (e.g. pending history) is not a fail
            ok = pop[f"{c}_ok"].astype(bool)
            for h, grp in pop.groupby("horizon"):
                p, f = grp.loc[ok.loc[grp.index], metric], grp.loc[~ok.loc[grp.index], metric]
                out.append({"list": list_name, "criterion": c, "horizon": h,
                            "n_pass": len(p), "n_fail": len(f),
                            "mean_pass": p.mean(), "mean_fail": f.mean(),
                            "median_pass": p.median(), "median_fail": f.median(),
                            "spread_mean": p.mean() - f.mean()})
    return pd.DataFrame(out)


def list_performance(records: Sequence[RunRecord], fwd: pd.DataFrame,
                     lists: dict[str, ListSpec]) -> pd.DataFrame:
    """Mean forward excess of each list's members vs the whole scanned universe."""
    if fwd.empty:
        return pd.DataFrame()
    results = pd.concat([r.frame.assign(as_of=r.as_of) for r in records], ignore_index=True)
    merged = fwd.merge(results, on=["as_of", "symbol"], how="inner")
    out = []
    for h, grp in merged.groupby("horizon"):
        row = {"horizon": h, "universe_n": len(grp), "universe_vs_SPY": grp["fwd_vs_SPY"].mean()}
        for name in lists:
            col = f"in_list_{name}"
            members = grp[grp[col].fillna(False).astype(bool)] if col in grp else grp.iloc[0:0]
            row[f"{name}_n"] = len(members)
            row[f"{name}_vs_SPY"] = members["fwd_vs_SPY"].mean()
            row[f"{name}_vs_QQQ"] = members["fwd_vs_QQQ"].mean() if "fwd_vs_QQQ" in members else None
        out.append(row)
    return pd.DataFrame(out)


def regime_outcomes(records: Sequence[RunRecord], fwd: pd.DataFrame) -> pd.DataFrame:
    """SPY forward return grouped by the briefing's regime label."""
    if fwd.empty:
        return pd.DataFrame()
    labels = {r.as_of: (r.briefing or {}).get("label") for r in records}
    spy = fwd[fwd["symbol"] == "SPY"].assign(label=lambda d: d["as_of"].map(labels))
    return spy.groupby(["label", "horizon"])["fwd_ret"].agg(["count", "mean"]).reset_index()
