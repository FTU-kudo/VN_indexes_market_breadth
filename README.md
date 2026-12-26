# Vietnam Market Intelligence

Daily Vietnamese equity data (Yuanta `ysradar` APIs) → GitHub JSON files → technical indicators + market breadth → Next.js dashboard on Vercel.
No database: **the repository is the data store**; GitHub Actions is the scheduler; the dashboard reads `raw.githubusercontent.com`.

```
backend/   yuanta_api.py  collect_data.py  calculate_indicators.py  calculate_breadth.py  validate_data.py  indicators.py  store.py  config.py
           signals.py  calculate_signals.py  signals_backtest.py      (Signal Analysis tab, see docs/SIGNALS.md)
           tracker.py  calculate_tracker.py                           (track record of the published picks, docs/TRACKER.md)
           api_surface.py  probe.py                                 (endpoint discovery / connectivity, see docs/YUANTA_API_AUDIT.md)
tests/     247 pytest tests (API parsing, timestamps, indicators incl. no-look-ahead, breadth, incremental sync)
data/      written by the workflows (see "Data layout")
frontend/  Next.js 14 + TypeScript + Tailwind + lightweight-charts
.github/workflows/  daily_update.yml  fundamentals.yml  signals_backtest.yml  manual_backfill.yml  check_frontend.yml
```

## Setup (about 10 minutes)
1. Create a **public** GitHub repo (raw URLs must be readable without a token) and push this folder.
2. *Settings → Actions → General → Workflow permissions* → **Read and write**.
3. *Actions → Manual backfill → Run workflow* (full = true). First run downloads 2020-01-01 → today for every symbol.
4. Vercel → *Add New Project* → import the repo → **Root Directory = `frontend`**. Add env var
   `NEXT_PUBLIC_DATA_BASE_URL = https://raw.githubusercontent.com/<OWNER>/<REPO>/main/data`. Deploy.
   `frontend/vercel.json` skips builds for data-only commits, so daily data pushes do not redeploy.
5. From then on `daily_update.yml` runs Mon–Fri 09:00 UTC (16:00 Vietnam), commits only when data changed.

Local: `pip install -r requirements.txt && pytest && python -m backend.collect_data && python -m backend.calculate_indicators && python -m backend.calculate_breadth && python -m backend.validate_data`.
Frontend: `cd frontend && cp .env.example .env.local && npm install && npm run dev`.

## What was verified, and what was not
Verified from real browser captures of the three endpoints: JSON shapes (`{success,response[]}`; history `{s:"ok",bars:[{t,o,h,l,c,v}]}`), `t` = 00:00 UTC of the trade date, index/stock field names, `exchange=HSX` and `index_code=VN100` parameters. The parsers' unit tests use records copied from those captures.

**Not verified (the build sandbox could not reach `ysradar.yuanta.com.vn`; the code has not made a live call):**
- `exchange=HNX` / `exchange=UPCOM` values, and whether every index code from `list_index` works as a `history` symbol or `index_code`. Failures are logged per symbol to `data/monitor/status.json` and shown on the Monitor page; nothing is guessed.
- Which `SymbolType` values exist besides `"ST"`. Only `ST` is treated as an equity (`EQUITY_SYMBOL_TYPES` in `config.py`). The first run records the full type distribution in `status.json → universe.symbol_types`; widen the set if ETFs or others should be included.
- Rate limits. Concurrency is 8 workers with exponential back-off; lower `MAX_WORKERS` if you see 429s.
- **Price adjustment.** VIC's first 2020 bar is 51.06, far below its traded price then, so the history looks *adjusted* (and in thousand VND). Adjusted history changes retroactively, which would corrupt an append-only store. Each run therefore re-fetches the last 15 days and compares closes; any mismatch (> 0.01%) triggers a full re-download of that symbol. A halted stock with no bars in the overlap window cannot be checked, so run the manual backfill (full) occasionally, e.g. monthly.

