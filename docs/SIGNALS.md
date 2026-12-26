# Signal Analysis — method statement

Written before the code, as required (Phase 1). It describes exactly what the Signal Analysis tab computes, in the
order the engine computes it, so that any number in the UI can be traced back to a rule below. Every threshold named
here is a constant in `backend/config.py` and is written into `data/signals/snapshot.json → method`, so the page can
never drift from the method that produced it.

**This is a description of the market, not advice and not a prediction.** The signals rank *relative* attractiveness
inside the Vietnamese equity universe on one date. They say nothing about the market going up. A "bearish" class means
*avoid or reduce* — there is no retail short selling in Vietnam, so the wording is deliberately not "sell".

Method `1.1.0` added explicit liquidity: ADV20 in value *and* shares, four bands, an Opportunities gate, a low-band
confidence penalty, a false-breakout damping of the volume factors and two new warnings (`LOW_LIQUIDITY`, `EXIT_RISK`).

Method `1.2.0` adds the **hard liquidity gate**: five tiers cut from the 20-session *median* traded value, a cap that
stops thin names carrying a bullish label (L5 / illiquid band / halted / floor-locked → Neutral, L4 → at most Bullish),
`class_before_gate` and `gate_reason` on every row, exit and cost fields (`days_to_exit`, `cost_bps`, `net_score`), a
market liquidity regime, seven new warning codes and an append-only daily snapshot in `data/liquidity/daily/`.
`docs/LIQUIDITY.md` is the reference for all of it; `docs/LIQUIDITY_SCAN.md` has the measured distribution the
thresholds were frozen against.

Status of the method on 2020→today data is stated on the page itself (`validated` or
**`Experimental – not validated`**), taken from `data/signals/validation.json`. If the file is missing or the metrics do
not clear the bar in §9.4 the page says experimental. It does not fall back to "trust me".

---

## 1. Universe and what gets scored

1,516 symbols from `data/stocks.json` (`SymbolType = ST`, HOSE 412 / HNX 299 / UPCOM 805). Two things are decided
before any factor is computed:

| Gate | Rule | Config |
|---|---|---|
| **Tradable history** | ≥ 60 sessions of bars in the window, otherwise no signal at all (`insufficient_history`) | `SIGNAL_MIN_BARS_TECHNICAL` |
| **Full score** | ≥ 120 sessions, otherwise technical families only — the value/quality family is marked unavailable, never filled with a default | `SIGNAL_MIN_BARS_FULL` |
| **HALTED** | no bar in the last 5 sessions → critical warning, class capped at Neutral, shown as `HALTED` | `SIGNAL_HALTED_SESSIONS` |
| **ILLIQUID** | ADV20 value < 1.0 bn VND (or ≥ 4 dead sessions in 20) → warning; class still shown | `SIGNAL_MIN_ADV_VND` |
| **Untradeable** | ADV20 < 0.1 bn VND (owner decision Q1) → class capped at Neutral, warning | `SIGNAL_UNTRADEABLE_ADV_VND` |
| **Opportunity gate** | top-25 Opportunities require ADV20 ≥ 1.0 bn VND **and** ≥ 50k shares **and** < 2 zero-volume sessions in 20 (method 1.1.0) | `SIGNAL_OPP_*` |
| **Excluded rows** | the stock keeps a row with `excluded_reason` and a null score; it is not silently dropped | — |

Trading-status (`SymbolAdminStatusCode`) is **not collected** — a collection change needs owner approval (Phase 0,
Q2). The `TRADING_STATUS` warning code exists and stays unevaluated; the page says so. Halt detection therefore rests
only on missing bars.

The price window is the last **1,560 sessions** (≈ 5.5 years; long enough for a 252-session high, a 12-1 momentum and
a 5-year own-history valuation percentile). Fundamentals are joined **as-of the filing date**, not the period end, and
a filing older than 400 days stops contributing (`MAX_FILING_AGE_DAYS`).

---

## 2. Factor library

33 factors in 6 families. Each factor has a `direction` (+1: higher is better, −1: lower is better) and an in-family
weight. Family memberships and weights are **frozen before evaluation** (no tuning on the evaluation period); they are
theory-based, not fitted.

### 2.1 Trend — weight 0.25

| Factor | w | dir | Definition |
|---|---|---|---|
| `close_vs_sma50` | 0.10 | +1 | close − SMA50, in ATR(14) units |
| `close_vs_sma200` | 0.25 | +1 | close − SMA200, in ATR(14) units |
| `sma50_vs_sma200` | 0.15 | +1 | SMA50 / SMA200 − 1 |
| `sma200_slope20` | 0.15 | +1 | SMA200 today / SMA200 20 sessions ago − 1 |
| `adx_trend` | 0.10 | +1 | ADX(14) signed by the dominant DI; undefined when ADX ≤ 20 |
| `dist_252_high` | 0.10 | +1 | close / max(close, 252) − 1 (≤ 0; nearer zero is stronger) |
| `supertrend` | 0.075 | +1 | +1 when Supertrend(10, 3) is bullish, −1 otherwise |
| `psar` | 0.075 | +1 | +1 when Parabolic SAR is below the close |

