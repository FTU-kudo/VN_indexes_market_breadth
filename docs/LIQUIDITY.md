# Liquidity — metrics, bands and where they bite

The Vietnamese tape is not one market. HOSE's large caps trade hundreds of billions of dong a day; a UPCOM shell can
print a 20× volume ratio on 2,000 shares and a 60 million dong turnover. A volume ratio, an RSI or a "breakout" on that
shell is arithmetic, not information: nobody can buy or sell size in it, and the price that produced the indicator was
one order moving a shallow book.

This document defines the liquidity numbers used by both the **Screener** and the **Signal Analysis** tab, the bands
they are cut into, and exactly how each consumer reacts. One module computes them (`backend/liquidity.py`), one set of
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

* **Simple average, not median.** Method `1.1.0` replaced the 20-session median used before, because the Screener, the
  opportunity gate and the warnings must read the same number. A mean reacts to one huge session; that is deliberate —
  the bands are *gates*, and a single 500 bn dong print is real liquidity.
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

### 3.6 Signals — Warnings

| Code | Fires when | Severity |
|---|---|---|
| `ILLIQUID` | `ADV20_VAL < 1.0 bn` or `ZERO_VOL_DAYS_20 ≥ 4` | warning |
| `LOW_LIQUIDITY` | `ADV20_VAL < 3.0 bn` **or** `ADV20_VOL < 100,000` | warning |
| `EXIT_RISK` | `bearish`/`avoid` **and** `ADV20_VAL < 0.5 bn` | warning |
| `ZERO_VOLUME_DAYS` | `ZERO_VOL_DAYS_20 ≥ 4` | warning |

`LOW_LIQUIDITY` and `EXIT_RISK` are new in method `1.1.0` and appear in the `Top warnings` column as
`LOW LIQUIDITY` and `ILLIQUID / EXIT RISK`. They are warnings, not criticals: they never cap a class.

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

Every one of these is written into `data/signals/snapshot.json → method.liquidity` on each run, so the Signal
Methodology panel shows the numbers the run actually used.

## 5. Limitations

* **Close × volume is a proxy for turnover.** Large negotiated (put-through) trades are inside the volume but not in
  the printed price path, so ADV20 can overstate what is available at the screen price.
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
