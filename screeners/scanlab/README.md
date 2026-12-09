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
python -m scanlab estimates --refresh                      #    consensus snapshots for revision rules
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

## Earnings timing (recorded on every scan)

`days_since_earnings` and `days_to_earnings`: calendar days from the run's as-of date to the last
and next report dates in FMP's earnings calendar (100 days each way, one call per day; past days
cached in `.cache/earnings/`). A report dated on the as-of day counts as 0 days since. Recorded so
results can be split into earnings-driven and non-earnings moves; never a filter.

## Sector (recorded on every scan)

`sector` comes from FMP's company screener (same call as the universe). Financials ("Financial
Services": banks, insurers, asset managers) are handled per scan, decided 2026-12-09:
- scan #1: `non_financial` rule; cash-flow, D/E and coverage tests don't apply to them
  (setting `exclude_financials`, default true);
- scan #3: ROE (TTM net income / equity) replaces ROIC, same thresholds.

## Scan #1: antifragile

| | List A: in play (wide) | List B: as specified |
|---|---|---|
| Benchmark rule | 10d and 20d return beat **each** of SPY/QQQ by `a_rs_margin_10d` / `a_rs_margin_20d` | 10d and 20d return >= 0 **and** SPY and QQQ both negative |
| Structure | close > rising 200 SMA | close > rising 50 and 200 SMA |
| 52w high | within 15% | within 10% |
| Liquidity | 20d ADV >= $25M | same |
| Fundamentals | OCF/NI >= 1.10, FCF yield >= 4.5%, FCF margin expanding YoY, D/E < 0.60, interest coverage > 8x | same |

Suggestions only ever adjust List A's RS margins. List B and the fundamentals are never touched.

## Scan #2: pocket_pivot (Retail Capitulation / Institutional Absorption)

Built exactly as specified. Interpretations approved 2026-12-09 are numbered.