### 2.2 Momentum — weight 0.25

| Factor | w | dir | Definition |
|---|---|---|---|
| `mom_12_1` | 0.35 | +1 | close 21 sessions ago / close 273 sessions ago − 1 (skips the last month: short-term reversal) |
| `mom_6m` | 0.30 | +1 | close / close 126 sessions ago − 1 |
| `mom_3m` | 0.20 | +1 | close / close 63 sessions ago − 1 |
| `mom_6m_voladj` | 0.15 | +1 | 6-month return / annualised 60-day volatility |

### 2.3 Relative strength — weight 0.15

| Factor | w | dir | Definition |
|---|---|---|---|
| `rs_20` | 0.25 | +1 | stock 20-session return − VNINDEX 20-session return (pp) |
| `rs_50` | 0.30 | +1 | same over 50 sessions |
| `rs_100` | 0.25 | +1 | same over 100 sessions |
| `rs_sector_60` | 0.20 | +1 | stock 63-session return − its **sector index** 63-session return; undefined without a real sector |

### 2.4 Money flow — weight 0.10

| Factor | w | dir | Definition |
|---|---|---|---|
| `obv_slope20` | 0.30 | +1 | (OBV − OBV 20 sessions ago) / volume traded in those 20 sessions |
| `mfi_14` | 0.25 | +1 | MFI(14): volume-weighted RSI of the typical price |
| `ad_slope20` | 0.25 | +1 | (A/D line − A/D 20 sessions ago) / 20-session volume |
| `volume_pressure` | 0.20 | +1 | Σ volume × sign(daily return) over 20 sessions / total volume |

### 2.5 Value and quality — weight 0.15 (entity-type specific)

Point-in-time: TTM figures come from statements as published on or before the date. Market cap = adjusted close ×
assumed share count (§10), so P/E and P/B before 2020 are **indicative**, not exact.

| Factor | w (other) | dir | Definition |
|---|---|---|---|
| `earnings_yield` | 0.15 | +1 | TTM net profit / market cap (= 1 / P/E); non-financials only |
| `pb_inv` | 0.15 | +1 | parent equity / market cap (= 1 / P/B) |
| `roe_ttm` | 0.20 | +1 | TTM net profit / latest parent equity |
| `ni_growth_yoy` | 0.20 | +1 | TTM net profit / TTM net profit four quarters earlier − 1; undefined when the base is ≤ 0 |
| `margin_trend` | 0.10 | +1 | TTM net margin − TTM net margin four quarters earlier (pp); non-financials only |
| `leverage_inv` | 0.10 | +1 | parent equity / total liabilities; non-financials only (≥ 12 % equity) |
| `pe_own_pct` | 0.05 | −1 | percentile of today's P/E inside the stock's own last 1,260 sessions |
| `pb_own_pct` | 0.05 | −1 | same for P/B |

**Entity types** (`detect_entity_type`, from statement line labels, with an optional
`data/reference/entity_types.csv` override): `bank` (28), `securities` (43), `insurance` (11), `other` (1,434) on
2026-12-10. A bank is never scored on `earnings_yield`, `margin_trend` or `leverage_inv`, because those line items do
not mean the same thing for a bank. Financials use this sub-weights instead:

| Entity | Sub-weights |
|---|---|
| `bank` | `pb_inv` 0.30, `roe_ttm` 0.35, `ni_growth_yoy` 0.20, `pb_own_pct` 0.15 |
| `securities` | `pb_inv` 0.35, `roe_ttm` 0.25, `ni_growth_yoy` 0.25, `pb_own_pct` 0.15 |
| `insurance` | `pb_inv` 0.35, `roe_ttm` 0.30, `ni_growth_yoy` 0.20, `pb_own_pct` 0.15 |

Detection needs at least two matching labels in the statement set (one label is treated as noise) and falls back to
`other`.

### 2.6 Risk — weight 0.10

| Factor | w | dir | Definition |
|---|---|---|---|
| `hv_ratio_inv` | 0.25 | −1 | HV20 / HV60 (annualised); > 1 means volatility is expanding |
| `atr_pct_inv` | 0.25 | −1 | ATR(14) / close |
| `max_dd_inv` | 0.20 | +1 | deepest close-to-close drawdown inside the last 252 sessions (negative %) |
| `beta_inv` | 0.15 | −1 | 252-session beta of daily returns against VNINDEX |
| `downside_dev_inv` | 0.15 | −1 | annualised standard deviation of negative daily returns |

