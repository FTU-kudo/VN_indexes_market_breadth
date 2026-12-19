# Liquidity scan — Phase 0

**Status:** evidence only. Nothing in the engine, the config, `data/` or the UI has changed. The numbers below decide the
tier boundaries and the gate in Phase 1, so the open questions at the end block coding.

**Data:** every per-symbol figure is measured on the last 260 stored sessions up to and including **2026-12-18**, from
`data/prices/stocks/<SYM>/<YYYY>.json` and `data/signals/snapshot.json`. Tiers use the last **20** sessions. Universe =
1,515 symbols with usable bars (HOSE 411, HNX 299, UPCOM 805).

**Regenerate:**

```
PYTHONPATH=. python -m tools.liquidity_scan --as-of 2026-12-18 [--json /tmp/liq.json]
```

`tools/liquidity_scan.py` is read-only: it writes nothing into `data/` and nothing it prints reaches the site. It exists so
these tables can be re-derived after a data refresh. Production metrics belong in `backend/liquidity.py` (Phase 1).

---

## 1. Baseline gates (§3.1)

Verified on a clean checkout of `main` @ `cdd35663`, before any change from this work:

| gate | result |
|---|---|
| `pytest tests -q` | **205 passed** (10.7 s) |
| `tools/check_frontend.py` | OK |
| `tools/check_data.py` | OK — 1,516 stocks, classes 19 / 90 / 924 / 353 / 102, coverage 1,488, critical 44, warning 5,707, info 444 |
| `frontend`: `npm run build` | exit 0 |

The class mix above is the "before" baseline that §11.3 asks to report against.

## 2. Where illiquidity is decided today (§3.2)

There are **two** liquidity vocabularies in the repo, not one, and they use different thresholds:

| place | what it is | thresholds |
|---|---|---|
| `backend/liquidity.py:35` `adv_value()` | ADV20 in VND, `SMA(close × 1,000 × volume, 20)` — a **mean**, `min_periods=20` | window 20 (`config.LIQ_WINDOW`) |
| `backend/liquidity.py:60` `classify()` | 5 display bands: `institutional` / `tradeable` / `low` / `illiquid` / `unknown` | 20 bn + 300k sh / 3 bn + 100k sh / 1–3 bn / < 1 bn or < 50k sh or ≥ 3 zero-volume days |
| `backend/signals.py:600` `liquidity_tier()` | 3 bands used **only** for the class cap: `liquid` / `illiquid` / `untradeable` | ≥ 1.0 bn / 0.1–1.0 bn / < 0.1 bn |
| `backend/calculate_signals.py:284-285` | applies the cap: `untradeable` → class index 2 (Neutral) | — |
| `backend/calculate_signals.py:451-453` | Opportunities list: `tradeable(r)` or carries `EXIT_RISK` | 1 bn + 50k sh + < 2 zero-volume days |

**Why a bullish `ILLIQUID` name keeps its class — the premise needs correcting.** The class cap *is* enforced, but only for
`untradeable` (< 0.1 bn mean ADV20). The 1.0 bn line drives the `ILLIQUID` warning, the confidence penalty and the
Opportunities filter — never the class. So a name between 0.1 and 1.0 bn is warned about and still allowed to be Strong
bullish. On 2026-12-18, **1,012 of 1,519** names are `untradeable` and **250** sit in the in-between `illiquid` tier — the
0.1–1.0 bn band is exactly where **5 of the 19 Strong-bullish** names live.

**A units/threshold bug worth fixing regardless of this feature.** `config.py:104` documents
`SIGNAL_MIN_ADV_VND = 1_000_000_000` as "20-session **median** traded value", but `adv_value()` computes a **mean**.
Measured within each name over the same 20 sessions, the mean is 1.29× the median for a typical HOSE symbol but **46× at
p99** (HNX p50 1.75×, p99 70.6×; UPCOM p50 1.88×, p90 8.1×) — the overstatement concentrates in exactly the dormant names
the cap is meant to catch, where a single block print lifts the mean over the line. Phase 1 should carry both and gate on
the median.

