# Phase 0 — repository scan before building the Signal Analysis tab

Scan date: 2026-12-11. Branch `arena/2bb5b2aa-vn-indexes-market-breadth`, base commit `bb123d5d` ("data: update 2026-12-10").
Everything below was measured in this checkout, not copied from the brief. Where the brief (§3 of the master prompt) is
out of date, the difference is called out explicitly.

Baseline gates, run **before** adding anything:

| Gate | Result |
|---|---|
| `pip install -r requirements.txt && python -m pytest -q` | **70 passed in 2.6 s** (README says 29 — stale) |
| `python tools/check_frontend.py` | **OK** (one advisory: `frontend/app/fundamental/` is the retired route) |
| `python tools/check_data.py` | **OK** — 1,318 valued stocks, P/E 72 %, P/B 83 %, 0 impossible dates |
| `cd frontend && npm install && npm run build` | **OK**, 20 s, 10 static routes, `/market-analysis` 110 kB |

---

## 1. Inventory, and every difference from §3 of the brief

### 1.1 Backend (`backend/`, 22 modules, ~2,600 lines)

| Module | Lines | Role |
|---|---|---|
| `config.py` | 74 | all tunables (dates, endpoints, units, weights, filing lags) |
| `store.py` | 126 | deterministic JSON I/O: `write_if_changed` (atomic temp+replace), `dumps` (NaN→null), `load_prices`/`save_prices` (one file per calendar year), `series_list` |
| `yuanta_api.py` | 215 | HTTP client, holiday/JS-challenge redirect handling, retries |
| `collect_data.py` | 286 | universe discovery + incremental OHLCV, 15-day overlap re-check to detect price adjustments |
| `indicators.py` | 202 | ~70 causal indicators, `compute_indicators(df, bench_close)` |
| `calculate_indicators.py` | 59 | latest-row snapshot per symbol (+ optional per-symbol history, disabled) |
| `calculate_breadth.py` | 192 | market/exchange/index breadth from wide date×symbol matrices |
| `valuation.py` / `calculate_valuation.py` | 147 / 143 | P/E, P/B engine and outputs |
| `collect_fundamentals.py` / `fundamentals_api.py` / `statements.py` / `field_map.py` | 254 / 176 / 90 / 130 | Vietstock statements → `data/statements`, `data/fundamentals` |
| `classification.py` | 67 | sector / industry / group partition |
| `universe.py` | 46 | equities + index membership view |
| `history_coverage.py`, `era_compare.py`, `validate_data.py` | 80 / 161 / 82 | monitoring + integrity |
| `peers.py`, `discover_fields.py`, `probe.py` | 86 / 58 / 35 | diagnostics |

There is **no** `signals.py`, `calculate_signals.py` or `signals_backtest.py`, and no `data/signals/` directory.

### 1.2 Workflows (`/.github/workflows/`)

| File | Trigger | Notes |
|---|---|---|
| `daily_update.yml` | **`workflow_dispatch` only** | the three `cron` entries (09:00 / 10:30 / 13:00 UTC = 16:00 / 17:30 / 20:00 VN) are **commented out**. Pipeline: tests → probe → collect → indicators → breadth → valuation → validate → history_coverage → era_compare → commit if changed. Concurrency group `market-data-update`. |
| `fundamentals.yml` | `cron "0 12 * * 1-5"` + dispatch (`full`, `symbols`, `limit`, `rebuild_only`) | collect → valuation → history_coverage → era_compare → commit |
| `manual_backfill.yml` | dispatch (`full`, `symbols`) | same tail as daily |
| `check_frontend.yml` | push on `frontend/**`, `tools/**`, `data/fundamentals/**`, `data/valuation/**`; dispatch | path-comment/import check → `npm install` → valuation T-S test → chart T-S test → indicator-docs test → `next build` → `tools/check_data.py` |

Differences vs §3: the "Automatic every trading day" claim is not currently true — the schedule is disabled. The brief's
pipeline order is otherwise accurate (valuation sits between breadth and validate). There is **no** R2 sync workflow,
although `docs/STORAGE_ARCHITECTURE.md` describes one.

### 1.3 Frontend (`frontend/`, Next.js 14.2.15, React 18.3.1, TS 5.5.4, Tailwind 3.4.13, lightweight-charts 4.2.0, lucide-react 0.441.0, katex)