---

## 3. From raw value to 0–100 score

1. **Winsorise** each date's cross-section at its 1st/99th percentile (`winsorize_rows`) — one 300 % momentum outlier
   cannot own the top of the table.
2. **Percentile rank** inside the *eligible* universe on that date: `pct_rank_rows` → 0–100, NaN stays NaN. Ranks are
   used instead of z-scores so a fat tail cannot dominate; the direction flag flips the rank (`100 − pct`).
3. **Sector-relative ranks** where the factor is marked `SECTOR_RELATIVE` (`rs_sector_60`, `earnings_yield`, `pb_inv`,
   `roe_ttm`, `margin_trend`, `pe_own_pct`, `pb_own_pct`, `leverage_inv`): a bank's P/B is compared with banks. This is
   only done when the sector has ≥ 8 eligible members (`SIGNAL_SECTOR_MIN_MEMBERS`, owner decision Q3);
   `Unclassified` is **never** a sector, so its members are ranked market-wide instead.
4. **Family score** = weighted mean of available factor percentiles, with the in-family weights renormalised over the
   factors that are not NaN. No factor is ever imputed with 0 or 50 — a missing input makes the factor missing.
5. **Family availability**: a family counts only if ≥ 60 % of its weight is available (`SIGNAL_FAMILY_MIN_AVAILABLE`).
   Example: a stock with no P/E and no P/B loses 30 % of the value/quality weight (0.15 × 0.30) so value/quality is
   still available via ROE and growth; a stock with no filings at all drops the family and its 0.15.
6. **Composite** = Σ family score × family weight / Σ available weight (weights renormalised). If less than 60 % of
   total weight is available the score is null and the row says `insufficient_data`.

| Family | Weight |
|---|---|
| Trend | 0.25 |
| Momentum | 0.25 |
| Relative strength | 0.15 |
| Money flow | 0.10 |
| Value / quality | 0.15 |
| Risk | 0.10 |

The same weighted mean with the *same* weights is used for every date in the backtest, and for every date in
`score_history.json`.

---

## 4. Classes, hysteresis, caps

| Class | Score | Meaning in the UI |
|---|---|---|
| `strong_bullish` | ≥ 75 | Strong bullish setup |
| `bullish` | 60–75 | Bullish setup |
| `neutral` | 40–60 | Neutral |
| `bearish` | 25–40 | Bearish setup |
| `avoid` | < 25 | Avoid |

- **Hysteresis** (`apply_hysteresis`): once classified, a stock only moves when the new raw class is separated by
  ≥ 5 score points from the boundary, **or** the new raw class has held for 2 consecutive sessions. This kills the
  one-tick flip-flops that make a daily list useless. `days_in_signal` counts the sessions in the current class.
- **Caps** (`apply_caps`): a stock with a *critical* warning (HALTED, FLOOR_HITS, NEGATIVE_EQUITY, TRADING_STATUS) is
  capped at Neutral, and so is an untradeable stock. The cap never *lifts* a class, and the row records why
  (`signal_cap`).
- **Regime downgrade** (`downgrade_for_regime`): in a `risk-off` regime every bullish class moves down one level.
- A class is never described as "buy" or "sell".

## 4b. Liquidity (method 1.1.0, extended in 1.2.0)

ADV20 is a **simple** 20-session average of traded value (close × 1,000 × volume) and of share volume, plus a count of
volume-less sessions; it replaced the 20-session median in method 1.1.0 so that the Screener column, the Opportunity
gate and the warnings all read one number. Bands (`institutional` / `tradeable` / `low` / `illiquid`) and every rule
that consumes them — gate, confidence penalty, false-breakout damping of the volume factors — are specified in
`docs/LIQUIDITY.md` and written into `method.liquidity` on each run.

Method 1.2.0 layers the tiers and the hard gate on top of that, in this order: hysteresis → regime downgrade →
critical/untradeable cap → **liquidity gate**. The gate caps a class and never lifts one, writes `class_before_gate`
and `gate_reason`, and the Opportunities list additionally requires tier L1–L3. Measured on 2026-12-18 the gate capped
63 classes and took bullish labels from 109 to 48; no L5, illiquid-band or floor-locked name carries a bullish label and
none enters the top list (`tests/test_liquidity.py` asserts both on the live snapshot).

## 5. Confidence (0–100)

Confidence answers "how much of this row is actually measurable", not "how likely is it to go up":

`100 × (0.40 × available family weight + 0.20 × liquidity + 0.25 × family agreement + 0.15 × regime alignment)`