**A third vocabulary would be a design conflict.** The spec's `L1…L5` would sit beside the existing 5 bands *and* the
3-band cap tier. Phase 1 should extend `backend/liquidity.py` in place and map `L1…L5` onto the existing bands rather than
add a parallel scale — question 3 below.

## 3. The distribution (§3.3)

### 3.1 Traded value is far below the spec's tier table

Median daily traded value per symbol over the last 20 sessions, **bn VND**, all symbols including the non-trading ones:

| | p5 | p10 | p25 | p50 | p75 | p90 | p95 | p99 |
|---|---|---|---|---|---|---|---|---|
| HOSE (411) | 0.000 | 0.002 | 0.035 | 0.399 | 9.32 | 48.3 | 107.8 | 268.6 |
| HNX (299) | 0.000 | 0.000 | 0.000 | 0.003 | 0.140 | 1.31 | 4.49 | 39.8 |
| UPCOM (805) | 0.000 | 0.000 | 0.000 | 0.000 | 0.003 | 0.125 | 0.669 | 7.09 |

Excluding the names that never trade, HOSE's p50 rises to **0.603** bn and HNX's to 0.070.

**684 of 1,515 symbols (45%) have a median traded value of exactly 0** over 20 sessions — HOSE 31/411, HNX 119/299,
UPCOM 534/805. These are not stale files: the vendor returns a real bar with `v = 0` and an unchanged close (BTT and CLW
print 40.0 and 46.0 with zero volume on consecutive sessions), so they are genuine no-trade days.

### 3.2 The spec's boundaries classify almost everything as dead

Proposed guess (L1 ≥ 50, L2 10–50, L3 2–10, L4 0.5–2, L5 < 0.5 bn) versus the boundary the data supports
(**L3 ≥ 3 bn**, i.e. the existing `LIQ_TRADE_ADV_VND`):

| | L1 | L2 | L3 | L4 | L5 |
|---|---|---|---|---|---|
| all 1,515 — guess | 42 | 72 | 75 | 97 | **1,229** |
| all 1,515 — **L3 ≥ 3 bn** | 42 | 72 | **60** | **112** | **1,229** |
| HOSE — guess / proposal | 39 | 60 | 49 / **42** | 51 / **58** | 212 |
| HNX — guess / proposal | 3 | 6 | 13 / **9** | 19 / **23** | 258 |
| UPCOM — guess / proposal | 0 | 6 | 13 / **9** | 27 / **31** | 759 |

**174 names (11.5%) would be L1–L3 and 81% would be L5.** A gate that pushes every L5 to Neutral is not a filter on a
market like this — it is the market. Consequences:

- **The only workable L3 floor is 3 bn**, which is already `LIQ_TRADE_ADV_VND`. Nothing between 2 and 3 bn is measurably
  different from the band below it: L3 and L4 have the same turnover spread (p50 0.18% vs 0.09%) and days-to-exit is
  continuous across the line.
- **Index membership does not imply liquidity outside HOSE.** VN30 22/8/0/0/0, VNX50 37/13/0/0/0, VNDIAMOND 11/5/1/0/0 —
  but HNX30 **3/4/6/8/9** and VNSML (211 names) **0/7/29/49/126**. Any cap keyed on index membership instead of measured
  traded value would be wrong on both ends.
- **VN100 under the proposal:** 39/48/**9**/**4**/0. The four L4 names are BWE 1.58, KDC 1.81, SJS 1.91 and HT1 2.32 bn — an
  argument for a HOSE L3 floor of 1 bn rather than 2. Worth the owner's call. HNX30's nine L5 names range from VCS 0.33 bn
  down to SLS 0.06 and DP3 0.09.
- Turnover (median traded value ÷ market cap) on L1–L3: p10 0.034–0.056% / p50 0.18–0.21% / p90 0.67–0.72%, against a
  market-wide median of **0.003%**.
