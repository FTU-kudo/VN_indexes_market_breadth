# Liquidity — metrics, bands and where they bite

The Vietnamese tape is not one market. HOSE's large caps trade hundreds of billions of dong a day; a UPCOM shell can
print a 20× volume ratio on 2,000 shares and a 60 million dong turnover. A volume ratio, an RSI or a "breakout" on that
shell is arithmetic, not information: nobody can buy or sell size in it, and the price that produced the indicator was
one order moving a shallow book.

This document defines the liquidity numbers used by both the **Screener** and the **Signal Analysis** tab, the bands
and tiers they are cut into, and exactly how each consumer reacts. Method **1.2.0** adds the five tiers, the hard gate,
the exit/cost numbers and the new warning codes; the measured distribution they were frozen against is in
`docs/LIQUIDITY_SCAN.md`. One module computes them (`backend/liquidity.py`), one set of
thresholds parametrises them (`backend/config.py`, `LIQ_*` / `SIGNAL_*`), and the method block written into
`data/signals/snapshot.json` records them, so the UI cannot describe a rule that is not the rule.

## 1. The three metrics

Prices are stored in **thousand VND** (`config.PRICE_UNIT_VND = 1000`): a close of `28.60` is 28,600 VND. Every value
below is computed from that.

| Metric | Definition | Unit | Written where |
|---|---|---|---|
| `ADV20_VOL` | `SMA(volume, 20)` | shares | snapshot `adv20_vol`, signals `adv20_vol` |
| `ADV20_VAL` | `SMA(close × 1,000 × volume, 20)` | VND; shown in **bn VND** (`/1e9`) | snapshot `adv20_val_bn`, signals `adv20_vnd` |
| `ZERO_VOL_DAYS_20` | count of sessions in the last 20 with `volume ≤ 0` | sessions | snapshot `zero_vol_days_20`, signals `zero_vol_days_20` |

Properties that matter:

* **Simple average for the bands, median for the tier.** The bands (§2) and the opportunity gate read the 20-session
  mean, so the Screener column, the gate and the warnings cannot disagree. The 1.2.0 **tier** (§2.1) reads the
  20-session **median** instead: inside one name the mean is 1.3× the median for a typical HOSE symbol and 46× at p99,
  and the tier is the line that decides whether a class may be bullish at all. A single block print can lift the mean
  over a gate; it cannot lift the median of twenty sessions.
* **`min_periods = 20`.** A symbol with fewer than 20 sessions in its window has **no** ADV20 (`NaN`/`null`), never a
  partial average. The Screener treats a missing ADV20 as *not liquid*: no data never passes a liquidity filter.
* **Value uses the close, not the VWAP.** The feed has no turnover field per session for every symbol; close × volume
  is the standard proxy and is stated as such everywhere it appears.
* **Causality.** Every average is computed on bars up to and including the date it is reported for. The engine's
  no-look-ahead test truncates the history and re-checks the score.

## 2. Bands (Vietnamese market benchmarks)

| Band | Rule |
|---|---|
| `institutional` | `ADV20_VAL ≥ 20.0 bn` **and** `ADV20_VOL ≥ 300,000` |
| `tradeable` | `ADV20_VAL ≥ 3.0 bn` **and** `ADV20_VOL ≥ 100,000` |
| `low` | `1.0 bn ≤ ADV20_VAL < 3.0 bn` **or** `50,000 ≤ ADV20_VOL < 100,000` (retail caution zone) |
| `illiquid` | `ADV20_VAL < 1.0 bn` **or** `ADV20_VOL < 50,000` **or** `ZERO_VOL_DAYS_20 ≥ 3` |
| `unknown` | any of the three inputs is missing |

**The hard filter wins.** Bands are assigned in the order `illiquid → institutional → tradeable`, so a stock trading
2 bn VND a day in 30,000 shares is `illiquid`, not `low`: value without depth is not liquidity. The zero-volume test is
part of the hard filter only at ≥ 3 dead sessions; 1–2 dead sessions inside 20 do not by themselves demote a name that
genuinely trades 5 bn a day.