- **liquidity**: liquid 1.0 / illiquid 0.6 / untradeable 0.3 / unknown 0.3.
- **thin-tape penalty (method 1.1.0)**: any name below the `tradeable` band (ADV20 < 3.0 bn VND or < 100k shares,
  including the `illiquid` band) has its confidence multiplied by 0.9 and capped at 80. The penalty hits confidence, never the score — liquidity gates and
  annotates, it does not quietly rewrite the ranking. See `docs/LIQUIDITY.md` §3.4.
- **agreement**: share of the available family weight whose family score sits on the same side of 50 as the composite.
- **regime alignment**: 1.0 when the class agrees with the regime (bullish in risk-on, below-50 in risk-off), else 0.8.

## 6. Setup tags (7)

Setups are descriptive conjunctions computed on the latest bar, independent of the score; a stock can be `bearish`
and show `OVERSOLD_BOUNCE` (that one is explicitly counter-trend).

| Code | Label | Rule |
|---|---|---|
| `BREAKOUT` | Breakout | close > prior 55-session high, volume ≥ 1.5× its 20-session average, ADX above its value 5 sessions ago |
| `PULLBACK_IN_UPTREND` | Pullback in uptrend | SMA50 > SMA200, price within 3 % of SMA20 or SMA50, RSI 40–55, 60-session return ≥ 10 %, MACD histogram improving |
| `TREND_REVERSAL_UP` | Trend reversal up | close crossed above a rising SMA50, Supertrend flipped bullish |
| `OVERSOLD_BOUNCE` | Oversold bounce | RSI < 30 yesterday (or yesterday's close below the lower Bollinger band), up close today on above-average volume |
| `ACCUMULATION` | Accumulation | OBV slope > 0, MFI > 60, 20-session price change within ±3 % |
| `NEW_52W_HIGH` | New 52-week high | close above the highest close of the **previous** 252 sessions (a flat line is not a new high) |
| `RS_LEADER` | Relative-strength leader | 50-session relative-strength percentile ≥ 90 and close > SMA200 |

## 7. Risk warnings (29 codes)

| Group | Codes |
|---|---|
| Trend | `BREAKDOWN_SMA200`, `DEATH_CROSS`, `DRAWDOWN_DEEP` |
| Volatility | `VOL_SPIKE` |
| Price action | `GAP_DOWN`, `FLOOR_HITS`, `LOSING_STREAK` |
| Money flow | `DISTRIBUTION` |
| Liquidity | `ILLIQUID`, `ZERO_VOLUME_DAYS`, `LOW_LIQUIDITY` (below 3.0 bn or 100k shares), `EXIT_RISK` (bearish/avoid below 0.5 bn) |
| Liquidity (1.2.0) | `LIQUIDITY_DRYING_UP`, `VOLUME_CONCENTRATION`, `STALE_PRICE`, `WIDE_SPREAD`, `LIMIT_LOCKED_FLOOR`, `EXIT_DIFFICULT`, `MARKET_LIQUIDITY_DRY` |
| Status | `HALTED`, `TRADING_STATUS` (declared, not evaluated) |
| Earnings | `LOSS_MAKING`, `PROFIT_DECLINE`, `MARGIN_COMPRESSION` |
| Balance sheet | `NEGATIVE_EQUITY`, `HIGH_LEVERAGE` |
| Valuation | `EXTREME_VALUATION` |
| Data | `STALE_FILING`, `DATA_GAP` |

`LOW_LIQUIDITY` and `EXIT_RISK` are shown in the UI as `LOW LIQUIDITY` and `ILLIQUID / EXIT RISK`; `EXIT_RISK` also
puts a name into the Risks list even when it fails the Opportunities gate, because a position that cannot be exited
is a risk rather than an absence.

Severity: `critical` (caps the class), `warning`, `info`. Each rendered warning carries a number where one exists
("Median 20-session traded value is 0 VND", "18 zero-volume sessions in the last 20", "Filing is 214 days old") so the
page never shows an unquantified adjective. The exact thresholds are in §2 of `SIGNALS_SCAN_REPORT.md` and in
`config.py`; the text in the UI is generated from the config value, so it cannot go stale.

Two notes on thresholds, both surfaced rather than silently "fixed":

- the brief's `VOL_SPIKE = 1.8` is unreachable (HV20 sits inside HV60, so the ratio is bounded by
  √(60/20) = 1.73); the config uses **1.4**, documented in §5 of the scan report;
- price limits (HOSE ±7 %, HNX ±10 %, UPCOM ±15 %) are config values to be *verified against current exchange rules*
  — the UI repeats that caveat next to `FLOOR_HITS`.

`DATA_GAP` is not a company problem: it means a rule for that entity type could not be evaluated (no statements, no
equity, stale filing). It is counted separately in the summary so it never inflates the risk story.

## 8. Market regime overlay