- Days-to-exit at the default 1 bn position with a 10% participation cap: L1 p50 **0.09**, L2 **0.42**, L3 **1.78**
  sessions, and **no L1–L3 name exceeds 5 days**. L4 p50 is **9.89** days and **642 names market-wide exceed 5 days**, so
  `EXIT_DIFFICULT` is well populated below 3 bn and nearly inert above it.

### 3.3 What the existing bands say today

`classify()` over `data/indicators/snapshot_stocks.json` (2026-12-18):
`illiquid` **1,278** · `low` **60** · `tradeable` **85** · `institutional` **96**.

The 1,278 is dominated by the zero-volume rule (≥ 3 dead sessions in 20), not by value: 913 names have ≥ 3 zero-volume
sessions and 1,278 have ≥ 3 unchanged closes in the last 20.

## 4. Units and data traps (§3.4)

**4.1 Adjusted closes, raw volume.** `backend/collect_data.py` re-downloads the whole history when the overlap mismatch
exceeds `C.ADJUSTMENT_TOL`, so stored `close` is split/dividend-adjusted while `volume` is raw shares traded. Since 2010,
**708 of 1,199** symbols with ≥ 8 quarters grew their share count by ≥ 1.5× — DXG 158.7×, MWG 126.9×, DL1 120.4×,
AAS 104.6×, VIX 85.3× (p10 1.0 / p50 2.0 / p90 10.72 / max 158.73). Multiplying an adjusted close by raw volume therefore
**understates historical traded value, heavily and unevenly**. The last-20-session tiering is sound; any historical
liquidity series in §8 must use relative measures (rank, turnover against its own past) or reconstructed share factors. A
raw `close × volume` backtest from 2010 is not usable as-is.

**4.2 Negotiated volume is inside history volume — confirmed indirectly.** Summed HOSE stock volume over the last 20
sessions is **1.17–1.97×** smaller than VNINDEX's own volume (typically ~1.4). Index volume cannot exceed its constituents'
matched volume, so the feed carries negotiated ("thỏa thuận") deals or a wider board inside `v`. `DeemVol` / `LastMVol`
are neither stored nor split out, and their exact semantics are **unverified by any exchange balance** — treat the split as
an assumption (§6.3) and never present negotiated volume as continuous liquidity.

**4.3 Estimators that degenerate on dead names.**
- Amihud's illiquidity has a **median of 0** for L1 through L4 (many zero-return days), so only its inverted rank is
  usable; a raw mean is dominated by the single gap-up day.
- Corwin–Schultz: median quoted spread **1.86 bps**, p90 120.4, p10 0.0. Computed as `beta = ln(H/L)² + ln(H/L)²` summed
  across the two days (the first pass averaged them and reported 0 for everything — fixed). It is **0.0 by construction**
  for non-trading names, so it must be reported as "no estimate", never as a tight spread. Median by tier: L1 69, L2 67,
  L3 82, L4 76 bps — the estimator barely separates tiers here, so `WIDE_SPREAD` should key on the upper tail (p90 120 bps),
  not the median.
- 791 names printed **0.00% today** (HOSE 86, HNX 174, UPCOM 531) and 601 of them did not trade at all. No symbol is
  missing its last bar, so these flat prints are real no-trade sessions currently feeding momentum and volatility as if
  they were observations — the §5.3 "traded days only" fix has a large population to act on.

**4.4 Limit locks are rare, so the rule is not the bottleneck.** Across the last 5 sessions exactly **1** symbol was locked
at a limit with no escape. The tick/price-limit table (HOSE 7%, HNX 10%, UPCOM 15%) is right and `LIMIT_LOCKED_FLOOR` is
worth having for correctness, but it will not move any number today.

**4.5 Other §4 metrics already have signal.** `volume_concentration` > 0.5 for **339** names (block-driven prints);
`liq_trend` < 0.5 (last 20 vs prior 120) for **195**. Both are worth shipping as informational columns.

**4.6 The market itself is thin right now.** Summed HOSE traded value on the last session is **≈ 9.39 Tn** VND (412
symbols); the 250-day 20th percentile is 10.81 Tn and the median 14.60 Tn, so the current reading sits at the **7th
percentile**. A `MARKET_LIQUIDITY_DRY` warning tied to the p20 line would be **lit on day one** — a visible change to the
tab that needs the owner's acknowledgement (question 6).