## Data layout
| Path | Content |
|---|---|
| `data/indexes.json`, `stocks.json`, `constituents.json` | discovered universe (stocks carry exchange, SymbolType, index memberships) |
| `data/constituents_history.json` | first snapshot + dated add/remove log (history begins at the first run) |
| `data/prices/{stocks,indexes}/<SYM>/<year>.json` | columnar OHLCV `{d,o,h,l,c,v}`; past years are immutable unless an adjustment is detected |
| `data/indicators/snapshot_{stocks,indexes}.json` | latest value of ~70 indicators per symbol (screener, stock table) |
| `data/indicators/indexes/<CODE>.json` | last 500 bars of every indicator per index |
| `data/breadth/<GROUP>.json`, `index.json` | full daily breadth history for MARKET, HOSE, HNX, UPCOM and every index with constituents |
| `data/signals/{snapshot,summary,changes,score_history}.json` | Signal Analysis: one row per stock per day (score, class, confidence, setups, warnings, drivers), the aggregate counts, the day's changes, 120 sessions of scores for the sparklines |
| `data/signals/validation.json` | walk-forward check of those scores (IC by era, deciles, costs, warning outcomes), the family/factor attribution, the published-list result and the product bar — read by the Signals tab (verdict card) and the Method & evidence tab |
| `data/tracker/journal/<as_of>.json`, `data/tracker/{picks,outcomes,episodes}.json` | track record: the lists as published (frozen entry price and benchmark level, write-once), the outcome of every pick at 5/20/60/250 sessions, the aggregates and the positions. Read by the `/track-record` tab and the counts card on `/signals`; see docs/TRACKER.md |
| `data/monitor/status.json`, `validation.json` | last data change, latest session, counts, failures, integrity results |

### Deliberate deviations from the brief
- **Stock indicator history is not stored** (only the latest-row snapshot). ~1,500 stocks × 1,700 bars × 70 indicators would be ~180 M values rewritten and re-diffed in Git. Chart overlays (SMA, BB, RSI, MACD) are computed in the browser from OHLCV (`frontend/lib/ta.ts`, mirrors the Python). Set `STOCK_HISTORY_BARS` in `config.py` to store a rolling window per stock if you want it. Indexes keep 500 bars.
- Breadth is recomputed from full history every run (idempotent), but it is cheap because only snapshots/aggregates are written.
- Schedule is Mon–Fri only. Holidays need no calendar: the latest session is the last VNINDEX bar, and a day without a new bar requests nothing and commits nothing. (GitHub disables scheduled workflows after 60 days without repository activity; data commits count, but a long gap would need a manual re-enable.)

### Storage estimate (estimate, not measured on real data)
~1,500 equities × ~1,700 bars × ~45 B ≈ 100–120 MB raw JSON, roughly 30–40 MB compressed in Git. A synthetic test (300 symbols, 4-decimal random prices, pessimistic) wrote 34 MB. Daily growth is a few hundred KB; only the current-year file per symbol is rewritten. Stay well below GitHub's ~1 GB guidance; no Git LFS needed.

## Breadth methodology
- Calendar = VNINDEX trading dates. A stock without a bar is excluded from that day's numerator **and** denominator (never forward-filled). Percentages need ≥ 5 valid members.
- MA/RSI/MACD are computed on each stock's own bars. 1/5/20-day returns use calendar-aligned closes (NaN if either day is missing). Advancing/declining/unchanged = sign of the 1-day return.
- New N-day high/low: close above/below the max/min of the **previous** N closes (today excluded); 52-week = 252 bars.
- A/D line = cumulative (advancing − declining) from the group's first date.
- **Survivorship bias:** the API only lists current stocks and current constituents, so every group uses *current* membership for all history and excludes delisted names. This is stamped in each breadth file (`membership_basis`) and shown on the Breadth page. `constituents_history.json` begins recording real changes from the first run onward.
- **Composite score (0–100)** = weighted mean of five components, renormalised over those available: MA (mean % above MA20/50/200) 0.35, A/D (10-day mean of adv/(adv+dec)) 0.20, highs/lows (10-day 50d-high share) 0.15, % MACD bullish 0.15, % RSI>50 0.15. Weights live in `config.py` or `python -m backend.calculate_breadth --weights ma=0.4,ad=0.2,hl=0.1,macd=0.15,rsi=0.15`. It is a descriptive heuristic; its predictive value has **not** been tested.

## Signal methodology (Signals tab + the Method & evidence tab)
Full method statement: **[docs/SIGNALS.md](docs/SIGNALS.md)**; the audit of the repo and the open owner questions are in
[docs/SIGNALS_SCAN_REPORT.md](docs/SIGNALS_SCAN_REPORT.md). The evidence has its own tab: **`/method`** carries the whole
method statement, the walk-forward check, the family and factor attribution, what the published list has earned and the bar
it is judged against; the Signals tab keeps today's list plus a compact verdict card that links there (`MethodLink.tsx`).
The short version:

- **Universe** 1,516 HOSE/HNX/UPCOM equities; a stock needs 60 sessions for any signal and 120 for a full score. Halted
  (no bar in 5 sessions) and untradeable (ADV20 < 0.1 bn VND) names are capped at Neutral and keep a row, so nothing is
  silently dropped.