`regime = risk-on` when the breadth composite ≥ 50 **and** VNINDEX > its 200-day average; `risk-off` when the
composite < 30 **and** VNINDEX < its SMA200; otherwise `neutral`. The regime is shown in the header, is used in the
confidence alignment term, and downgrades bullish classes by one level in `risk-off`. Regime history (last 120
sessions) is in `summary.json`.

## 9. Validation — walk-forward, honest bar

`backend/signals_backtest.py` (workflow `signals_backtest.yml`) re-runs **the same engine** on every weekly rebalance
date (last session of each ISO week), using only data available on that date, and writes
`data/signals/validation.json`.

1. **Walk-forward blocks.** History is processed in blocks of 60 rebalance dates. Each block gets the same 1,560-session
   warm-up a live run would have, and its factor panels are dropped after ranking, so memory stays flat (this is why
   the run fits in 2 cores / 4 GB).
2. **No look-ahead.** Prices are sliced at the block's last date; filings are joined by `published` date; the score on
   a date cannot see that date's future. `tests/test_signals.py` includes a truncation test that recomputes a date from
   truncated data and asserts the identical score.
3. **Metrics.** Per horizon (1, 5, 20, 60 sessions): mean **Spearman IC** across dates, Newey-West *t* (overlapping
   horizons need it), decile returns d1…d10, d10 − d1 spread, the same spread net of assumed costs (15 bp per side
   brokerage + 10 bp sell tax — assumptions, labelled as such), top-decile turnover, and a top-decile-vs-middle-decile
   hit rate. Results are split **2010–2019** and **2020–today**; the split is fixed (`ERA_SPLIT`).
4. **Pre-registered bar for `status = validated`** — all three, at the 20-session horizon, on 2020→today:
   mean IC > 0, |Newey-West t| > 2, and d10 − d1 **net of costs** > 0. Anything else is
   `Experimental – not validated`, and the page says so in a visible badge.
5. **Warnings** are evaluated the same way: mean 20-session forward return and mean forward maximum drawdown with and
   without each warning, so a warning that does not actually precede weaker returns is visible as such.
6. **Groups**: IC by entity type and by liquidity tier, so a result driven only by untradeable micro-caps is obvious.
7. **Attribution and the product** (added 2026-12-26): the IC of every family and every factor, on all names *and* on
   the tradeable population the site can publish; the published selection itself (tradeable, bullish or better, best 25,
   equal weight) against the equal-weight tradeable universe; and a product bar declared before the window it is judged
   on. §9.5 explains why one composite number was not enough.

### 9.4 Result of the first full run (2010-01-08 → 2026-12-10, 874 weekly dates)

`data/signals/validation.json` is regenerated weekly and is the only source of the badge; the numbers below are a
snapshot of it, kept here so the finding cannot quietly disappear from the repo.

| Horizon | Mean IC 2010–2019 | Mean IC 2020→today | Net d10−d1 spread (all years) |
|---|---|---|---|
| 1 session | −0.011 (t −2.1) | −0.019 (t −3.1) | −0.79 % |
| 5 sessions | −0.013 (t −2.0) | −0.044 (t −6.4) | −1.49 % |
| 20 sessions | +0.001 (t 0.1) | **−0.056 (t −4.7)** | −3.39 % |
| 60 sessions | +0.024 (t 1.1) | −0.051 (t −2.7) | −5.40 % |

**Verdict: `experimental` — the composite fails the pre-registered bar.** The 20-session IC is essentially zero before
2020 and clearly *negative* after it, and the highest-scoring decile underperformed the lowest by 3.0 pp over the next
20 sessions (−3.4 pp after the assumed costs). In other words: in 2020→today, high scores have on average preceded
*weaker* returns, not stronger. What this most likely reflects, in order of plausibility:

1. **Momentum reversal in Vietnamese micro-caps.** 1,074 of the 1,516 symbols are untradeable by the 0.1 bn VND rule and
   they dominate the cross-section. Among the 238 liquid names the same score has a *positive* IC (+0.053, t 3.9); among
   illiquid names +0.030 (t 2.4); among untradeable names −0.049 (t −5.5). The score's sign therefore depends on the
   liquidity tier, and the universe-wide number is negative because the untradeable tail is so large.
2. **Short-horizon mean reversion** after the 2022 drawdown and the 2023–2026 recovery: stocks that had already run hard
   gave back part of it over the following weeks.
3. **Noise.** ICs of ±0.05 are small; the t-statistics are large only because 355 weekly dates with ~1,000 names is a lot
   of correlation.

That is an honest, useful answer, and it is why the tab is labelled **Experimental – not validated** rather than being
tuned until it passes. What it does *not* justify is reversing the score and calling the mirror image "validated": that
would be fitting the evaluation period, which §9.3 forbids.