On the current snapshot (1,518 symbols with ADV20) the distribution is **1,257 illiquid · 76 low · 185 tradeable or
better** — which is the whole argument for this work: 83 % of the universe cannot absorb a normal retail order.

### 2.1 Tiers L1–L5 (method 1.2.0)

The tier is the **20-session median** traded value, cut at the same lines on HOSE, HNX and UPCOM:

| Tier | Median traded value | Measured 2026-12-18 | Meaning |
|---|---|---|---|
| `L1` | ≥ 50 bn VND | 42 | institutional depth |
| `L2` | 10–50 bn | 72 | comfortable for size |
| `L3` | 3–10 bn | 60 | the floor of "tradeable" |
| `L4` | 0.5–3 bn | 113 | a retail order moves the price |
| `L5` | < 0.5 bn | 1,229 | no continuous market |

`L3`'s floor is the same 3.0 bn as `LIQ_TRADE_ADV_VND`, deliberately: the tier table and the band table must not
disagree about where "tradeable" starts. Why these lines and not the brief's 2 bn: at a 2 bn floor, 81% of the market
sits in L5 and 15 names move between L3 and L4 across the entire exchange — the boundary is not where the data changes.
`docs/LIQUIDITY_SCAN.md` §3 has the percentiles and the per-index cross-tab (VN30 22/8/0/0/0, HNX30 3/4/6/8/9 — index
membership is not liquidity).

## 3. What each consumer does with them

### 3.1 Screener (`frontend/app/screener/page.tsx`)

* **Pill `Liquid (>1B VND)`**, on by default: `ADV20_VAL ≥ 1.0` **and** `ADV20_VOL ≥ 50,000`. It is the same hard
  filter as the `illiquid` band, exposed as one click instead of three inputs.
* **Input `ADV20 VAL ≥ (bn)`**: any floor the reader wants, applied to `adv20_val_bn`.
* **Column `ADV20 (bn)`**, right after `Vol ratio`, sortable, two decimals, `<0.10` below 100 m VND. Sorting by
  `Vol ratio` descending and reading the neighbouring column is the intended workflow: a 20.00 ratio next to `<0.10`
  is arithmetic on a tape nobody can trade.
* Colour is a reading aid only: red below 1 bn, amber below 3 bn.

### 3.2 Signals — Opportunities gate (`summary.opportunities`)

A name enters the top-25 Opportunities list only if **all three** hold:

```
ADV20_VAL ≥ 1.0 bn VND   AND   ADV20_VOL ≥ 50,000   AND   ZERO_VOL_DAYS_20 < 2
```

The dead-session count is stricter here (2, not 3): a stock that already failed to trade twice this month cannot be
bought or sold in size on the day the list recommends it. Names failing the gate keep their score and their row — they
are not hidden, they are simply not called an opportunity.

### 3.3 Signals — Risks keep the names the gate hides

The Risks list contains every warning-bearing name that passes the gate **plus** the `bearish`/`avoid` names with
`ADV20_VAL < 0.5 bn`. Those carry the **`EXIT_RISK`** warning (`ILLIQUID / EXIT RISK` in the table): a position that
cannot be exited is a risk, and excluding it from both lists is how it disappears from view.

### 3.4 Signals — Confidence penalty below `tradeable`

Every band below `tradeable` — `low`, `illiquid`, `unknown` — has its confidence multiplied by **0.9 and capped at
80**. Keying on "anything thinner than tradeable" rather than on the `low` band alone matters for high-priced, thin-float
names: DHA trades 1.97 bn VND a day but only 32,515 shares, so it is `illiquid` (tier `liquid` by value, band `illiquid`
by share count) — without this rule it would keep a confidence of 97. Technical indicators on a thin float produce more false positives than the same numbers on a deep one — slippage,
gap risk and one-order prints all read as "momentum". The **score is not touched**: a penalty applied to the score
would silently rewrite the ranking, and the engine's rule is that liquidity gates and annotates but does not quietly
move a class.