Routes: `/` (overview), `/market-analysis`, `/breadth`, `/valuation`, `/screener`, `/stock/[symbol]` (Technical | Fundamental
tab switch via `?view=fundamental`), `/monitor`, plus the **retired** `/fundamental` page that still builds.
Components: `Nav`, `Clock`, `ThemeToggle`/`ThemeProvider`, `TickerCommandSearch` (⌘K), `CandleChart`, `LineChart`,
`Sparkline`, `FundamentalView`, `BulkSelectionControls`, `Ui` (`Page`, `Loading`, `ConfigWarning`), and a
`components/market-analysis/**` tree (selector, per-index card, overlays, indicator board/gauge/formula/methodology).
Libraries in `lib/`: `data.ts` (fetch + `useJSON` + `BASE`/`FALLBACK_BASE`), `prices.ts`, `ta.ts` (browser mirror of the
Python indicators), `chart-*.ts`, `valuation.ts`, `market-analysis.ts`, `index-registry.ts`, `indicator-docs.ts`,
`indicator-signals.ts`.

Differences vs §3: Market Analysis (with index selector, KPI strip, overlay chart) exists; navigation is restyled with
icons, colour-coded hover states, an active gradient, a clock and a theme toggle; the ⌘K palette exists and routes to
`/stock/<SYM>`; Stock analysis has the Technical|Fundamental switch. `frontend/app/market-analysis/page.tsx` has **no**
path comment on line 1 (`"use client"` is first) — `check_frontend` only rejects *wrong* path comments, so this passes.

### 1.4 Tests and tools

* `tests/` — 11 files, **70 tests**: API parsing, timestamps, indicators (incl. truncation/no-look-ahead), breadth,
  incremental sync, fundamentals field matching, valuation, classification, history, "challenge" (JS redirect).
* `tools/` — `check_frontend.py` (required files, import resolution, path comments), `check_data.py` (dates, TTM, P/E,
  P/B, field matching), `test_frontend_logic.mjs`, `test_chart_logic.mjs`, `test_indicator_docs.mjs` (Node, run against
  `tsc`-compiled `lib/` files).

---

## 2. What data actually exists per stock

Universe: **1,516 equities** in `data/stocks.json` (all `SymbolType = "ST"`): **805 UPCOM, 412 HOSE, 299 HNX**.
`data/prices/stocks/` has **1,519** symbol folders (3 folders are no longer in `stocks.json`), 24 index folders.

### 2.1 Price history

* Earliest bar 2010-01-04; **391 / 1,519** symbols reach the requested start (2010-03-31 or earlier).
* First-bar year distribution: 2010: 573 · 2011: 63 · 2012: 19 · 2013: 17 · 2014: 26 · 2015: 92 · 2016: 126 ·
  2017: 242 · 2018: 123 · 2019: 51 · 2020: 47 · 2021: 40 · 2022: 21 · 2023: 12 · 2024: 21 · 2025: 19 · 2026: 27.
  (The 2016–2018 wave is the listing boom; pre-2016 cross-sections are thin.)
* Bars per stock: min 14, median 2,776, max 4,225. ≥60 bars: 1,514 · ≥120: 1,505 · ≥252: 1,489 · ≥504: 1,469.
* Schema `{d[],o[],h[],l[],c[],v[]}`, adjusted, **prices in thousand VND** (VCB last 48.65 = 48,650 VND), volume in shares.
* Latest session 2026-12-10 for 1,516 symbols; 3 symbols are stale (2026-11-26, 2026-11-27, 2026-12-07) — the `HALTED`
  case is real but rare. `A32` shows zero volume on many days.

### 2.2 Indicator snapshot (`data/indicators/snapshot_stocks.json`)

1,519 rows × **71 columns** — exactly the list in §3 of the brief (`close … perf_200, rs_ratio, rs_5…rs_200`), with
`bars` and `date`. Note `STOCK_HISTORY_BARS = 0`, so there is **no per-symbol indicator history**: any cross-sectional
time series (score history, backtest) must be recomputed from prices in memory, as `calculate_breadth.py` does.

### 2.3 Valuation (`data/valuation/snapshot.json`, 1,318 rows)

Per stock: `exchange, sector, industry, group, close_vnd, price, mcap, pe, pb, ni_ttm, equity, loss, filing_age_days, stale`.
Valid **P/E 949 (72 %)**, valid **P/B 1,097 (83 %)**, 146 loss-makers (P/E blank, by design). Latest TTM period is
2026Q3 for 1,074 stocks.

### 2.4 Fundamentals and statements

* `data/fundamentals/*.json`: **1,318 files**, 200 symbols have no statements at all (the brief says "a few hundred").
  ≥4 quarters with a profit line: **1,218**; equity present: 1,315; shares present: 1,315.