Warnings, evaluated the same way (20 sessions, all years), behave more sensibly at the tail: `LOSING_STREAK` (7+ down
closes) is followed by −3.4 % versus +1.5 % without it and a deeper maximum drawdown (−14.5 % vs −6.8 %);
`FLOOR_HITS` precedes a −11.6 % maximum drawdown versus −6.8 %; `DISTRIBUTION`, `PROFIT_DECLINE` and `HIGH_LEVERAGE`
also precede weaker returns. `DRAWDOWN_DEEP`, `GAP_DOWN` and `VOL_SPIKE` precede *better* average returns — they are
mean-reversion conditions, not selling signals, and the UI does not pretend otherwise.

### 9.5 What the families do, and what the published list actually earns (2026-12-26)

The §9.4 number is correct and it is also not the product: the site never publishes from the untradeable tail, yet the
universe-wide IC is dominated by it. Every run therefore writes three more measurements from the same panels and the same
dates — `validation.json["attribution"]`, `["portfolio"]`, `["product"]` — and the /method tab renders them.

**Attribution** — Spearman IC of each family's own 0–100 percentile, 2010-01-08 → 2026-12-22, 876 weekly dates.

| Family | Weight | IC 20, tradeable, 2010–19 | IC 20, tradeable, 2020→ | IC 20, **all names**, 2020→ |
|---|---|---|---|---|
| Trend | 0.25 | +0.101 (t 5.5) | +0.002 (t 0.1) | −0.060 (t −5.3) |
| Momentum | 0.25 | +0.091 (t 5.0) | −0.009 (t −0.5) | −0.049 (t −4.0) |
| Relative strength | 0.15 | +0.077 (t 4.5) | −0.004 (t −0.3) | −0.085 (t −7.5) |
| Money flow | 0.10 | +0.020 (t 1.4) | −0.010 (t −0.8) | −0.025 (t −4.3) |
| Quality / value | 0.15 | +0.012 (t 0.8) | **+0.037 (t 3.5)** | **+0.070 (t 8.8)** |
| Risk (low = good) | 0.10 | +0.117 (t 5.2) | **+0.059 (t 2.3)** | +0.031 (t 1.6) |
| **Composite** | 1.00 | +0.104 (t 5.5) | +0.005 (t 0.3) | −0.055 (t −4.6) |

Three findings, none of them comfortable:

1. **The composite's negative 2020+ IC is a property of the untradeable tail.** Among the names the site can publish it
   is +0.040 / +0.057 / +0.080 at 5 / 20 / 60 sessions over all years (t 4.9 / 4.0 / 3.2). The headline number is not
   wrong, it is answering a question nobody can trade.
2. **The price families stopped working after 2019.** Trend, momentum and relative strength carry 65 % of the weight and
   were the strongest families up to 2019 (+0.08 to +0.10); in 2020+ they are indistinguishable from zero among tradeable
   names and *clearly negative* among micro-caps (−0.05 to −0.09, t up to −7.5). The mechanism is the one named in §9.4:
   in the illiquid tail a momentum score is a reversal score, because the run-up it measures is the retail flow it is
   about to give back.
3. **The two lightest families are the only ones with 2020+ evidence.** Quality/value (15 %) and risk (10 %) are positive
   in both populations after 2020 (+0.037 / +0.070 and +0.059 / +0.031 at 20 sessions). The weight is roughly inverted
   relative to the evidence — which is exactly the finding §9.3.4 forbids acting on inside the era that produced it.

**The product** — every week: tradeable names (tier L1–L3 + the Opportunities gate), scored bullish or better, best 25 by
score, equal weight, no sizing; benchmark = the same tradeable names held with no score at all. 741–753 dates.

| Sessions | Basket | Tradeable universe | Excess (t), all years | Excess (t), 2020→ | Hit rate | Net of turnover |
|---|---|---|---|---|---|---|
| 1 | −0.09 % | −0.23 % | **+0.14 % (t 4.4)** | +0.16 % (t 2.7) | 56 % | +0.05 % |
| 5 | +0.43 % | +0.05 % | **+0.38 % (t 5.0)** | **+0.32 % (t 2.4)** | 57 % | +0.29 % |
| 20 | +1.08 % | +0.28 % | +0.80 % (t 3.2) | +0.40 % (t 1.0) | 60 % | +0.71 % |
| 60 | +1.87 % | +0.57 % | +1.30 % (t 1.9) | −0.06 % (t −0.1) | 59 % | +1.21 % |

