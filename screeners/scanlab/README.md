# scanlab: FMP stock scans with market briefing, run history and filter evaluation

All scans run in the cloud environment (`swot`). The FMP API key is stored as a network
secret there and injected by the proxy; nothing to export. Locally: `export FMP_API_KEY=<key>`.

## Daily workflow

```bash
cd screeners/scanlab
python -m scanlab brief    --scan antifragile             # 1. market briefing + suggested settings
python -m scanlab approve  --scan antifragile --suggested # 2. accept, or:
python -m scanlab approve  --scan antifragile --set a_rs_margin_20d=0.04 --note "why"
python -m scanlab run      --scan antifragile             # 3. run with APPROVED settings, saved to history
python -m scanlab evaluate --scan antifragile             #    forward returns + filter attribution
```

Nothing changes settings automatically. `run` always uses `settings/<scan>.json` (approved);
if the briefing suggests otherwise it prints a note and still uses the approved values.

## Market briefing

| Signal | Source |
|---|---|
| SPY/QQQ 5/10/20/50d returns, vs 50/200 SMA, % off 52w high | FMP daily history |
| Breadth: % of universe above 50/200 SMA, new 52w highs vs lows | FMP exchange-wide quotes (3 calls) |
| VIX level and 10d change | FMP `^VIX` |
| 10Y Treasury yield and 20d change | FMP treasury rates |

Regime label (rules in `scanlab/briefing.py`):
**Correction** if SPY is 10%+ off its high or below its 200 SMA; **Strong uptrend** if SPY is above
both SMAs, within 3% of its high and 50%+ of stocks are above their 50 SMA; **Pullback in uptrend** if
SPY is above its 200 SMA but below its 50 SMA or 3-10% off its high; otherwise **Choppy**.

## Relative strength (recorded on every scan)

For every stock, every run, whether or not a scan filters on it:
- `rs_{5,10,20,50}d_vs_{SPY,QQQ}`: stock return minus benchmark return (0.03 = 3 points)
- `rs_rating`: 1-99 percentile of weighted 12-month performance (40% last quarter, 20% each prior quarter)

## Scan #1: antifragile

| | List A: in play (wide) | List B: as specified |
|---|---|---|
| Benchmark rule | 10d and 20d return beat **each** of SPY/QQQ by `a_rs_margin_10d` / `a_rs_margin_20d` | 10d and 20d return >= 0 **and** SPY and QQQ both negative |
| Structure | close > rising 200 SMA | close > rising 50 and 200 SMA |
| 52w high | within 15% | within 10% |
| Liquidity | 20d ADV >= $25M | same |
| Fundamentals | OCF/NI >= 1.10, FCF yield >= 4.5%, FCF margin expanding YoY, D/E < 0.60, interest coverage > 8x | same |

Suggestions only ever adjust List A's RS margins. List B and the fundamentals are never touched.

## Data and cost

- Price bars cached per day in `.cache/` (not committed): briefing, scan and evaluation share one fetch.
- Fundamentals cached 7 days in `cache/fundamentals.json.gz` (committed, reused by scheduled runs).
  Market cap is re-based to the current close so FCF yield stays current.
- Fundamentals are fetched only for symbols that pass a list's technical rules.

## History and evaluation

```
settings/<scan>.json                 approved settings, when, why
runs/<scan>/<as_of>/settings.json    settings used
runs/<scan>/<as_of>/briefing.json    briefing at run time
runs/<scan>/<as_of>/results.csv.gz   every symbol, every metric, pass/fail per criterion
runs/<scan>/evaluation_<as_of>.csv   latest filter attribution
```

`evaluate` computes 5/10/20-session forward returns vs SPY/QQQ for every saved run, then:
- **List performance**: members of each list vs the whole universe.
- **Filter attribution (leave-one-out)**: for each rule, among stocks passing every *other* rule of the
  list, forward excess return of those that passed it vs those that failed it. A rule whose failures do
  as well as its passes is not earning its place.
- **Regime outcomes**: SPY forward return by briefing label.

Needs several weeks of daily runs before conclusions are meaningful.

## Adding a scan

Create `scanlab/scans/<name>/` with a settings dataclass and a class implementing the `Scan`
protocol in `scanlab/scans/base.py` (lists, technical, fundamental, suggest), then register it in
`scanlab/scans/__init__.py`. Data, caching, RS, briefing, history and evaluation come for free.

## Tests

```bash
python -m pytest -q tests
```