* `data/statements/*.json`: **1,319 files**, all four reports present in every file (KQKD 1,319, CDKT 1,319,
  LCTT 1,319, CSTC 1,319). English labels are populated and are the primary match key (`field_map.pick` EN → VI fallback).
* Sample English labels confirm the entity-type rules of §4.5 are implementable **from labels alone**:
  * bank: `Net interest income`, `Interest income and similar income`, `Loans, advances and finance leases to customers`,
    `Deposits from customers` (VCB, BID, TCB);
  * securities: `Gains from financial assets at fair value through profit or loss (FVTPL)`, `Revenue from brokerage services`
    (SSI, VND);
  * insurance: `Insurance premium (01=1+2-3)`, `Gross written premium`, `Reinsurance premium ceded`, `Reinsurance premium assumed`
    (BVH, BMI);
  * other: `Revenue`, `Net revenue`, `Cost of goods sold`, `Operating profit` (HPG, VNM, REE, MWG).
  Label-frequency scan over all 1,319 files: "net interest income" 28, "fvtpl"/"brokerage" 43, insurance premium family 11,
  "net revenue" 1,291.
* Caveats confirmed: filing dates are **assumed** (quarter end + 30/45/30/90 days); shares = charter capital / 10,000 VND;
  `LCTT` values are mostly empty in the latest periods (looks annual/unpopulated) — do not build quarterly cash-flow rules
  on it; `CSTC` ratios (EPS, BVPS, P/E, P/B, beta) exist but their definitions/units are unverified → treat as display-only.

### 2.5 Classification

`backend/classification.py` requires an optional `data/reference/sectors.csv` — **the folder `data/reference/` does not exist** —
so sectors come only from index membership. Result in `valuation/snapshot.json`:

* **1,018 of 1,318 stocks (77 %) are `Unclassified`** — most UPCOM/HNX names are in no sector index.
* Classified: Industrials 79 · Materials 45 · Financials 45 · Real Estate 43 · Consumer Discretionary 31 ·
  Consumer Staples 25 · Utilities 14 · Energy 8 · Health Care 5 · Information Technology 3.
* Quirk: one stock has `sector = "VNSI"` (a sector *index code* that `SECTOR_INDEX_NAMES` does not translate) — flagged, not fixed.
* No entity-type classification exists yet (bank / securities / insurance / other) — this must be built (§4.5).

**Consequence for the design:** sector-relative percentiles are only meaningful for Industrials, Materials, Financials,
Real Estate and Consumer Discretionary (≥ 8 named members). Everything else must fall back to market-wide ranks, and the
UI must say so. Group counts (Vingroup 4, etc.) are too small for peer ranking.

### 2.6 Liquidity (measured, 20-session median traded value = close × 1,000 × volume)

| Percentile | ADV20 |
|---|---|
| p10 / p25 | 0.00 bn VND (no trading) |
| median | **0.01 bn VND** |
| p75 | 0.30 bn VND |
| p90 | 6.58 bn VND |
| p95 | 30.5 bn VND |

Stocks with ADV20 ≥ 0.5 bn: **325** · ≥ 1 bn: **262** · ≥ 2 bn: **205** · ≥ 5 bn: **163**.
So the brief's default `SIGNAL_MIN_ADV_VND = 1e9` flags **~83 % of the universe as illiquid**. That is factually correct
(most UPCOM lines barely trade) but if illiquidity also *caps the class at Neutral*, ~83 % of all rows become Neutral and
the screener carries almost no information. This is open question **Q1**.

---

## 3. Runtime and size baselines (measured on this checkout)

| Step | Time | Peak RSS |
|---|---|---|
| `backend.calculate_indicators` (1,519 stocks, 4,225 bars) | **47.2 s** | ~90 MB |
| `backend.calculate_breadth` (1,516 stocks × 4,223 days, ~60 float32 matrices) | **41.6 s** | **~2.8 GB** |
| `backend.calculate_valuation` (1,318 stocks, 26 scopes) | **43.8 s** | ~1 GB |
| `pytest -q` (70 tests) | 2.6 s | — |
| `next build` | 20 s | — |

Disk: `data/` = **469 MB** (`prices` 216 MB, `statements` 173 MB, `valuation` 39 MB, `breadth` 23 MB, `fundamentals`
12 MB, `indicators` 8.6 MB, `monitor` 80 KB); `.git` = 86 MB. GitHub's "keep it under ~1 GB" guidance is being
approached: the signals step must stay compact (one snapshot ~1–3 MB, no per-day history files except the 120-day score
matrix and the weekly-refreshed validation file).