Turnover is 23.6 % of the basket a week, so the 40 bp round-trip assumption (15 bp per side + 10 bp sell tax) costs about
9.4 bp a week: at the 5-session horizon the edge survives its own costs, at 1 session it barely does. The mirror image —
the *worst* 25 tradeable names — loses to the universe at every horizon (−0.08 % / −0.28 % / −0.77 % / −1.74 %), so the
ranking, not the basket construction, is doing the work.

What this says: **the published list is a one-to-two-week tactical list, not a three-month one.** The edge is
statistically clear at 1 and 5 sessions (in the holdout too), positive but t ≈ 1 at 20 sessions, and gone at 60. The
tracker's 250-session column stays as a long-horizon audit; it is not a claim that the signals work at that distance.

At factor level the same story is sharper (tradeable names, 2020+, 20 sessions): `earnings_yield` +0.061 (t 4.7),
`atr_pct_inv` +0.078 (t 3.3), `downside_dev_inv` +0.054 (t 2.0), `roe_ttm` +0.035 (t 2.1) and `pb_inv` +0.033 (t 2.1) are
positive, while `ad_slope20` −0.035 (t −2.8) and `leverage_inv` −0.032 (t −2.9) are negative and the momentum block sits
between −0.02 and 0 with |t| < 1. Cheap, quiet, profitable names carried the era; crowded accumulation and expansion did
not.

**Would re-weighting have fixed it?** `validation.json["method_comparison"]` recomposes the score from the same family
panels with weights proportional to each family's 2010–2019 tradeable IC(20), floored at zero and rounded to 0.01 — no
optimiser, no horizon grid, no holdout data. That gives trend 0.24, momentum 0.22, relative strength 0.18, flow 0.05,
quality/value 0.03 and risk 0.28 (`config.SIGNAL_CANDIDATE_WEIGHTS`), and the result is judged on 2020+ only. It is
deliberately *not* calibrated on the era it is judged on: that is the mistake §9.3.4 exists to prevent.

| 2020→ holdout | Shipped weights | Calibrated weights |
|---|---|---|
| IC 5, tradeable | +0.009 (t 0.8) | +0.014 (t 1.2) |
| IC 20, tradeable | +0.005 (t 0.3) | +0.014 (t 0.7) |
| IC 60, tradeable | +0.010 (t 0.3) | +0.024 (t 0.7) |
| Basket excess 5 (hit rate) | +0.32 % (t 2.4), 57.2 % | +0.35 % (t 2.6), 60.6 % |
| Basket excess 20 | +0.40 % (t 1.0) | +0.41 % (t 0.9) |

**Verdict: not shipped.** The margin was declared before the run — the candidate had to lift the 2020+ tradeable IC(20)
by at least 0.01 *and* not worsen the 5-session basket. It lifts it by 0.008 with t 0.65, i.e. nothing, and it does so
while almost zeroing quality/value, which is the family with the strongest holdout evidence: the candidate wins partly for
the wrong reason, because it happened to over-weight `risk` — the one family that was already strong before 2020 *and*
after it. The weights therefore stay frozen at 1.2.0, and the honest answer to "should we re-weight?" is: on the evidence
available, re-deriving the weights from the earlier era would not have produced a measurable improvement. A 1.3.0 that
moves weight to quality and risk can only be declared now and judged on 2027+ data (§13, item 8).

**The product bar.** Declared 2026-12-26, before any date it can be judged on: the published selection passes when its
5-session excess over the equal-weight tradeable universe is positive after the assumed turnover cost with a Newey-West
t above 2, on dates from **2027-01-01** onward. Until then `validation.json["product"]["status"]` stays
`declared - not yet judged`, and the in-sample history above is shown next to it as context, never as a pass. Nothing
here changes the class thresholds or the lists today: the measurement is the upgrade, and a weight change now would be a
fit to the very window that produced the numbers.

---

## 10. Assumptions and limitations (repeated in the UI)

- **Survivorship bias**: the data only contains symbols listed *today*. Delisted losers are absent, so every
  validation number is optimistic by an unknown amount. The page says this next to the validation badge.
- **Filing dates are assumed** (period end + a regulatory deadline, `PUBLISH_LAG_DAYS`); the source does not provide a
  publication timestamp. Point-in-time fundamentals are therefore right to within days, sometimes weeks.
- **Share counts are approximated** from contributed capital ÷ 10,000 VND par value and held constant; market cap
  therefore uses today's share count with adjusted prices. Historical P/E and P/B are indicative.
- **Prices are adjusted** for splits and dividends; the adjustment is re-applied retroactively when a new corporate
  action appears, which changes the past. `collect_data.py` re-checks a 15-day overlap for this reason.
- **Sector membership** comes from the current index classification; history uses today's sectors.
- **Breadth input** for the regime is the existing market-breadth composite, whose own caveats (equal weighting,
  current constituents) apply.