- **Scoring** 33 factors in 6 families (Trend .25, Momentum .25, Relative strength .15, Money flow .10, Value/quality .15,
  Risk .10). Each factor is winsorised at the 1st/99th percentile, converted to a percentile rank inside the eligible
  universe (**sector-relative** where a sector has ≥ 8 members), averaged inside its family with renormalised weights,
  then across families. Missing inputs are never imputed; a family below 60 % coverage is dropped, not faked.
- **Classes** Strong bullish ≥ 75, Bullish 60–75, Neutral 40–60, Bearish 25–40, Avoid < 25, with ±5-point hysteresis and
  a 2-session confirmation so a stock does not flip on one tick. Bearish means *avoid or reduce* — there is no retail
  short selling. Nothing is ever labelled buy or sell.
- **Explainability** every row carries the 6 family scores, the 6 biggest factor contributions, the 7 setup tags, the
  warning codes with a plain-English sentence *and* the number behind it, and a data-quality block (bars, filing age,
  liquidity tier, whether it was ranked inside a sector).
- **Validation** `python -m backend.signals_backtest` re-runs the same engine on every weekly rebalance date since 2010
  with only the data available then, and writes `data/signals/validation.json`: Spearman IC with Newey-West t-stats
  (overlapping horizons), decile returns, the top-minus-bottom spread net of assumed costs (15 bp per side + 10 bp sell
  tax), warning outcomes, all split 2010–2019 / 2020–today. The page shows **"Experimental – not validated"** unless
  post-2020 mean IC > 0, |t| > 2 and the net spread is positive. Weights were frozen before that evaluation; the bar was
  not moved afterwards. The same file now also carries the **attribution** (IC of every family and factor, on all names
  and on the tradeable names the site can publish), the **product** (the published selection — tradeable, bullish or
  better, best 25, equal weight — against the tradeable universe with no score, net of turnover) and a **product bar
  declared before the window it is judged on** (from 2027-01-01). All of it is rendered on the **Method & evidence** tab
  (`/method`), with the per-factor IC table underneath; the measurement is the upgrade, and nothing was re-weighted on the
  window that produced the numbers.
- **Track record** `python -m backend.calculate_tracker` freezes the lists the signals step just published (entry price,
  benchmark level, tier, gate reason, cost, warning codes) into `data/tracker/journal/<as_of>.json` — write-once, because
  the snapshot it comes from is overwritten tomorrow and an adjustment can rewrite the price history. Every run then
  re-measures the older picks at 5/20/60/250 **VNINDEX sessions**: excess vs the index, net of costs, worst close in the
  window, with `pending` / `ok` / `no_bar` / `stale` counted separately and `insufficient` under 30 evaluated picks.
  This is an audit trail of what was published, not the backtest above (different question, different numbers). It has
  its own tab, **`/track-record`** (horizon switcher, one row per class, and the tracked stocks with their entry price,
  live mark and per-horizon excess); the Signals tab keeps a counts card with the `N of 4 columns readable` badge. The table opens as **positions** — one row per stock per
  continuous spell on the list, so a name that stays for three weeks is one row, not fifteen, and a re-pick after it
  leaves opens a numbered new position — with an *Every pick* switch for the name-days the aggregates use.
- **Known biases**, repeated in the UI: survivorship (only symbols listed today exist), assumed filing dates, approximate
  share counts, adjusted price history, current sector membership. None of it is investment advice.
- **Where to find it**: the Overview page carries a one-glance strip (class distribution bar, regime, validation badge,
  the strongest setups and the biggest risk flags) whose chips link straight into the tab with the filter applied
  (`/signals?class=bullish`, `/signals?q=FPT`). That strip reads only `summary.json` + `validation.json` (~46 KB), so the
  landing page stays light, and it renders nothing if the signals step has not produced a snapshot yet.

## Indicator reference (all causal; verified by a truncation test that compares every column)

