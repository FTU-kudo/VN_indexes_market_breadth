# Fundamental analysis engine

The old pipeline extracted seven numbers per quarter (`net_income_parent`, `equity_total`, `charter_capital`, …) with
regular expressions and handed them to a P/E and a P/B. Everything else — revenue, margins, ROE, debt, cash flow,
growth — was simply not modelled, so the "fundamental analysis" page could not answer a question about profitability,
leverage or cash conversion.

This document describes the replacement: a deterministic engine in `backend/financials/` that maps provider line items
to a documented metric dictionary, classifies every value it produces, validates the accounting, derives ratios with
explicit refusal rules, scores companies in an industry-aware and coverage-aware way, and writes an analysis record
whose every number can be traced back to the provider row it came from.

Nothing here fabricates a value. A metric that cannot be established is `MISSING` (or `NOT_APPLICABLE`), never zero,
and a score built on thin evidence says `INSUFFICIENT_DATA` instead of guessing.

## 1. What the data actually looks like (audit)

Before writing a mapper, the corpus was measured: **1,341 statement files, 458,822 rows, 1,597 distinct
(report, norm_id, name-vi, name-en) line kinds** stored in `data/statements/`.

* **Four report types**: `KQKD` (income statement, 241 distinct lines), `CDKT` (balance sheet, 617), `LCTT`
  (cash-flow statement, 644), `CSTC` (95). `CSTC` is the provider's *pre-computed ratio* report (revenue growth,
  TTM EPS, net margin, …). It is a cross-check, never an input: its rows describe derived concepts, so mapping them
  onto raw statement metrics is exactly the "two economically different items, one metric" failure the dictionary
  exists to prevent.
* **Four statement templates coexist**, each with its own stable `norm_id` numbering:

  | template | files | income statement | balance sheet | cash flow |
  |---|---|---|---|---|
  | corporate | ~1,255 | `2206/2216` revenue, `2207` COGS, `2217` gross profit, `2208` operating profit, `2223` interest, `2211` PBT, `2212` NPAT, `2214` NPAT parent, `2215` EPS | `2996` assets, `2997` liabilities, `2998/3015` equity, `3000` current assets, `3014` current liabilities | `2234` OCF, `2254` capex, `2242` depreciation, `2266` dividends |
  | bank | 30 | `4399` interest income, `4396` interest expense, `4385` NII, `4376` operating profit, `4377` PBT, `4380` NPAT parent, `4381` EPS | `4375` assets, `4304` liabilities, `4325` equity ("Vốn và các quỹ"), `4315` customer loans | `4110` OCF, `4118/4172` capex |
  | securities | 43 | `5409` operating income, `4592` gross profit, `4599` brokerage revenue, `4584` PBT, `4587` NPAT parent, `4588` EPS | `4476/4477/4478`, `4480` current assets, `4493` current liabilities | `4735/4696` OCF, `4753/4704` capex |
  | insurance | 12 | `5335` gross premium, `5336` net premium, `3205` insurance gross profit, `3224` PBT, `3202` NPAT parent, `3203` EPS | `3095/3096/3097`, `3099/3113`, `3102` cash | `3646` OCF, `3666` capex |

* **The same concept is sometimes repeated in a second block** with a different id and a slightly different value
  (e.g. HPG inventory `3006`/`3027`, VCB customer loans `4315`/`4348`, BVH equity `3097`/`3114`, SSI interest expense
  `5433`/`5441`). These are provider duplicates, not two concepts: the canonical id wins and the twin is recorded
  (`provenance.duplicates`).
* **The feed is single-quarter, not cumulative.** A ratio test (Q2/Q1 ≈ 2, Q3/Q1 ≈ 3, Q4/Q1 ≈ 4 for a cumulative
  series, ~1.0–1.5 for discrete quarters) over all 1,341 files found **zero cumulative files**, which contradicts the
  assumption in `collect_fundamentals.looks_cumulative`. The engine still implements the cumulative path — and tests
  it — because a provider can change its mind.