Confidence already contains a liquidity term (liquid 1.0 / illiquid 0.6 / untradeable 0.3); this penalty is the extra,
explicit mark-down for the band where a retail order is possible but expensive.

### 3.5 Signals — False-breakout guard

When `VOL_SPIKE` fires (HV20/HV60 > 1.4, i.e. volatility expansion) on a name below **3.0 bn VND** a day, the two
volume-derived flow factors (`volume_pressure`, `obv_slope20`) are pulled halfway to neutral for those dates:
`p' = 50 + 0.5 × (p − 50)`. The factor keeps its weight, its sign and its other half; what it loses is the claim that a
single order moving a shallow book is evidence of accumulation. Money-flow factors on a deep tape are untouched.

### 3.6 Signals — The hard gate (method 1.2.0)

Before any list or label is written, a class is capped — never lifted:

| Condition | Cap | `gate_reason` |
|---|---|---|
| tier `L5` | Neutral | `illiquid_tier` |
| band `illiquid` (value, share count or ≥ 3 dead sessions) | Neutral | `illiquid_band` |
| `HALTED` (no bar in 5 sessions) | Neutral | `halted` |
| locked at the floor in the last 5 sessions | Neutral | `limit_locked_floor` |
| tier `L4` | Bullish | `low_liquidity_tier` |

Each row keeps **`class_before_gate`** and **`gate_reason`**, so the table shows `Bullish` with a `capped` tag and the
drawer explains what it would have been and why the gate fired — the same "never change a class silently" rule the
critical warnings already follow. A `bearish`/`avoid` name is returned unchanged: the gate exists to stop thin names
being sold to the reader as opportunities, not to hide them, and there is no retail short selling in Vietnam.

The Opportunities list additionally requires tier `L1`–`L3`; a name in L4 can be `Bullish` but is not an opportunity.
On 2026-12-18 the gate capped **63** classes (44 L5, 17 illiquid band, 2 L4) and bullish labels went **109 → 48**.

### 3.7 Signals — Exit, cost and the liquidity score