The Market Analysis chart opens with **SMA 20, SMA 50 and SMA 200** drawn (`DEFAULT_ENABLED_KEYS` in
`frontend/lib/chart-indicators.ts`) and one card per enabled overlay under *Indicator breakdown*; any other indicator is one
chip away. Each card carries the current value, its status badges, a sparkline and the full formula/initialisation
description from `frontend/lib/indicator-docs.ts`.
SMA/EMA 5,10,20,50,100,200 (EMA `adjust=False`, first value after n bars) · RSI 6/9/14/21 (Wilder, α=1/n) · MACD 12/26/9 · Stochastic %K14/%D3 · Williams %R 14 · ROC 12 · ADX/DI± 14 (Wilder) · Parabolic SAR (0.02/0.02/0.2) · Supertrend (ATR 10, ×3) · Ichimoku 9/26/52 (cloud shown at its plotted date, i.e. shifted +26; Chikou span omitted because it needs future data) · ATR 14 · Bollinger 20,2 (population σ), %B, width · historical volatility 20/60 (log returns, ×√252, %) · drawdown from running peak and 252-bar max drawdown · OBV · volume SMA 10/20/50 and ratio to SMA20 · liquidity: `adv20_vol` (20-session average share volume), `adv20_val_bn` (20-session average traded value, close × 1,000 × volume, bn VND) and `zero_vol_days_20` (dead sessions in 20) — see `docs/LIQUIDITY.md` · MFI 14 · accumulation/distribution line · performance 5/10/20/50/100/200 bars · relative strength = stock performance − VNINDEX performance (percentage points) plus `rs_ratio` = close / VNINDEX close. OBV, A/D line and the running-peak drawdown depend on the series start (2020-01-02 or IPO date).

## Financial statements (Yuanta → Vietstock)

`backend/collect_fundamentals.py` walks every stock's statements backwards in six-quarter pages and stores them in
`data/statements/<SYM>.json` (line items per report + the period index), then `backend/statements.py` → `build_quarters`
turns the four reports into one row per quarter (revenue, profit, equity, charter capital, shares) and
`backend/calculate_valuation.py` turns those into trailing P/E, P/B and the peer percentiles on the dashboard.

**What changed in December 2026.** Yuanta moved the statements API to
`https://ysradar.yuanta.com.vn/api/v3/vietstock/financial_statement/report` — same path and parameters, but on the
main `ysradar` host; the old `ysradarapi.yuanta.com.vn` host stopped answering, which is why the Fundamentals workflow
spent hours in `ConnectTimeoutError` retries and collected nothing. Probing the new endpoint from a GitHub runner (the
build sandbox cannot reach Yuanta, so the check runs as a throw-away workflow on a GitHub runner) settled three things:

- **`page_size` is capped at 6 quarters**, whatever it asks for (`5, 10, 20, 40` return `5, 6, 6, 6`), and `page_index`
  walks backwards. A page is therefore 6 quarters and `walk_back` re-anchors one quarter before the oldest period it
  received: 2010 → 2026 is **12 requests per report, 48 per stock** (measured: two full 2010→2026 walks in 14 s).
- **`report_type=BCTT` is a condensed dashboard view, not the full statements**: for BSR and HPG it returns 14 income
  statement lines (vs 25), 20 balance-sheet lines (vs 143), no cash flow at all and 12 ratio lines (vs ten ratio blocks).
  The stored statements therefore stay on the four full reports `KQKD`/`CDKT`/`LCTT`/`CSTC`. `parse_report` still tags
  each block from its own `report_component_name(_en)` (`FUND_COMPONENT_TYPES`), because a single report can answer with
  several blocks — cash flow arrives as `CashFlow Indirect` + `CashFlow Direct`, ratios as ten blocks.
- **The response carries no filing/publish date** (only `year_period`, `term_code`, `period_begin`/`period_end` as
  `YYYYMM` ints and the `united`/`audited_status` flags). The quarter end is derived from `(year, term)` and the publish
  date is assumed (`PUBLISH_LAG_DAYS`), so P/E at a past date uses the filing lag, not the real filing. When the same
  quarter arrives twice (consolidated and parent-only), the consolidated column is kept. `null` values are preserved and
  never erase a stored number.

**History from 01/01/2010.** `FUND_FLOOR_YEAR = 2009` walks back through 2009Q1 so the first quarters of 2010 are
complete; `FUND_MAX_BATCHES = 16` (≈ 96 quarters at 6 per page) is the hard stop. The live walk returns 2010Q1 as the
oldest quarter for HPG/VNM and 2016Q3 for BSR (its listing date), so the API's own floor is respected. A `--full` run is
resumable: a stock whose stored history already reaches the floor is only refreshed, and `--offset/--limit` run the
universe in slices so each slice can finish and commit (`Fundamentals update` → *Run workflow*, `full=true`,
`offset=0,500,1000,1500`). On disk today: 1,319 of the 1,516 equities have a statements file, 618 of them start in 2010
and 1,106 already carry 2026Q3 — the first full run adds the missing symbols.