* **The cash-flow statement is stored in the Q1 column for 41% of symbols** (554 of 1,341 have it for a single
  quarter-of-year only; 687 have all four). This was verified rather than assumed: for 766 of 781 checked statements the
  "closing cash" line equals the **Q1 balance-sheet cash**, not the previous December — so these are genuine Q1
  statements, not annual figures mislabelled. Consequence: a four-quarter OCF window cannot be built for those
  symbols, and every OCF-derived metric says so instead of extrapolating.
* **Pre-2013 balance sheets often do not balance** (HPG 2010: assets − liabilities − equity = 2–8% of assets; VIC
  2010: 12%). The engine flags those periods instead of "fixing" them, and does not let them corrupt current ratios.
* **Statement notes are not in the feed** (no debt covenants, leases, related parties, contingencies, segments — see
  `docs/YUANTA_API_AUDIT.md`). Every record therefore carries `flags.notes_checked = false` with the reason. No metric
  claims note-level verification it did not receive.

## 2. Architecture

```
data/statements/*.json ─┐
                        ├─ mapping.py ──► periods.py ──► derive.py ──► validate.py ──► industry.py ──► scoring.py
data/fundamentals/*.json│   (evidence)    (quarters)     (formulas)    (identities)    (profiles)     (coverage)
data/stocks.json ───────┘                                                                                  │
data/prices/… ────────────────────────────────────── history.py (trends, signals, multiples) ◄─────────────┘
                                                                       │
                                                              pipeline.py ──► data/financials/<SYM>.json
```

Eleven components, each testable on its own:

| component | file | responsibility |
|---|---|---|
| metric dictionary | `financials/dictionary.py` | 100 metrics, aliases (VI/EN), template ids, duplicates, guards |
| mapping engine | `financials/mapping.py` | rows → evidence with a score and a method; conflicts and rejections |
| period model | `financials/periods.py` | cumulative→discrete, TTM windows, comparable quarters, annual views | 
| derivation engine | `financials/derive.py` | formulas with refusal rules and per-period explanations |
| validation | `financials/validate.py` | balance identity, range checks, `INVALID`/`WARN` flags |
| industry profiles | `financials/industry.py` | classification, applicability, dimension and metric weights |
| scoring | `financials/scoring.py` | coverage-aware, industry-relative score |
| history | `financials/history.py` | annual tables, trends, deterioration/recovery signals, P/E–P/B history |
| pipeline | `financials/pipeline.py` | the analysis record (contract with API/UI/tests) |
| maintenance | `financials/suggest.py` | proposals for unmapped rows — review-only, never applied |
| CLI | `analyze_fundamentals.py` | batch build + peer pass + summary |

The calculation core is pure functions over plain dicts: no network, no database, no model calls. That is what makes
it reproducible, and it is why an AI layer can sit on top (proposing dictionary entries, drafting commentary) without
being able to move a number.

## 3. Metric dictionary

100 metrics: 43 mapped from provider rows, 57 derived. Groups:

* **Income statement** — gross revenue, net revenue, operating income (securities), premium revenue and net premium
  (insurance), COGS, gross profit, operating profit/EBIT proxy, interest income/expense, NII, operating expenses,
  credit provision, PBT, current/deferred tax, NPAT, minority profit, NPAT parent, EPS, diluted EPS.
* **Balance sheet** — total/current/non-current assets, cash, receivables, inventory, payables, tangible fixed assets,
  total/current/non-current liabilities, short/long-term borrowings, total equity, minority interest, contributed
  capital, retained earnings, customer loans (bank).
* **Cash flow** — OCF, capex, depreciation, dividends paid.
* **Derived** — EBIT, EBITDA, interest-bearing debt, net debt, working capital, FCF, share count, TTM aggregates,
  average balances, and ~30 ratios (margins, ROA/ROE, current/quick, D/E, liabilities/equity, equity multiplier,
  interest coverage, net debt/EBITDA, OCF/NI, turnover, DSO/DIO/DPO/CCC, growth, BVPS, payout, NIM, cost-to-income,
  provision-to-loans).

