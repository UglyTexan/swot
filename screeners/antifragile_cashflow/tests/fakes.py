from __future__ import annotations

import numpy as np
import pandas as pd

from antifragile.models import FundamentalSnapshot, PriceBars, Quarter
from antifragile.ports import DataUnavailable


def quarter(rev=1000.0, ni=100.0, ebit=150.0, interest=5.0, ocf=130.0, fcf=110.0) -> Quarter:
    return Quarter("2026-09-30", rev, ni, ebit, interest, ocf, fcf)


def snapshot(recent: Quarter | None = None, prior: Quarter | None = None, debt=200.0,
             equity=1000.0, mcap=8000.0) -> FundamentalSnapshot:
    recent = recent or quarter()
    prior = prior or quarter(fcf=90.0)  # lower margin a year ago -> expansion
    return FundamentalSnapshot("TEST", (recent,) * 4 + (prior,) * 4, debt, equity, mcap)


def trending_bars(symbol="TEST", n=300, drift=0.001, last_leg=0.0, last_leg_len=20,
                  volume=1_000_000.0, start=100.0) -> PriceBars:
    """Smooth uptrend; optionally replace the final `last_leg_len` bars with drift `last_leg`."""
    steps = np.full(n, drift)
    steps[-last_leg_len:] = last_leg
    close = start * np.cumprod(1 + steps)
    frame = pd.DataFrame({"high": close * 1.005, "close": close, "volume": volume},
                         index=pd.bdate_range(end="2026-12-08", periods=n))
    return PriceBars(symbol, frame)


class FakePrices:
    def __init__(self, bars: dict[str, PriceBars]) -> None:
        self._bars = bars

    def daily_bars(self, symbol: str, sessions: int) -> PriceBars:
        if symbol not in self._bars:
            raise DataUnavailable(f"{symbol}: no data")
        b = self._bars[symbol]
        return PriceBars(symbol, b.frame.tail(sessions))


class FakeFundamentals:
    def __init__(self, snaps: dict[str, FundamentalSnapshot]) -> None:
        self._snaps = snaps
        self.calls: list[str] = []

    def fundamentals(self, symbol: str) -> FundamentalSnapshot:
        self.calls.append(symbol)
        return self._snaps[symbol]