**One refused quarter no longer costs a symbol its history.** Yuanta's statement endpoint answers
`error_code 5001` (a server-side SQL error) for a handful of individual quarters — `HAG`/`PVD`/`VIP` 2022Q1,
`BVB`/`SHA` 2023Q3 and 16 more. `walk_back` used to raise on the first one, which discarded everything already
downloaded for that symbol; it now retries that window from the quarter after it (the refused period is usually still
inside the neighbouring window), then hops back and keeps the rest. The refused windows are listed per symbol in
`data/monitor/status.json → fundamentals.partial_list` (19 symbols on 2026-12-11, every one of them recovered to 2010
or its listing date). A failure on the *first* window of a symbol is still reported as that symbol failing.

**Schedule.** `Fundamentals update` now runs every day at 19:00 Vietnam time (most days commit nothing — every file is
diffed before it is written) and `Daily update` (prices) runs Mon–Fri at 16:00, 17:30 and 20:00 Vietnam time. Both are
serialised by the same `concurrency` group, so the statement job never rewrites the data a price job is pushing. A run
that copies some stocks and fails others still commits what it downloaded and then fails the job with the failed list in
`data/monitor/status.json`.

**Endpoint map.** `docs/YUANTA_API_AUDIT.md` lists every Yuanta endpoint the repo calls with its live status, the
endpoint families that exist and are unused (`/ysw/api/v3/sector/{info,valuation,fluctuation}` — 177 ICB sectors with
P/E, P/B, ROE, foreign buy/sell value and forecasts), and the data that does **not** exist on either base (filing dates,
corporate actions, delisted names, per-stock foreign flow) with the shape we would need. Re-run it any time with
`python -m backend.api_surface --test`, and document a newly supplied URL with
`python -m backend.api_surface --url "<url>" --params "a=1"`.

**What was verified on the live API** (from a GitHub runner; the build sandbox has no route to Yuanta): the host
answers and redirects through Yuanta's `jskey` challenge, `BCTT`/`KQKD`/`CDKT`/`LCTT`/`CSTC` all respond, a full walk of
HPG and VNM returned 67 quarters (2010Q1 → 2026Q3) in 15 requests each before the page size was raised, BSR returned its
38 quarters from 2016Q3, and the collector rebuilt HPG/VNM/BSR into 38–67 valuation quarters with no missing field —
HPG came out at P/E 6.21 and P/B 1.15, values consistent with the stored history. Still untested: rate limits at 1,516
stocks (concurrency is 6 workers with back-off; lower `MAX_WORKERS` if 429s appear) and whether a handful of listings
answer with the parent-only statement only. `data/monitor/status.json → fundamentals` reports per-stock status, and
`python -m backend.discover_fields --symbols BSR,VCB` prints, per stock, which line item each valuation field matched and
every period key the API returns.

## Operations
- Re-run after a bad day: Actions → *Manual backfill* (optionally `symbols=VIC,VHM`, `full=true`).
- Financial statements: Actions → *Fundamentals update* (`full=true` for the 2010→now walk, `offset=N` to run it
  in slices, `symbols=BSR,VCB` for a spot check, `rebuild_only=true` to re-derive P/E inputs from stored statements
  without a single download).
- Pipeline order: universe → incremental OHLCV → indicators → breadth → valuation → **signals** (fail-soft) → **track record** (fail-soft) → validate → commit. Validation failures (VNINDEX missing/stale > 14 days, > 5% of series with errors, missing derived files) block the commit step.
- Partial collection failures do not discard successful symbols; the job still ends red if the benchmark failed or > 20% of requests failed.
- Runs are serialised by a `concurrency` group; reruns are idempotent (files are rewritten only when bytes change, writes are atomic).
- *Signals backtest* runs weekly (Saturday 10:00 Vietnam) or on demand: `python -m backend.signals_backtest --start 2015-01-01`. It rewrites `data/signals/validation.json`, which is what the validation badge on the Signal Analysis tab reads. A failing signals step never blocks the price data: the tab keeps the previous snapshot.

## Fundamental analysis

`backend/financials/` turns the stored statements into a traceable analysis record per symbol: a 100-metric dictionary,
a mapping engine that resolves Vietnamese and English line names against the four provider templates, nine data
statuses (missing is never zero), derived ratios with documented refusal rules, accounting validation, industry-aware
coverage-gated scoring, and five-year history with deterioration/recovery signals. Read `docs/FUNDAMENTALS_ENGINE.md`
for the method and `docs/examples/financials/` for one record per statement template.

```bash
python -m backend.analyze_fundamentals --symbols HPG,VCB --jobs 4   # one or many symbols
pytest tests/test_financials.py -q                                   # 50 tests
```