| Field | Definition | Where |
|---|---|---|
| `median_value_vnd` | median of `close × 1,000 × volume` over 20 sessions (zeros included) | row, drawer |
| `turnover_pct` | `median_value / market cap × 100` (the Valuation tab's market cap) | row, drawer |
| `days_to_exit` | `position / (participation × median_value)`; `null` = never | row, drawer |
| `exit_difficult` | `days_to_exit > 5` | row |
| `spread_bps` | Corwin–Schultz (2012) two-day high-low estimate, median of 20, clamped at 0 | row |
| `volume_concentration` | busiest session ÷ window volume | row |
| `stale_days_20` | unchanged closes in 20 (a flat print is a non-trade) | row |
| `liq_trend` | median(20) ÷ median(120) | row |
| `liq_score` | 0–100 blend of value (0.45), exit (0.25), stability (0.15), smoothness (0.15) | row, drawer |
| `cost_bps` | 2 × 15 bps brokerage + 10 bps sell tax + `0.1 × σ × √participation` impact | row, drawer |
| `net_score` | `score − min(20, cost_bps / 10)` — display and ranking aid, never a class input | row, drawer |

**Everything here is descriptive.** No liquidity number enters the composite score. `net_score` is a documented
monotone penalty (10 bps per point), not a claim that a percentile score converts into basis points.

**The position is an assumption.** 1 bn VND at 10% of a session's traded value, with an impact coefficient of 0.1, are
config values marked "assumption — verify" in `config.py`, in the drawer and in the method block. Measured with those
numbers: no L1–L3 name needs more than 5 sessions to exit; the L4 median is 9.9 and 642 names market-wide exceed 5.

### 3.8 Signals — Warnings

| Code | Fires when | Severity |
|---|---|---|
| `ILLIQUID` | `ADV20_VAL < 1.0 bn` or `ZERO_VOL_DAYS_20 ≥ 4` | warning |
| `LOW_LIQUIDITY` | `ADV20_VAL < 3.0 bn` **or** `ADV20_VOL < 100,000` | warning |
| `EXIT_RISK` | `bearish`/`avoid` **and** `ADV20_VAL < 0.5 bn` | warning |
| `ZERO_VOLUME_DAYS` | `ZERO_VOL_DAYS_20 ≥ 4` | warning |
| `LIQUIDITY_DRYING_UP` | median(20) < 50% of median(120) | warning |
| `VOLUME_CONCENTRATION` | busiest session ≥ 50% of the window volume | warning |
| `STALE_PRICE` | ≥ 10 unchanged closes in 20 | warning |
| `WIDE_SPREAD` | Corwin–Schultz estimate ≥ 100 bps | info |
| `LIMIT_LOCKED_FLOOR` | locked at the floor (no range, traded) in the last 5 | warning |
| `EXIT_DIFFICULT` | > 5 sessions to exit, **tiers L1–L4 only** | warning |
| `MARKET_LIQUIDITY_DRY` | market traded value below the 20th percentile of 250 sessions | warning |

`LOW_LIQUIDITY` and `EXIT_RISK` are new in method `1.1.0`; the last seven are new in `1.2.0` and appear in the `Top
warnings` column as-is. They are warnings, not criticals: they never cap a class, so the **Critical flags** KPI does
not move when one of them fires (44 on 2026-12-18, exactly as before).

Two calibrations were made against the measured data rather than the brief's numbers:
`EXIT_DIFFICULT` is limited to L1–L4 (an L5 name is already `ILLIQUID` and blocked — repeating it would add a weaker
second flag to 1,229 rows), and `STALE_PRICE` fires at 10 rather than 4 unchanged sessions (at 4 it fires on 80% of the
universe, because 243 symbols are flat on all twenty sessions). `MARKET_LIQUIDITY_DRY` is raised once per market in
`summary.liquidity.market`, not per stock.

## 4. Configuration

| Constant | Value | Used by |
|---|---|---|
| `LIQ_WINDOW` | 20 | all three metrics |
| `LIQ_ILLIQ_ADV_VND` / `_ADV_VOL` / `_ZERO_DAYS` | 1.0 bn / 50,000 / 3 | `illiquid` band |
| `LIQ_TRADE_ADV_VND` / `_ADV_VOL` | 3.0 bn / 100,000 | `tradeable` band |
| `LIQ_INST_ADV_VND` / `_ADV_VOL` | 20.0 bn / 300,000 | `institutional` band |
| `SIGNAL_OPP_ADV_VND` / `_ADV_VOL` / `_MAX_ZERO_DAYS` | 1.0 bn / 50,000 / 2 | Opportunities gate |
| `SIGNAL_LOW_LIQ_ADV_VND` / `_ADV_VOL` | 3.0 bn / 100,000 | `LOW_LIQUIDITY`, confidence penalty |
| `SIGNAL_LOW_LIQ_CONF_MULT` / `_CAP` | 0.9 / 80 | confidence penalty (every band below `tradeable`) |
| `SIGNAL_FBREAK_ADV_VND` / `_DAMP` | 3.0 bn / 0.5 | false-breakout guard |
| `SIGNAL_EXIT_RISK_ADV_VND` | 0.5 bn | `EXIT_RISK` |
| `SIGNAL_MIN_ADV_VND` / `SIGNAL_UNTRADEABLE_ADV_VND` | 1.0 bn / 0.1 bn | `ILLIQUID`, class cap |
| `LIQ_TIER_EDGES_VND` | 50 / 10 / 3 / 0.5 bn | tiers L1–L5 |
| `LIQ_GATE_BLOCK_TIERS` / `LIQ_GATE_CAP_TIERS` | `L5` → Neutral / `L4` → Bullish | the hard gate |
| `LIQ_POSITION_VND` / `LIQ_PARTICIPATION` / `LIQ_IMPACT_COEF` | 1 bn / 10% / 0.1 | `days_to_exit`, `cost_bps` (**assumption — verify**) |
| `LIQ_EXIT_WARN_DAYS` / `LIQ_STALE_DAYS_WARN` / `LIQ_WIDE_SPREAD_BPS` | 5 / 10 / 100 | `EXIT_DIFFICULT`, `STALE_PRICE`, `WIDE_SPREAD` |
| `LIQ_CONCENTRATION_WARN` / `LIQ_DRY_TREND` / `LIQ_LIMIT_LOCK_DAYS` | 0.5 / 0.5 / 1 | concentration, drying up, floor lock |
| `LIQ_MARKET_WINDOW` / `_THIN_PCT` / `_AMPLE_PCT` | 250 / 20 / 50 | market regime (§7) |
| `LIQ_SCORE_BPS_PER_POINT` / `_MAX_PENALTY` / `_WEIGHTS` | 10 / 20 / 0.45-0.25-0.15-0.15 | `net_score`, `liq_score` (**assumption — verify**) |

Every one of these is written into `data/signals/snapshot.json → method.liquidity` on each run, so the Signal
Methodology panel shows the numbers the run actually used.

## 5. Limitations

* **Close × volume is a proxy for turnover.** Large negotiated (put-through) trades are inside the volume but not in
  the printed price path, so ADV20 can overstate what is available at the screen price. Measured: the VNINDEX volume is
  1.17–1.97× the summed volume of its HOSE constituents over the last 20 sessions, so negotiated deals (or a wider
  board) are indeed inside `v`. `DeemVol` / `LastMVol` are not collected yet; `data/liquidity/daily/` (§6.3) starts the
  history that will let this be split later.
* **Adjusted closes, raw volume.** Stored `close` is split/dividend-adjusted while `volume` is the raw shares traded,
  so `close × volume` on a 2010 bar understates that year's traded value — 708 of 1,199 symbols grew their share count
  by ≥ 1.5× since 2010 (DXG 158×). The last-20-session tiering is sound; historical liquidity must be built from the
  daily snapshot, never recomputed from old bars.
* **Corwin–Schultz degenerates on dormant names.** A symbol whose high equals its low for weeks has a tiny `beta` and a
  negative `alpha`; the estimate is clamped at 0, which must be read as "no estimate", not as a tight spread.
  Median by tier on this data: L1 69, L2 67, L3 82, L4 76 bps — the estimator barely separates tiers, so `WIDE_SPREAD`
  keys on the upper tail (p90 120 bps) rather than the median.
* **Amihud is rank-only.** Its median is 0 for L1–L4 because most sessions have a zero return; the level is meaningless
  and only an inverted rank is used.
* **The bands are static.** Vietnamese liquidity is highly seasonal (Tết, margin-call episodes, index reviews); a
  fixed bn-VND floor does not know that February is thin. Percentile-of-market thresholds would adapt, and would also
  move every historical backtest — not a change to make silently.
* **A 20-session mean is not depth.** It says what traded, not what could have traded at a given price. Slippage is
  not modelled anywhere in this repository, which is why the penalties hit *confidence* rather than the score.
* **Free-float is not known.** `ADV20_VOL` cannot be normalised by shares outstanding, so "100k shares" means
  different things for a 5 m-share company and a 2 bn-share bank. The value band is the primary test; the share band
  is a floor, not a depth measure.
* **Survivorship**: the universe is today's listing, so dead tickers with terrible liquidity are not in the sample —
  the illiquid share of the market is understated, not overstated.