**Budget implication:** the brief allows ≤ 6 min and ≤ 4 GB for the signals step. Reusing the breadth-style wide-matrix
approach at full 4,223-day depth while keeping ~10 float32 matrices alive is ~260 MB per matrix family, so the step must
compute factors for the **last ~260 sessions only** in the daily run and use a **weekly-sampled panel** for the backtest.
`calculate_breadth` itself already uses 2.8 GB — the runner (ubuntu-latest, 16 GB) is fine, but I will not add a second
full-depth matrix set.

---

## 4. Existing UI patterns to reuse

* **Layout**: `frontend/app/layout.tsx` wraps every page in `<ThemeProvider><Nav/>{children}`. `Page` (in
  `components/Ui.tsx`) gives the `mx-auto max-w-7xl space-y-4 p-4` wrapper and the `ConfigWarning`.
* **Theme**: the whole `slate` palette is remapped to CSS variables in `globals.css`; light is the default, `.dark` is the
  charcoal theme. Cards are `rounded-xl border border-slate-800 bg-slate-900 p-4`; accents are `sky/blue` for actions,
  `emerald/rose` for up/down. Colour is never the sole carrier (icons + text are always present) — I will keep that.
* **Navigation**: `components/Nav.tsx` — `ITEMS: NavItem[]` with `href, label, icon (lucide), match(pathname, fundamental),
  iconCls, hoverCls, title`. Active state = gradient pill; mobile drawer reuses the same list. A `Signal Analysis` entry is
  a one-line addition (icon from lucide, e.g. `Radar`), placed after `Market Analysis`.
* **Global search**: `components/TickerCommandSearch.tsx` (⌘K / `/`, fuzzy on `stocks.json`, navigates to `/stock/<SYM>`).
  Extending it to "open the signal detail" means navigating to `/signals#SYM` or `/signals?sym=SYM` — cheap and
  consistent; I will add a second action ("Signal analysis") only if it does not disturb the existing keyboard flow.
* **Tables**: `/screener` and `/valuation` show the house style — sticky header, `text-[11px] uppercase tracking-wider`
  headers, `tabular-nums`, sort caret, pill filters, client-side filtering in `useMemo`, CSV/`BulkSelectionControls`.
  ~1,500 rows must be paginated (the screener already caps at 300 rows).
* **Charts**: `LineChart` (multi-series, used by `/valuation`), `Sparkline` (20-day price mini-chart), `CandleChart`
  (lightweight-charts) — I will reuse `Sparkline` and `LineChart`, no new chart library.
* **Data access**: `useJSON<T>(path)` / `getJSON<T>(path)` with `BASE` + GitHub-raw fallback and in-memory request
  de-duplication; `fmt`, `tone`, `num` helpers. Types live in `lib/data.ts`.
* **Node logic tests**: `tools/test_frontend_logic.mjs` + `tsc lib/x.ts --outDir /tmp/...` compiled in
  `check_frontend.yml` — a new pure-TS module (filter/sort logic) can be covered the same way.

---

## 5. Risks, blockers and open questions

### Risks found

1. **Sector coverage is 23 %.** Sector-relative valuation/momentum ranks are impossible for the other 77 %; the only honest
   fallback is market-wide ranking + an explicit "sector unknown" flag in the UI and in the validation output.
2. **Liquidity distribution is extremely skewed** (median ADV 10 M VND). A 1 bn threshold marks 83 % illiquid (see Q1).
3. **`daily_update.yml` has no schedule** — the tab will only refresh when the workflow is dispatched. The signals step
   itself is unaffected, but "updates automatically every trading day" is not true today (out of scope to re-enable, flagged).
4. **`data/` is 469 MB and statements alone 173 MB.** The signals outputs must be a rounding error, and `data/signals`
   must never be rewritten wholesale day to day (`write_if_changed` handles that).
5. **Breadth-style wide matrices cost 2.8 GB.** The signals step must be scoped to 260 sessions for scoring and to a
   weekly-sampled panel for the backtest (see §3).
6. **376 symbols lack sufficient history for a full 12-month momentum factor** (first bar after 2023). Eligibility flags
   (`short_history`) are therefore not cosmetic.
7. **Cash-flow (`LCTT`) and ratio (`CSTC`) tables are unverified** → no signal may depend on them; only KQKD + CDKT
   (through `data/fundamentals`) are used, exactly like valuation.
8. **`A32`-style zero-volume stocks** produce `vol_ratio_20 = 0` and degenerate ADX/MFI; every factor needs a missing/degenerate rule.
9. **The `VNSI` sector label** (1 stock) is an artefact of `classification.py`; the signals code must not treat index codes
   as sector names when building sector groups.
