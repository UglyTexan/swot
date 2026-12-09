# Anti-Fragile Cash Flow & Negative-Breadth Divergence Screener

Finds companies whose earnings are backed by real cash and whose balance sheets don't depend on the rate cycle, **and** that are holding near highs while SPY/QQQ are falling.

## Rules

| Gate | Criterion | Default | Computation |
|---|---|---|---|
| Fundamental | OCF / Net Income (TTM) | ≥ 1.10 | sum of last 4Q; fails if NI ≤ 0 |
| Fundamental | FCF yield (TTM) | ≥ 4.5% | TTM FCF / market cap |
| Fundamental | FCF margin YoY expansion | > 0 | TTM FCF/Rev minus the prior-year TTM (Q5–Q8) |
| Fundamental | Debt / Equity | < 0.60 | latest-quarter total debt / equity; fails if equity ≤ 0 |
| Fundamental | Interest coverage (TTM) | > 8× | TTM operating income / TTM interest expense; zero interest = pass |
| Technical | 10d and 20d return | ≥ 0% **while benchmarks < 0** | close-to-close over N sessions |
| Technical | Structure | close > SMA50 and > SMA200, each rising | "rising" = SMA today > SMA 20 sessions ago |
| Technical | Farley proximity | ≥ 90% | close / 252-session high |
| Technical | Liquidity | ≥ $25M | 20-day mean of close × volume |

All thresholds live in `antifragile/config.py` (`Thresholds`).

## Run

```bash
pip install -r requirements.txt
export FMP_API_KEY=...            # FMP Starter plan or above (needs quarterly statements)
python -m antifragile.cli                       # full US universe, market cap ≥ $1B
python -m antifragile.cli --symbols MSFT GOOGL META
python -m antifragile.cli --ignore-regime       # find candidates even in an up-tape
python -m antifragile.cli --full-report --out all.csv
```

Flow: check the SPY/QQQ regime, then run the technical gate (1 API call per ticker), then the fundamental gate (4 calls) **only for technical survivors**. The CSV holds every metric and a pass/fail flag for each criterion.

## TradingView

`pine/antifragile_technical_gate.pine` (Pine v6, compiler-validated) implements the technical gate. Add it in Pine Editor, open **Pine Screener**, pick the indicator, filter `AF Pass = 1` on the daily timeframe. Best used on a watchlist of fundamental-gate survivors.

## Architecture

```
cli.py ──► screener.py ──► gates.py ──► metrics.py      (pure rules, no I/O)
   │            │
   └──► fmp.py (adapters) ──implements──► ports.py (Protocols)
```

To swap the data vendor (IBKR, Polygon), implement `PriceSource` / `FundamentalsSource` from `ports.py`. Rule code doesn't change.

## Tests

```bash
python -m pytest -q tests
```