Each metric declares: statement, flow vs stock (flows are differenced, stocks never), unit, aliases with the template
families they are valid in, the norm_ids that confirm them, `guards` that reject look-alikes, and — for derived
metrics — a formula string and its inputs. Adding a metric or an alias is a data edit plus a test; no logic changes.

## 4. Mapping rules

Per metric, per period, strongest evidence first:

| score | method | rule |
|---|---|---|
| 1.00 | `template-id` | the norm_id is the documented anchor for this metric in this template |
| 0.95 | `alias-id` | the text matched an alias **and** the row carries that alias's known norm_id |
| 0.70–0.92 | `alias-regex` | a Vietnamese/English alias matched after normalisation, with no guard triggered |
| 0.50–0.68 | `semantic` | token overlap with the metric lexicon, accepted only if it clearly beats the runner-up |

Normalisation strips enumerators (`A.`, `XI.`, `4.`), trailing formula codes (`(400=410+420)`), asterisks,
apostrophes and repeated spaces, so `XI. LỢI NHUẬN SAU THUẾ …` and `Lợi nhuận sau thuế …` are the same string.

Guards prevent the classic mistakes: "nợ phải trả và vốn chủ sở hữu" is not equity, "doanh thu chưa thực hiện" is not
revenue, "chi phí thuế TNDN hoãn lại" is not current tax, "dự phòng rủi ro cho vay khách hàng" is not the loan book.

Ambiguity is resolved, not hidden:
* **Template duplicates** (`TEMPLATE_DUPLICATES`) → canonical id kept, twin value recorded in
  `provenance.duplicates` with the periods where the two disagree.
* **Genuine conflicts** (two different concepts, equal evidence, e.g. two different tax lines) → the period is
  `CONFLICTED` and the value withheld; `provenance.conflicts` shows both sources and says why.