- **Costs** (15 bp per side + 10 bp sell tax) are assumptions; slippage is not modelled.
- **Vietnam microstructure**: price limits per exchange (config, verify), no retail short selling (bearish = avoid),
  T+2 settlement and daily limit bands make some signals untradeable in practice.
- **Missing data is never fabricated**: no forward-fill, no zero-imputation; the page shows "–" and a `DATA_GAP` note.

## 11. Outputs

| File | Content | Size guard |
|---|---|---|
| `data/signals/snapshot.json` | one row per symbol: subscores, drivers, warnings, setups, data quality, ADV20 value **and share volume**, dead sessions, liquidity band, plus `method` | ~2.4 MB |
| `data/signals/summary.json` | counts, coverage, warning totals, sector heat, top opportunities/risks, regime history | small |
| `data/signals/changes.json` | new bullish, upgrades, downgrades, new critical warnings vs the previous session | small |
| `data/signals/score_history.json` | 120 sessions of integer scores (−1 = not available) for the sparklines | small |
| `data/signals/validation.json` | §9 metrics, status, limitations | small |
| `data/liquidity/daily/<as_of>.json` | append-only daily liquidity snapshot: tier, median traded value, days to exit, liquidity score, spread, dead and stale sessions, concentration (columnar) | ~75 KB/session |
| `data/tracker/journal/<as_of>.json`, `data/tracker/{picks,outcomes}.json` | **track record** (written by `backend/calculate_tracker.py`, not by this module): the published lists frozen on the day and their forward outcomes — see [TRACKER.md](TRACKER.md) | ~10 KB/session, ~25 KB aggregate |

All of them are written through `store.write_if_changed` (atomic, NaN → null, sorted keys): a re-run with unchanged input
produces byte-identical files and therefore no commit. `as_of` is the only date in the payload; there are no
timestamps, so the output never depends on when the job ran.

## 12. Wiring

`daily_update.yml`: collect → indicators → breadth → valuation → signals → track record → commit. `fundamentals.yml` re-runs signals
after it updates statements, so a new quarter is reflected the same day. Both JSON files are read by three pages: `/signals` (today's list plus a compact verdict card and a track-record counts
card), `/method` (the method statement, the walk-forward check, the attribution, the published-list result, the product bar
and the per-factor IC table) and `/track-record` (the audit trail of the published picks, docs/TRACKER.md). The split exists because one tab had grown to eleven screens; the verdict card on `/signals` carries
the badge and the two headline numbers so the list can never be read without its evidence one click away.

The signals step is **fail-soft**: it is
wrapped so a failure leaves the previous JSON in place and the workflow reports a warning instead of failing the data
run (the site keeps working on yesterday's snapshot).

## 13. Open questions for the owner

Answered in round 10 (tiers L1 ≥50 / L2 10–50 / L3 3–10 / L4 0.5–3 / L5 <0.5 bn, one set of lines for all three boards;
liquid-only default on; the §6.3 daily snapshot approved; §9 deferred). Still open:

1. **Trading costs.** Brokerage 15 bps per side and 10 bps sell tax are the 1.1.0 assumptions; the 1.2.0 impact term
   (`0.1 × daily σ × √participation`) is new and unverified. `net_score` and the drawer are only as good as these
   numbers — please confirm or replace them.
2. **Position size and participation.** 1 bn VND at 10% is the current assumption; it decides `days_to_exit` and
   therefore `EXIT_DIFFICULT` (97 names today).
3. **`FORCED_SELLING_RISK` (§9 of the brief).** Designed, deliberately not shipped yet; it needs its own evidence.
4. **§8 backtest upgrades** (liquidity-constrained portfolios, IC by tier, size controls, warnings as classifiers with
   BH correction, calibration, the `validated` honesty switch) are **not implemented**. The daily snapshot now exists
   so the tier history can be built forward; the historical series cannot be reconstructed from adjusted prices.
5. Should `Signal Analysis` be limited to the HOSE/HNX universe? 805 UPCOM names are mostly untradeable and consume
   most of the "Neutral" bucket.
6. Is the 20-session horizon the right headline for the validation badge, or should the page show all four horizons?
7. **The published list is a 1–5 session effect (§9.5).** Should the Opportunities tab say so in its own words (a weekly
   tactical list, with a 5-session expected holding), instead of leaving the class labels horizon-neutral? That is a
   product decision, not a statistical one, and it would change the tracker's framing.
8. **The price families carry 65 % of the weight and have no 2020+ evidence among tradeable names (§9.5).** A 1.3.0 that
   moves weight to risk and quality would have to be declared now and judged on 2027+ data — the 2020–2026 window has
   already been looked at, and the first calibration experiment (§9.5) failed its own pre-declared margin. Declare a
   1.3.0 bar for 2027+, or leave the weights frozen at 1.2.0?
