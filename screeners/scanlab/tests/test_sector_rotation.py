import numpy as np
import pandas as pd
import pytest

from scanlab import metrics
from scanlab.fundamental_data import FundamentalData
from scanlab.models import FundamentalSnapshot, PriceBars, Quarter
from scanlab.scans.base import ScanContext
from scanlab.scans.sector_rotation.scan import SectorRotationScan
from scanlab.sectors import GroupSpec, SectorGate
from fakes import FakeFundamentals

IDX = pd.bdate_range(end="2026-12-08", periods=130)


def line(start, end):
    return pd.Series(np.linspace(start, end, len(IDX)), index=IDX)


def dipped(level=100.0, drop=0.08):
    """Flat, then falls over the last month: below 50d SMA, negative 1m."""
    s = pd.Series(level, index=IDX, dtype=float)
    s.iloc[-21:] = np.linspace(level, level * (1 - drop), 21)
    return s


SPECS = [
    GroupSpec("Health Care", "RSPH", "XLV", sector="Healthcare"),
    GroupSpec("Technology", "RSPT", "XLK", sector="Technology"),
    GroupSpec("Cyber", None, "CIBR", holdings=("CIBR",)),
]
CLOSES = {"RSP": line(100, 100), "SPY": line(100, 100),
          "RSPH": line(100, 110), "XLV": dipped(),          # broad strength under a weak cap-weight index
          "RSPT": dipped(), "XLK": line(100, 120),          # mega-cap driven
          "CIBR": line(100, 115)}


def gate(basis="ew"):
    return SectorGate.build(SPECS, CLOSES, basis, holdings={"CIBR": {"PANW"}})


def test_status_labels_expose_megacap_skew():
    g = {x.spec.name: x for x in gate().groups}
    assert g["Health Care"].status == "broad"
    assert g["Technology"].status == "megacap"


def test_equal_weight_basis_decides():
    assert gate("ew").qualifies("X", "Healthcare", None)[0]
    assert not gate("ew").qualifies("X", "Technology", None)[0]
    assert gate("cw").qualifies("X", "Technology", None)[0]
    assert gate("ew").qualifies("X", "Technology", None)[1]   # loose: CW passes, so stalking allows it


def test_theme_membership_by_holdings():
    assert gate().qualifies("PANW", "Technology", None)[0]     # tech fails on EW, but its theme passes
    assert not gate().qualifies("MSFT", "Technology", None)[0]


def test_ranking_orders_by_relative_performance():
    names = [r["group"] for r in gate().records()]
    assert names[0] == "Cyber" and names[-1] == "Technology"


def q(rev=1e8, gp=4e7, ni=1e7):
    return Quarter("2026-09-30", rev, ni, 15.0, 1.0, 12.0, 10.0, gross_profit=gp)


def test_margin_stability():
    qs = [q(gp=4.2e7)] + [q(gp=4e7)] * 11
    cur, avg = metrics.margin_stability(qs, "gross_profit", 12)
    assert cur == pytest.approx(0.42) and cur > avg
    assert metrics.margin_stability(qs[:11], "gross_profit", 12) is None
    assert metrics.margin_stability([q(gp=None)] * 12, "gross_profit", 12) is None


def snap(qs):
    return FundamentalSnapshot("ABC", tuple(qs), 0.0, 100.0, 1e4)


def run_fund(qs, sector=None):
    data = FundamentalData("ABC", FakeFundamentals({"ABC": snap(qs)}), sector=sector)
    return {c.name: c for c in SectorRotationScan().fundamental(data, None)}


def test_margin_rule_and_revenue_floor():
    assert not run_fund([q(gp=3.95e7)] + [q(gp=4e7)] * 11)["margin_stability_12q"].passed
    big = [q(rev=1e8, gp=4.2e7)] + [q(rev=1e8, gp=4e7)] * 11
    assert run_fund(big)["margin_stability_12q"].passed
    tiny = [q(rev=1e6, gp=9e5)] + [q(rev=1e6, gp=1e4)] * 11          # small biotech: fails as not meaningful
    assert not run_fund(tiny)["margin_stability_12q"].passed
    loss = [q(rev=1e8, gp=-1e6)] + [q(rev=1e8, gp=-5e6)] * 11        # improving but negative gross profit
    assert not run_fund(loss)["margin_stability_12q"].passed


def test_financials_use_net_margin():
    qs = [q(gp=None, ni=1.2e7)] + [q(gp=None, ni=1e7)] * 11
    r = run_fund(qs, sector="Financial Services")
    assert r["margin_stability_12q"].passed and "net margin" in r["margin_stability_12q"].threshold


def bars(sym, drift):
    close = 100 * np.cumprod(np.full(260, 1 + drift))
    f = pd.DataFrame({"high": close, "low": close, "close": close, "volume": 1e6},
                     index=pd.bdate_range(end="2026-12-08", periods=260))
    return PriceBars(sym, f)


def test_constituent_filter():
    ctx = ScanContext({}, profiles={"ABC": ("Healthcare", None)}, rs_ratings={"ABC": 90.0}, sector_gate=gate())
    r = {c.name: c for c in SectorRotationScan().technical(bars("ABC", 0.002), ctx)}
    assert all(r[n].passed for n in ("sector_gate", "rs_rating_85", "pct_above_sma200_8"))
    ctx2 = ScanContext({}, profiles={"ABC": ("Technology", None)}, rs_ratings={"ABC": 80.0}, sector_gate=gate())
    r2 = {c.name: c for c in SectorRotationScan().technical(bars("ABC", 0.002), ctx2)}
    assert not r2["sector_gate"].passed and not r2["rs_rating_85"].passed


def test_final_list_needs_top_group_backed_by_equal_weight():
    g = gate()   # Health Care = broad (EW passes, CW fails); Cyber = pass (theme, no EW) and ranked first
    assert g.leaders("ABC", "Healthcare", None, 1.0, ("broad", "confirmed")) == ["Health Care"]
    assert g.leaders("PANW", None, None, 1.0, ("broad", "confirmed")) == []        # theme status is "pass"
    assert g.leaders("ABC", "Healthcare", None, 0.30, ("broad", "confirmed")) == []  # HC not in top third of 3
    ctx = ScanContext({}, profiles={"ABC": ("Healthcare", None)}, rs_ratings={"ABC": 92.0}, sector_gate=g)
    r = {c.name: c for c in SectorRotationScan().technical(bars("ABC", 0.002), ctx)}
    assert r["a_rs_rating_90"].passed and r["a_group_leadership"].passed is False  # HC ranks 2nd of 3