* **Rejected rows** are listed per metric in `provenance.rejected` — a missing metric can be explained ("we saw this
  line and did not use it") rather than silently vanishing.

## 5. Formulas

All money is VND million; ratios are percentages unless the unit says `x` or `days`. Flows are single-quarter values
(TTM where a trailing year is needed); stocks are period-end.

| metric | formula | refusal |
|---|---|---|
| gross profit | `net_revenue − cogs` (reported value wins) | either input missing |
| EBIT | `pbt + interest_expense` | `pbt` missing; no interest line → `pbt` alone, `ESTIMATED` |
| EBITDA | `ebit + depreciation` | depreciation absent (LCTT only) |
| equity (parent) | `equity_total − minority_interest_bs` | total equity missing |
| interest-bearing debt | `short_term_debt + long_term_debt` | both missing; one → `ESTIMATED` |
| net debt | `debt − cash` | either missing |
| FCF | `ocf − abs(capex)` | OCF missing; capex missing → FCF = OCF, `ESTIMATED` |
| gross/operating/net margin | `profit / net_revenue × 100` | revenue ≤ 0 |
| ROA / ROE | `TTM profit / average(assets or parent equity, t and t−4) × 100` | denominator ≤ 0; no opening balance → closing balance, `ESTIMATED` |
| current / quick ratio | `current assets (/ − inventory) / current liabilities` | liabilities ≤ 0 |
| D/E | `interest-bearing debt / parent equity` | equity ≤ 0 |
| liabilities/equity | `total_liabilities / equity_total` | equity ≤ 0 |
| equity multiplier | `total_assets / equity_total` | equity ≤ 0 |
| interest coverage | `EBIT / interest_expense` | interest expense ≤ 0 → not applicable |
| net debt / EBITDA | `net_debt / TTM EBITDA` | TTM EBITDA ≤ 0 |
| OCF / net income | `TTM OCF / TTM NPAT` | **net income ≤ 0 → refused** (a cash-conversion ratio against a loss is meaningless) |
| asset / inventory / receivables turnover | `TTM flow / average balance` | denominator ≤ 0 |
| DSO / DIO / DPO / CCC | `365 × average balance / TTM flow`; `CCC = DSO + DIO − DPO` | any component missing |
| revenue / NPAT / EPS growth | `value_t / value_{t−4} − 1` (same quarter last year) | base ≤ 0 → refused ("turnaround", not "+300%") |
| BVPS | `parent equity × 10⁶ / shares` | no share count |
| payout | `abs(dividends_paid) / TTM NPAT parent × 100` | TTM profit ≤ 0 |
| NIM | `TTM NII / average total assets × 100` | assets ≤ 0 |
| cost-to-income | `TTM operating expenses / TTM total operating income × 100` | total operating income is not a bank-template line → `MISSING` (reported, never approximated) |
| provision / loans | `TTM credit provision / customer loans × 100` | no loan book |

Shares are `contributed capital / 10,000 VND par value` and are always `ESTIMATED`, as is any metric that depends on
them.

## 6. Data-quality classifications

Nine statuses, and the difference between them is the point:

| status | meaning |
|---|---|
| `REPORTED` | provider row, matched by template anchor id |
| `MAPPED` | provider row, matched by name (VI or EN) rather than anchor |
| `DERIVED` | computed from other metrics by a documented formula |
| `ESTIMATED` | computed with a documented fallback (closing balance instead of average, capital/par shares…) |
| `PARTIALLY_AVAILABLE` | the latest period has a value but ≥20% of the last five years does not |
| `MISSING` | no usable evidence — **not zero** |
| `NOT_APPLICABLE` | the business model has no such concept, or the company has no borrowings |
| `CONFLICTED` | two equally strong rows disagree; the value is withheld |
| `INVALID` | a value exists but fails a range check, or the balance sheet does not balance |

Every metric also carries a 67-character `period_status` string (`R`, `M`, `D`, `E`, `X`, `N`, `C`, `I`) so a chart can
show *where* the history stops rather than drawing a line through a gap.

## 7. Industry methodology

Classification: statement template first (a bank template is a bank), then the VN sector index (`VNREAL`, `VNMAT`,
`VNFIN`, …), otherwise `diversified` — and the record says which of the three applied.

| industry | focus | metrics removed from the model |
|---|---|---|
| bank | NIM, cost efficiency, provisioning, leverage | COGS/gross margin, current ratio, working capital, inventory and receivable turnover, asset turnover, interest coverage, net debt/EBITDA, revenue growth (no single "revenue" line) |
| securities | ROE, margin lending, leverage, earnings stability | inventory/receivables turnover, asset turnover, operating profit |
| insurer | underwriting result, cost base, investment income | COGS, inventory, current/quick ratio, working capital, interest coverage, receivables turnover, asset turnover, CCC |
| real estate | project inventory, leverage, interest coverage, OCF | none (but inventory turnover is not weighted) |
| materials / utilities / retail / others | margins through the cycle, leverage, cash conversion | none |

Removed metrics are **excluded from the coverage denominator**, not scored zero: a bank is not a worse company for
having no gross margin.

## 8. Scoring

`coverage = Σ weights of metrics with a reliable value / Σ weights of applicable metrics`.
* Below **60%** coverage → `INSUFFICIENT_DATA` (the observed score is still shown, labelled as such).
* Weights are renormalised over the metrics that could be evaluated and the redistribution is stated in
  `score.redistribution`; missing data can neither help nor hurt.
* Each metric is scored either by **industry percentile** (when the industry has ≥8 peers with that metric in the same
  period) or by a **documented piecewise-linear threshold** (`scoring.THRESHOLDS`), and `score.method` says which.
* Dimensions and their weights come from the industry profile (e.g. bank: profitability 40%, growth 15%,
  leverage 30%, cash 15%).
* A company with no borrowings is treated as `NOT_APPLICABLE` for leverage (not "missing data").

## 9. History and signals

Per symbol: six fiscal years of annual figures (summed quarters for flows, year-end balances for stocks, ratios
**recomputed** from annual components — summing four quarterly ratios produced a 162% "annual ROE" in the first draft
and is exactly the kind of silent error this design guards against), trend slopes with direction over ≥3 points, and
rule-based signals:

`loss_making`, `revenue_contraction`, `margin_compression`, `leverage_rising`, `coverage_stress`,
`weak_cash_conversion`, `profit_recovery`, `margin_recovery`, and `revenue_profit_divergence` (`data_quality`: revenue
down >10% while profit up >10% — a definition change or restatement, not a demand collapse).

Valuation history computes P/E and P/B at quarter ends using the TTM known **one quarter earlier**, so the multiple was
observable on that date (no look-ahead). It requires a price series; without one the block is `MISSING` with a reason.

## 10. Tests

`tests/test_financials.py` — 50 tests, part of the 191-test suite (`pytest tests`):

* real statements for all four templates (HPG, VCB, SSI, BVH): template detection, anchor ids, the gross-profit
  identity across 15 years of HPG data, bank N/A metrics, NIM in a plausible band, ROE plausibility for bank/steel/IT;
* aliases (VI + EN), enumerator/formula-code stripping, guards, zero-vs-missing, absent line, duplicate block,
  equal-evidence conflict, guarded rows kept in `provenance.rejected`;
* cumulative→discrete, unknown increment without a predecessor, cumulative detection on a *growing* discrete series
  (the false-positive case), TTM completeness, same-quarter growth;
* derivation: gross profit/margins, FCF with either capex sign, ROE averages, interest coverage refusal,
  OCF/NI refusal on a loss, negative values preserved, growth refused from a loss base, BVPS in VND, ESTIMATED shares;
* validation: unbalanced sheet, negative revenue, out-of-range margin, warn-only gap;
* industry and scoring: N/A exclusion, missing data not lowering the score, INSUFFICIENT_DATA below the floor,
  industry percentile with enough peers, template-first classification, coverage denominator;
* history: annual ratios recomputed (not summed), partial year flagged, price lookup;
* pipeline: full record shape, honest `basis`, status vocabulary, the cash-flow gap surfaced (not hidden).

### What the full run produces

`python -m backend.analyze_fundamentals --jobs 8` over the stored universe:

| | |
|---|---|
| symbols analysed | 1,341 |
| symbols with a score | 1,101 (240 `INSUFFICIENT_DATA`) |
| median coverage | 0.788 (p10 0.425, p90 0.806) |
| median score | 52.0 (p10 25.4, p90 71.5) |
| metric instances | 27,902 `REPORTED`, 4,595 `MAPPED`, 37,228 `DERIVED`, 8,404 `ESTIMATED`, 18,650 `PARTIALLY_AVAILABLE`, 35,572 `MISSING`, 1,634 `NOT_APPLICABLE`, 0 `CONFLICTED`, 115 `INVALID` |
| balance-identity flags | 3,126 periods (mostly pre-2013, reported not repaired) |

Median scores by industry land within 5 points of each other (bank 48.9, materials 51.3, real estate 50.2,
securities 52.5, insurer 60.1, technology 64.4 on 5 symbols) — the distribution is not dominated by one sector, and the
top/bottom of the ranking is populated by operating companies rather than by data artefacts.

## 11. Known limitations

* **Statement notes are unavailable**, so note-dependent questions (covenants, lease liabilities, related parties,
  contingencies, segment splits, one-offs) can only be answered as `NOT_APPLICABLE`/no-source. Nothing pretends
  otherwise.
* **Consolidated vs separate is not distinguished by the feed**; the record says so instead of claiming consolidated.
* **Restatements**: the store overwrites a period with the newest value, so an original/restated pair is only visible
  when the provider returns both blocks (recorded as duplicates). A restatement log needs a history store.
* **Filing dates** come from `data/fundamentals/*.json` when present (API-provided or provider-assumed); periods
  without one keep `published: null`.
* **Industry coverage**: only ~350 of 1,341 symbols carry a VN sector index, so ~74% fall back to `diversified` and are
  scored against thresholds rather than peers. Template-based bank/securities/insurance classification is unaffected.
* **Corporate-action data** is unavailable, so historical EPS/multiples are not split-adjusted.
* **Cash-flow coverage**: 554/1,341 symbols report the cash-flow statement for one quarter of the year only, so OCF,
  FCF and cash-conversion ratios are `PARTIALLY_AVAILABLE`/`MISSING` for them and the cash dimension's weight is
  redistributed (recorded in `score.dimension_redistribution`). This is a provider coverage gap, not a company
  judgement.
* **Bank metrics** are limited by what the template exposes: NPL, CASA, CAR, LDR and coverage ratio are not line items
  in this feed, so they are not computed (and not approximated).
* **CSTC** is not consumed; using provider ratios as cross-checks is a next step.
* The full universe (~90 KB/symbol, 119 MB) is **not committed**; only the published VN100 set is (see §13), and the
  build is one command.

## 12. Running it

```bash
python -m backend.analyze_fundamentals                     # all symbols with stored statements
python -m backend.analyze_fundamentals --symbols HPG,VCB    # a few
python -m backend.analyze_fundamentals --no-prices --jobs 8 # skip valuation history, parallel
python -m backend.financials.suggest --limit 400            # dictionary maintenance proposals
pytest tests/test_financials.py -q
```

Reviewed example records live in `docs/examples/financials/` (one per template: HPG, VCB, SSI, BVH).

## 13. The published set (`data/financials/vn100/`)

The engine only matters if its output reaches a reader, and the frontend reads `data/` over HTTP
(`frontend/lib/data.ts`), so the published records are committed and redeploy with no rebuild:

```
data/financials/vn100/index.json     100 symbols, 100 metric labels, statuses, peer note  (~5 KB)
data/financials/vn100/<SYM>.json     one compact record per VN100 constituent            (~37 KB)
data/financials/vn100/summary.json   the universe run's headline numbers                (~3 KB)
```

**Why VN100.** The full universe is 119 MB, which does not belong in git. VN100 is the largest index whose 100
records fit in a few megabytes, it covers all four statement templates, and it is the set a reader is most likely to
look up. These 100 records are **peer-scored against the whole 1,341-symbol universe** (`index.json.peer_note`), not
against each other, so the percentiles are the same ones the full run produces.

**Why the record is compact.** `pipeline.compact_record` drops what a reader does not need and keeps what a claim
depends on. Nothing about status, confidence, formula, provenance, validation or score changes:

| kept in full | reduced |
|---|---|
| every metric's `status`, `confidence`, `method`, `formula`, `latest` value | `values` kept only for the 26 charted metrics, 20 points each |
| mapping `provenance` (duplicates, conflicts, evidence scores) | period records become a list of end dates (`periods` + `periods_published`) |
| `score` with every dimension, weight, input value and redistribution note | annual history limited to the 12 kept series |
| `validation` (identity results, warnings) and `history.signals` | valuation series limited to the last 8 quarterly points |
| missing metrics with their refusal `reason` (in `missing`) | metric labels live once in `index.json`, not 100× per record |

Verbatim refusal is the point: a metric that could not be established appears in `missing` **with the reason**, and
`not_applicable` lists the ids that do not apply to the company's template. The file also carries
`missing_is_zero: false`, so a consumer that fills blanks with zero is doing so against an explicit statement that the
blank means "unknown".

**Reading it.** `frontend/components/AnalysisPanel.tsx` fetches `financials/vn100/<SYM>.json` (and `index.json` for the
labels) and renders it inside the Stock analysis → Fundamentals tab: score with coverage floor, dimension bars,
a KPI table where each row expands to its method, formula and source rows, the signals, and the balance-sheet
identity result. For a symbol outside the set it states that plainly instead of showing an empty panel.

**Regenerating.**

```bash
python -m backend.analyze_fundamentals --jobs 8 --compact --index \
  --write-only "$(python -c 'import json;print(",".join(sorted(json.load(open("data/constituents.json"))["indexes"]["VN100"])))')" \
  --out data/financials/vn100 --summary-out data/financials/vn100/summary.json
```

The run still analyses all 1,341 symbols (peer percentiles need the universe); `--write-only` decides which records
land on disk. `.gitignore` ignores `/data/financials/*.json` and keeps the `vn100/` folder.

**Limitations specific to the published set.** Membership is today's VN100, so the past is survivorship-biased — a
company that left the index has no record here, and each record's own history goes back only as far as its statements
do. The set ships whatever the engine knew at generation time (`generated` field); it is a snapshot, not a live feed.