10. **No `data/reference/` folder** — both the sector CSV and the entity-type override CSV are optional and absent; the
    pipeline must work without them (and create them only if the owner wants seeds).

### Open questions (answered by the owner in this session — see the PR description)

* **Q1 — liquidity policy.** 1 bn VND is the brief's default, but it flags 83 % of the market. Options were: (a) literal
  cap at Neutral; (b) warning at 1 bn, class cap only below a lower "untradeable" floor; (c) single 0.5 bn cap.
* **Q2 — trading-status field.** Capturing `SymbolAdminStatusCode` requires an additive change to
  `collect_data.discover_universe` plus a full universe re-collection. Skip for now, or add?
* **Q3 — sector fallback.** Accept market-wide percentile for the 77 % unclassified names (with a visible flag), or spend
  effort seeding `data/reference/sectors.csv` first?
* **Q4 — entity-type overrides.** Rely on statement-label detection alone, or also seed `data/reference/entity_types.csv`
  for the ~30 banks / ~40 securities firms / ~11 insurers where labels are ambiguous?

### Answers recorded (defaults applied, all configurable)

* **Q1 → (b)** `SIGNAL_MIN_ADV_VND = 1e9` raises the `ILLIQUID` warning; `SIGNAL_UNTRADEABLE_ADV_VND = 1e8` caps the
  class (no bullish class, maximal Neutral). Both are in `config.py`; the UI shows the tier per stock.
* **Q2 → skip** the `SymbolAdminStatusCode` capture for now (no change to `collect_data.py`); `TRADING_STATUS` is left in
  the warning catalogue as "not evaluated — field not collected" so it cannot silently disappear.
* **Q3 → market-wide fallback** with `sector_ranked: false` on every affected row, stated in the methodology section and
  in `validation.json`.
* **Q4 → detection only**, plus the optional override file if it ever appears; the detected type and its evidence
  (matched line labels) are written into `snapshot.json` so a wrong classification is visible.

---

## 6. Findings from Phase 2 that change the picture (added while implementing, not silently "fixed")

1. **The brief's `VOL_SPIKE = 1.8×` can never fire.** HV20 is computed over a window nested inside HV60, so the ratio is
   bounded by √(60/20) = 1.73. With 1.8 the warning was dead code. `SIGNAL_VOL_SPIKE_RATIO` is now **1.4**, the
   plain-English text on the page is generated from the config value, and a test pins the bound. This is a threshold
   change on a rule that could not previously trigger, i.e. it adds a warning that was always silent — not a retune of
   a working rule.
2. **Revenue and profit were in different currencies.** Statement facts arrive in VND million while `ni_ttm`, equity and
   liabilities are stored in VND, so `net margin = ni / revenue` was **10⁶ times too large**. Effect: `MARGIN_COMPRESSION`
   fired for 434 stocks with texts such as "net margin fell 1,485,916,100 basis points", and `margin_trend` was unusable.
   Fixed in `signals.py` (× `FUND_UNIT`), with a regression test; the two route-specific ILLIQUID texts were fixed too
   (a stock could be flagged illiquid and still be told its traded value was 2.6 bn). Nothing in `collect_data.py` /
   `collect_fundamentals.py` changed — the raw data was right, our interpretation was wrong.
3. **Beta was silently NaN for every stock.** `cov / var` where `var` was a *Series* aligns a DataFrame on its column
   labels, not on dates, so `beta_inv` was 100 % missing and the risk family quietly ran on four factors. Fixed with
   `.div(var, axis=0)`; a test now asserts a 2× benchmark-mover gets beta ≈ 2.
4. **The composite score does not validate.** Full walk-forward over 874 weekly dates: 20-session mean IC +0.001
   in 2010–2019 and **−0.056 (t −4.7) in 2020→today**, with the top decile underperforming the bottom by 3.0 pp
   (−3.4 pp net of costs). The split by liquidity explains most of it — IC +0.053 (t 3.9) among the 238 liquid names,
   −0.049 (t −5.5) among the 1,074 untradeable ones. The tab therefore says **"Experimental – not validated"**, the
   number is in `data/signals/validation.json`, `docs/SIGNALS.md` §9.4 and the PR. Reversing the score to make the
   backtest look good would be fitting on the evaluation period, so it was not done.
5. **Memory, not CPU, is the binding constraint.** The first backtest attempt tried to hold the full 4,223 × 1,516
   panel grid and was OOM-killed on a 4 GB runner; it now walks forward in blocks of 60 rebalance dates (~2.3 GB peak,
   ~6 minutes for all 874 dates).