| Group | Rule (all evaluated on today's bar, #7) |
|---|---|
| Trend integrity | close > 50 SMA > 200 SMA; weekly MACD(12,26,9) histogram this week > last week, current partial week included (#2) |
| Supply exhaustion | >= 3 of the 5 sessions **before** today below the 30th percentile of log volume over the 60 sessions ending yesterday (#3) |
| Pocket pivot | close > prior close; close within +/-2% of the 10 or 21 EMA (#4); volume > highest down-day volume of the prior 10 sessions, pass if there was no down day (#5) |
| Wick rejection | low < prior low or < 21 EMA; close >= 40% of the day's range from the low; zero-range day fails (#6) |
| Fundamental | FY1 consensus EPS and revenue both higher than ~30 days ago (#1c, #1d) |

Lists: **T** = the technical rules; **F** = T + revisions. F shows PENDING until 30 days of
estimate history exist (#1a), around 2027-01-21. Universe as scan #1, no liquidity floor (#8).
Recorded, never filtered: `days_since_pocket_pivot` (sessions since the last up-close + near-EMA +
volume trigger, within 20 sessions; #7) and `adv_usd_20d` (20-day average dollar volume, to judge
tradability given no liquidity floor). Earnings timing is recorded too (see above).

### Estimate revision history

FMP and London Strategic Edge both serve only the *current* consensus (LSE's `earnings_calendar`
overwrites each report's estimate in place), so history is built here:
`python -m scanlab estimates --refresh` snapshots every universe symbol whose latest snapshot is
7+ days old; symbols evaluated by a revision rule get a fresh snapshot that day. Stored in
`cache/estimates_history.json.gz` (committed).

## Scan #3: volatility_compression (Low-Beta Volatility Compression, HV6 / HV100)

Built as written, with the 10 interpretations approved 2026-12-09. All rules use the latest
completed session.

| Rule | Implementation |
|---|---|
| NATR ceiling (#3) | Wilder ATR(14) / close x 100 < 2.2 |
| Compression (#4) | HV6 / HV100 < 0.55; HV = sample stdev of daily log returns (annualisation cancels) |
| ID / NR4 (#5) | inside day (high < prior high and low > prior low) OR NR4 (range strictly smallest of last 4) |
| Retracement (#6) | swing high = highest high of the last 20 sessions, at least 1 session old; impulse low = lowest low in the 40 sessions before it; (swing high - close) / (swing high - impulse low) strictly between 20% and 45%. The spec's 60% clause is redundant under 45%; the exact fraction is recorded so the 45-60% band can be studied |
| Uptrend (added 2026-12-09) | close > 200-day SMA, on S, T and F |
| ROIC (#7) | financials use ROE instead (see Sector). Others: TTM operating income x (1 - tax rate) / (total debt + equity - cash); tax rate = TTM tax / TTM pretax, clamped 0-50%; non-positive invested capital fails |
| Surprise streak (#8) | each of the last 4 reported quarters: actual EPS strictly above estimate; a match or missing estimate fails |

Lists (#1): **S** = Stalking (wide funnel, added 2026-12-09 at user request); **T** = technical rules;
**F** = T + ROIC + streak (the scan as written). T and F are unchanged.

Stalking list S, for visual review and a watch list. Members are sorted by `strict_passed` (how
many of F's 6 rules they also pass), then RS:

| S rule | Strict rule |
|---|---|
| NATR < 3.0% | < 2.2% |
| HV6/HV100 < 0.75 | < 0.55 |
| ID or NR4 on any of the last 3 sessions | today only |
| retracement 15-60% (the spec's outer bound) | 20-45% |
| close > 200-day SMA (the concept's "broader uptrend") | not in the parameters |
| ROIC >= 10% | >= 15% |
| >= 3 EPS beats in the last 4 quarters | 4 of 4 |

`possible_pending_deal` (recorded, never filtered) flags a 20-session close range under 2.5% with
NATR under 0.8%: the pinned price of a pending cash takeover, which mimics a volatility coil. No trend filter
is in the parameters (#2), so trend context is recorded instead: `pct_above_sma50/200`,
`sma50_rising`, `sma200_rising`, plus `adv_usd_20d`, `inside_day`, `nr4`. Universe as scan #1, no
liquidity floor (#9). Surprise history comes from FMP `earnings` (one call per technical passer).

## Scan #4: sector_rotation (Equal-Weight vs Cap-Weight Sector Rotation Drill-Down)

Built with the 10 interpretations approved 2026-12-09 and **equal weight as the primary gate**
(user direction: equal-weight groups matter more than the cap-weighted SPDRs).

**Sector gate.** 50 groups in `scans/sector_rotation/groups.py`:
- 11 GICS sectors: Invesco equal-weight ETF (RSPT, RSPH, ... vs RSP) + cap-weight SPDR (XLK, XLV, ... vs SPY);
- industries mapped by FMP industry: SPDR S&P industry ETFs (modified equal weight: XSD, XSW,
  XBI, XHE, XHS, KRE, KCE, KIE, XAR, XTN, XHB, XRT, XME, XOP, XES, XTL) plus cap-weight/theme
  ETFs from the user's list (SMH, IGV, FDN, IYZ, ESPO, IBB, IHI, PPH, ITA, BOAT, ITB, PEJ, BETZ,
  SLX, COPX, GDX, SIL, OIH, AMLP, TAN);
- themes with no FMP industry, mapped by current ETF holdings: CIBR+BUG, WCLD+CLOU, SOCL, IDGT,
  SHLD, PAVE, ARKG, PBE, PHO, GDXJ, SILJ.

An ETF passes when it is above its 50-day SMA AND its 1-month (21-session) return is positive.
With `gate_basis = "ew"` the equal-weight ETF decides for groups that have one; others use their
only ETF. Status per group: `confirmed` (both pass), `broad` (EW passes, CW fails: strength under
the mega-caps), `megacap` (CW only), `fail`. Groups are ranked by the mean percentile of 1- and
3-month performance relative to RSP (equal weight) or SPY (cap weight). The table prints with
each run and is saved in `briefing.json` under `sector_gate`. A stock qualifies if any of its
groups (sector, industry, themes) passes. Not mapped: country funds (EWY, KURE), commodity funds
(UNG), FFTY, and broad multi-sector funds (IGF, GNR, GUNR).

**Constituents.** RS rating >= 85 (ranked within our universe before screening), close >= 8%
above the 200-day SMA.

**Quality.** Current-quarter gross margin >= mean of the latest 12 quarters (incl. current);
financials use net margin. Fewer than 12 quarters fails. Not meaningful, so it fails: TTM revenue
under $100M, or a current-quarter gross profit (net income for financials) <= 0 (approved 2026-12-09:
stops tiny-revenue biotechs passing on noise).

Lists (funnel reversed for this scan, approved 2026-12-09; the spec as written is already a
watch-list-sized result): **T** = technical rules; **F** = full spec; **A** = final short list =
F + at least one of the stock's passing groups ranks in the top third of the gate table with
status `broad` or `confirmed` (backed by equal weight) + RS >= 90. The gate table shows each
group's `rank`. Recorded: `industry`, `groups` (each group with its status), `adv_usd_20d`.

## Other data sources

London Strategic Edge (free key stored for `download.londonstrategicedge.com`, header `X-API-Key`,
60 calls/min): 10y daily candles, `financial_reports` back to 1983, `earnings_calendar` surprises back
to 1985. Earmarked for historical backtests of the scans.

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
