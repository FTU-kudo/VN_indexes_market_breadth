# Yuanta API audit — what works, what is missing, what to ask for

Measured on **2026-12-11** from a GitHub Actions runner (the build sandbox has no route to Yuanta), by
`backend/api_surface.py`: one unauthenticated `GET` per endpoint, HTTP status recorded, first record of every reply kept.
No brute force: only paths that appear in Yuanta's own web app or that the repo already calls were tried.

```bash
python -m backend.api_surface --test                    # crawl the app, list API paths, GET each one
python -m backend.api_surface --url "<any url>" --params "lang=vi&level=1"   # document a newly supplied endpoint
```

HTTP status is the discriminator, and `YuantaAPIError` now carries it:

| status | meaning |
|---|---|
| 200 | works today, no token |
| 400 | the path exists, it wants parameters |
| 403 | the path exists, it wants a signed-in account token |
| 404 | no such path (at that name, on that base) |

## 1. Endpoints the repo already uses — all healthy

| Endpoint | Live result (2026-12-11) |
|---|---|
| `GET /api/v3/market_data/price_board/index/list_index` | 25 indexes, fields `IndexCode/IndexName/CurrIndex/RefIndex/Ceiling/Up/NoChange/Down/Floor/…` |
| `GET /api/v3/market_data/price_board/stock/list_stock_info` | 412 HSX + 299 HNX + 805 UPCOM equities, 100 for `index_code=VN100`, fields `StockCode/Exchange/SymbolType/RefP/CeilingP/FloorP/HighestP/LowestP/OpenP/…` |
| `GET /v2/tradingview/history` | 4,224 daily bars for VNINDEX **and** HPG back to 2010-01-01 |
| `GET /api/v3/vietstock/financial_statement/report` | 6 quarters per call, `KQKD`/`CDKT`/`LCTT`/`CSTC` (fixed in PR #43 — the host had moved) |

Price data on disk confirms it: 1,516 of 1,516 equities carry a bar for the latest session, 0 failures in
`data/monitor/status.json`, 216 MB of prices.

**Nothing in the current pipeline is broken.** The statement endpoint was the only casualty, and it is fixed.

## 2. Endpoint families that work and the repo has never used — `/ysw/api/v3`

A second API base sits behind the app (`https://ysradar.yuanta.com.vn/ysw/api/v3`, the `/ysw/api/v3` string is in the
client bundle next to the `/api/v3` one). Three endpoints answer **200 with no token**, envelope `{success, data, error}`:

### `GET /ysw/api/v3/sector/info` — 177 sectors (ICB levels 1–4), 61 fields each

Valuation: `PE, PB, PS, MarketCap, EnterpriseValue, EVEBITDA, BasicEPS, ForecastEPS, ForecastPE`
Profitability: `ROE, ROCE, ROA, GrossProfitMargin, EBITDAMargin, EBITMargin, PreTaxProfitMargin, NetProfitMargin, OperatingProfitMargin`
Turnover/liquidity: `ReceivablesTurnover, InventoryTurnover, PayablesTurnover, TotalAssetsTurnover, EquityTurnover, CashRatio, QuickRatio, CurrentRatio`
Leverage: `DebtToEquity, DebtToAssets, TotalLiabilitiesToEquity, TotalLiabilitiesToAssets`
Growth: `NetRevenueGrowth, GrossProfitGrowth, PreTaxProfitGrowth, NetProfitGrowth, TotalAssetsGrowth, EquityGrowth, CharterCapitalGrowth`
Market: `CloseIndex, IndexChangePoint, IndexChangePercent, PerChange3M, TradingVolume, TradingValue, Beta6, MarketCap, SectorMarketCap, TotalMarketCap, NumberOfStocks, CloseDate`
**Foreign flow (khối ngoại), per sector:** `ForeignBuyValue, ForeignBuyVolume, ForeignSellValue, ForeignSellVolume`
Scores: `FundamentalScore, PriceStrength, SectorRating`
Identity: `SectorCode` (e.g. `tai_chinh_l1`), `SectorName`, `Level`, `Industry`, `SectorGroup`

### `GET /ysw/api/v3/sector/valuation` — 177 records
`{SectorCode, SectorName, PE, PB, ICBLevel}` — the same numbers in a flatter shape, if you only need valuation.

### `GET /ysw/api/v3/sector/fluctuation` — 177 records
`{SectorCode, SectorName, ICBLevel, IndexValue, Change, PerChange}`.

### Paths that exist but are gated
| Path | status | note |
|---|---|---|
| `/ysw/api/v3/sector/growth` | **400** | exists; wants parameters (the sector growth screen's own params) |
| `/ysw/api/v3/screener/{query,columns,industries,trading-date,units,templates,presets}` | **403** | exists; needs a signed-in Yuanta account token |

## 3. What does not exist on either base (404) — the shopping list

Every name below returned 404 on **both** `/api/v3` and `/ysw/api/v3`, and each one is something the dashboard
currently has to fake. This is the list to take to Yuanta.

| Missing data | Names tried | What the repo does instead today | What we need |
|---|---|---|---|
| **Filing / publish date** for a statement | `vietstock/financial_statement/{period,list}`, `disclosure/{list,detail}` | `PUBLISH_LAG_DAYS = {Q1:30, Q2:45, Q3:30, Q4:90}` — an assumed date. P/E at any past date, the "stale filing" warning and one factor of the Signal Analysis model all ride on that assumption | any endpoint giving `symbol, period, published_at` (or a disclosure feed) |
| **Corporate actions / dividends / splits** | `corporate_action/{list,dividend,split,rights,event,calendar}`, `stock/{dividend,corporate_action,event}` | every run re-fetches the last 15 sessions per symbol and, on any close mismatch, re-downloads the whole series (`OVERLAP_DAYS`, `ADJUSTMENT_TOL`). 216 MB of prices, and the README still has to say "the history looks adjusted" | adjustment factor per day, or a dividend/split calendar |
| **Delisted symbols & historical constituents** | `index/{constituents,list,detail}`, `stock/{info,list_stock_info}` | the universe is whatever is listed *now* (1,516 names). Every backtest is survivorship-biased and the README admits it | a listing-history / delisting feed, or constituents as of a date |
| **Shares outstanding over time** | — | `shares = charter capital / 10,000 VND par`, a derived number | share-count history (sector-level `TotalSharesOutstanding` exists, per-stock does not) |
| **Per-stock foreign flow** | `stock/foreign`, `market/foreign`, `market_data/stock/foreign` | nothing | `symbol, date, foreign_buy_value, foreign_sell_value` (the sector aggregate already arrives in `sector/info`) |
| **News / disclosures feed** | `news/{list,detail,category,latest}`, `market/{news,macro}`, `research/{list,report,recommend}` | nothing | headline, symbol, published time |
| **Ownership / insiders** | `stock/{ownership,insider}`, `vietstock/company/{shareholder,leadership}` | nothing | holder, share count, date |
| **Price unit / raw VND** | — | `PRICE_UNIT_VND = 1000.0` — flagged in `config.py` as "looks like thousand VND, verify before trusting" | one field that states the unit, or prices in VND |

Caveat that matters: **404 only proves the name is wrong**, not that the feature is absent. If the app calls one of these
through a different base, a POST, or a signed-in session, this sweep cannot see it — which is exactly why the intake tool
exists.

## 4. How to add a newly supplied endpoint (5 minutes)

1. `python -m backend.api_surface --url "<url yuanta gave you>" --params "a=1&b=2"` — prints the envelope, the record
   keys, sample values, and flags date-like and numeric-string fields. `--out docs/x.json` keeps it.
2. If the shape is what we need: add the URL to `backend/config.py` next to the other four, a `parse_*` function in the
   matching module, one test with a fixture copied from the real payload, and wire it into the collector.
3. Anything that only needs a token (403 above) is out of scope for a cron job: those need a service account and a
   decision about storing credentials in GitHub Actions.

## 5. What is worth building with what already works

- **Real ICB sectors instead of index proxies.** `backend/peers.py` compares a stock with its *index* (HOSE, VNFIN, …)
  because no sector data existed. `sector/info` gives 177 ICB sectors with `PE, PB, ROE, MarketCap, NumberOfStocks`;
  peer percentiles could be computed against actual sector medians.
- **Sector valuation and foreign-flow page.** P/E, P/B and net foreign buy/sell per sector, per session — all from the
  three endpoints above, no token.
- **Forecast column.** `ForecastEPS`/`ForecastPE` per sector would give the dashboard a forward-looking number it has
  never had.

## 6. Statement-level data quality (measured on the 1,341 stored files)

The fundamental-analysis engine (`backend/financials/`, see `docs/FUNDAMENTALS_ENGINE.md`) had to reconcile the stored
statements before it could compute a ratio. These are the gaps it hit, each measured across the whole corpus — they are
the concrete items to raise with Yuanta, in the same form as sections 1–3.

| # | Finding | Evidence | Effect |
|---|---|---|---|
| 1 | **The cash-flow statement (`LCTT`) is returned for one quarter of the year only** for 554 of 1,341 symbols (687 have all four quarters, 100 have two or three). | For 766 of 781 checked statements the `closing cash` line equals the **Q1 balance-sheet cash**, not the previous 31 December — so these are genuine Q1 statements, not annual figures in the wrong column. | OCF, capex, FCF and every cash-conversion ratio are unavailable or only quarterly-sparse for ~41% of the universe. A four-quarter TTM cannot be built, and the engine says so instead of extrapolating. |
| 2 | **No statement notes in the feed.** | No debt-covenant, lease, related-party, contingency, impairment or segment detail in any `KQKD`/`CDKT`/`LCTT` payload. | Questions that need notes (off-balance-sheet debt, lease liabilities, one-offs, segments) can only be answered as "no source", never verified. |
| 3 | **Duplicate aggregate blocks.** | The same concept appears twice with different `norm_id`s and slightly different values: HPG inventory `3006`/`3027`, VCB customer loans `4315`/`4348` and minority interest `4306`/`5699`, SSI contributed capital `4542`/`5422`, interest expense `5433`/`5441`, tax `4594`/`5479`, BVH equity `3097`/`3114`, PBT `3224`/`3226`. | Which block is authoritative is undocumented; the engine keeps the canonical id and records the twin and the size of the disagreement (`provenance.duplicates`). A note from Yuanta on which block is the audited one would remove the guesswork. |
| 4 | **Pre-2013 balance sheets do not balance.** | `assets − (liabilities + equity)` deviates by 2–12% of assets in 2010–2012 for many symbols (VIC 2010: 12.4%, FPT 2010: 7.7%, HPG 2010: 2.3%). | Ratios that depend on equity in those years are flagged `WARN`/`INVALID` per period instead of being silently used. |
| 5 | **No filing/publication date and no audited flag.** | The payload has no publish date and no reliable audited marker; `data/fundamentals/*.json` uses period end + the regulatory deadline. | "As-of" dates are assumptions, and the valuation history has to lag the TTM by a quarter to stay honest. |
| 6 | **No corporate-action or share-count history.** | Shares are derived from contributed capital / 10,000 VND par value; no split/bonus/dividend history in the feed. | EPS and per-share figures across a split are not comparable; BVPS and P/E history cannot be made split-adjusted. |
| 7 | **No bank-specific risk lines.** | The bank template exposes interest income/expense, NII, operating expenses, credit provision and loans, but no NPL, CASA, CAR, LDR or coverage ratio. | Bank analysis stops at NIM, cost-to-income (not derivable — total operating income is not a single line), provision-to-loans and ROE/ROA. NPL/CASA/CAR would need either a new endpoint or the notes in item 2. |
| 8 | **`CSTC` (provider ratios) cannot be used as raw inputs.** | `CSTC` carries pre-computed concepts (revenue growth, TTM EPS, net margin), not statement lines. | The engine treats it as a cross-check only; mapping its rows onto statement metrics would conflate a ratio with a balance. |

Measured status mix over the universe after these rules (100 metrics × 1,341 symbols): 27,902 `REPORTED`, 4,595 `MAPPED`,
37,228 `DERIVED`, 8,404 `ESTIMATED`, 18,650 `PARTIALLY_AVAILABLE`, 35,572 `MISSING`, 1,634 `NOT_APPLICABLE`,
115 `INVALID`, 0 `CONFLICTED`.