## 5. What the gate would do to the live tab (§5, §11.3)

Applied to `data/signals/snapshot.json` on 2026-12-18, with the proposal (L3 ≥ 3 bn):

| class | symbols | L1 | L2 | L3 | L4 | L5 | kept under an L4/L5 gate |
|---|---|---|---|---|---|---|---|
| Strong bullish | 19 | 1 | 3 | 2 | 8 | 5 | **6** |
| Bullish | 90 | 7 | 9 | 13 | 22 | 39 | **29** |
| Neutral | 924 | 17 | 29 | 26 | 34 | 818 | 72 |
| Bearish | 353 | 17 | 28 | 12 | 34 | 262 | 57 |
| Avoid | 102 | 0 | 1 | 6 | 11 | 84 | 7 |

The surviving Strong-bullish names are **MSB, NAF, ABB, KLB, PET, BFC** (110.6 / 41.2 / 10.0 / 33.4 / 7.6 / 5.2 bn median
traded value). The list is topped today by exactly the names the owner's screenshot complains about: CLI 1.93 bn (L4),
TMB 1.36, DHA 1.18, VGR 1.16, LLM 0.90, CAT 0.81, CST 0.78, SBG 0.73, then SZB 0.17 / PTD 0.16 / L10 0.15 / CVN 0.11 (L5).
Of the 109 bullish + strong names, **71 carry `ILLIQUID`/`LOW_LIQUIDITY`** and **24 had a 0.00% session today**.

The "before/after" for the PR (§11.3) will therefore be: Strong bullish **19 → 6**, Bullish **90 → 29**, i.e. **74 of the
109 bullish labels re-classed** (71 of those 109 already carry `ILLIQUID`/`LOW_LIQUIDITY` today). Under the spec's 2 bn
guess the surviving Strong-bullish names are the same six, and only 15 names across the whole market move between L3 and
L4 — the boundary matters far less than the gate itself.

## 6. Open questions (§12) — these block Phase 1

| # | question | what the data says |
|---|---|---|
| 1 | "liquidation" = liquidity, and is the forced-selling flag (§9) wanted? | Read as *liquidity* throughout. §9 is a separate model; not started. |
| 2 | Position size (default 1 bn VND) and participation cap (10%)? | Fine as defaults. At 1 bn / 10%, no L1–L3 name needs more than 5 sessions; the flag only bites below 3 bn. |
| 3 | Tier boundaries after the real distribution; stricter HNX/UPCOM? | **Replace the guess with L1 ≥ 50, L2 10–50, L3 3–10, L4 0.5–3, L5 < 0.5 bn** → 42 / 72 / 60 / 112 / 1,229. Same value lines on all three exchanges (a VN30 name and an HNX30 name at 5 bn are not equally easy to trade, but splitting the lines would make tiers incomparable across the site) and **map L1–L5 onto the existing `classify()` bands** instead of adding a second vocabulary. Optional: a HOSE-only L3 floor of 1 bn to keep VN100 constituents out of L4. |
| 4 | Approve the §6.3 append-only daily snapshot (`data/liquidity/daily/…`)? | Not started; collection logic untouched until approved. 4.2 is why it is worth having. |
| 5 | Fees / tax / impact coefficient for `net_score`? | Need the owner's numbers. Otherwise I will assume 0.15% brokerage each way, 0.1% sell tax, impact `0.1 × σ × sqrt(participation)` and mark all three "assumption — verify". |
| 6 | "Liquid only" default on or off? | If on, the default Strong-bullish view is **6 names, not 19**, and `MARKET_LIQUIDITY_DRY` is lit on day one (4.6). Confirm both are wanted before the UI changes. |

## 7. Not done

No change to `backend/liquidity.py`, `backend/signals.py`, `backend/calculate_signals.py`, `backend/config.py`, any JSON
under `data/`, or the frontend. No `method_version` bump. `tools/liquidity_scan.py` and this page are the only additions.
