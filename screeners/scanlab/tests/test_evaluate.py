import numpy as np
import pandas as pd

from scanlab import evaluate as ev
from scanlab.history import RunRecord
from scanlab.scans.base import ListSpec


def test_forward_returns_and_leave_one_out():
    dates = pd.bdate_range("2026-01-01", periods=30)
    panel = pd.DataFrame({
        "SPY": np.linspace(100, 100, 30),
        "QQQ": np.linspace(100, 100, 30),
        "WIN": np.linspace(100, 130, 30),   # strong forward
        "LOSE": np.linspace(100, 90, 30),   # weak forward
    }, index=dates)
    as_of = dates[0].strftime("%Y-%m-%d")
    frame = pd.DataFrame({
        "symbol": ["WIN", "LOSE"],
        "in_list_X": [True, False],
        "f1_ok": [True, True],     # both pass f1
        "f2_ok": [True, False],    # f2 separates winner from loser
        "error": [None, None],
    })
    rec = RunRecord(as_of, {}, {"label": "Pullback in uptrend"}, frame)
    fwd = ev.forward_returns([rec], panel, horizons=(5,))
    assert set(fwd["symbol"]) >= {"WIN", "LOSE"}
    spec = {"X": ListSpec("x", ("f1", "f2"))}
    attr = ev.attribution([rec], fwd, spec).set_index("criterion")
    assert attr.loc["f2", "spread_mean"] > 0          # f2 adds value
    assert attr.loc["f1", "n_fail"] == 0               # f1 removed nothing here
    perf = ev.list_performance([rec], fwd, spec)
    assert perf.loc[0, "X_n"] == 1 and perf.loc[0, "X_vs_SPY"] > 0
    assert len(ev.regime_outcomes([rec], fwd)) == 1


def test_unmatured_horizon_is_skipped():
    dates = pd.bdate_range("2026-01-01", periods=3)
    panel = pd.DataFrame({"SPY": [1, 1, 1], "A": [1, 1, 1]}, index=dates)
    rec = RunRecord(dates[0].strftime("%Y-%m-%d"), {}, None, pd.DataFrame({"symbol": ["A"], "error": [None]}))
    assert ev.forward_returns([rec], panel, horizons=(5,)).empty
