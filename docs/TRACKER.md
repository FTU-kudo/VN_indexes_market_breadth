# Track record — does the signal actually work?

**Decision: build it here, not as a second project.** The tracker is one more computed file in `data/`, written by the
same daily job that writes the snapshot, and read by one card on the site. A separate application would be a second
writer of the same facts and would drift from them.

This note was written before the code. **Phase 1 is now implemented** (`backend/tracker.py`, `backend/calculate_tracker.py`,
the journal/outcome files and the nightly step); §13 records the owner's decisions and exactly what shipped. Phases 2–5
are still design only.

---

## 1. Why not a separate project

| Reason | What goes wrong if the tracker lives elsewhere |
|---|---|
| The picks only exist here | The Opportunities/Risks lists are produced by `backend/calculate_signals.py` from 1,560 sessions of prices, filings and the method block. A second project would re-implement that pipeline or scrape JSON that has already been overwritten. |
| Attribution needs the snapshot fields | `liq_tier`, `gate_reason`, `class_before_gate`, `net_score` and `method_version` are only in `data/signals/snapshot.json`, and that file is **replaced** every day. Anything not frozen into the journal at publication time is gone by tomorrow. |
| The entry price must be frozen at publication | Stored `close` is split/dividend-adjusted and `backend/collect_data.py` re-downloads the whole history when an adjustment is detected, so a corporate action **rewrites past closes**. A track record recomputed a year later from re-downloaded prices would not match the number the reader saw on the day. The journal has to capture it when it is published. |
| No new infrastructure | This site is static JSON in git, committed by the workflow (`git add -A data`). A tracker is one more folder under `data/`; a separate app needs a database, a scheduler and a deploy for the same 5 MB a year. |
| One history | Signal results must be compared across method versions. That comparison is a `group by method_version` over one journal, not a join across two systems. |

A second project **does** make sense later, as a **read-only consumer**: notebooks, SQL, screening research, portfolio
accounting with real cash flows. It should read `data/tracker/*.json` from this repository and never write it.

## 2. A tracker is not the backtest we already have

`backend/signals_backtest.py` → `data/signals/validation.json` answers *“would this rule have ranked stocks well
between 2010 and today?”*. It re-simulates history on every run, on weekly rebalance dates, and it is a research tool.

The tracker answers a different question: *“what did the tab actually publish, and what happened next?”* It is an
audit trail. It only ever grows, it is never recomputed, and it is the only thing that can honestly say “method 1.2.0
improved the 60-session hit rate of the published list”.

Both are needed. Neither replaces the other, and the numbers will not match — the backtest rebalances weekly on the
whole universe, the tracker follows the 25 names a reader could have acted on.

## 3. What gets recorded

Four lists, every session, because the interesting comparison is *between* them (phase 1 records the first two):

| list | content | the question it answers |
|---|---|---|
| `opportunities` | the 25 published opportunities | did the thing the reader saw work? |
| `strong` | the `strong_bullish` class (6 names on 2026-12-18) | is the top of the ranking better than the rest? |
| `shadow` | names the liquidity gate capped, top 25 by score | **did the 1.2.0 gate help or hurt?** Without this list the gate can only be judged on opinion. |
| `risks` | the 25 published risks | do bearish/avoid names actually underperform? If they don't, the signal is inverted and we need to know. |

`data/tracker/journal/2026-12-18.json`, one file per session, written once and never rewritten:

```json
{"as_of":"2026-12-18","method_version":"1.2.0","benchmark":"VNINDEX","bench_close":1643.33,"recorded":"published",
 "horizons":{"1w":5,"1m":20,"3m":60,"1y":250},
 "lists":{
  "opportunities":[{"symbol":"ABB","signal":"strong_bullish","score":79.77,"net_score":75.28,"confidence":94.0,
                    "rank":null,"liq_tier":"L2","median_value_vnd":10003215067,"days_to_exit":1.0,
                    "adv20_vnd":13583742976,"cost_bps":44.9,"gate_reason":null,
                    "class_before_gate":"strong_bullish","warnings":["VOL_SPIKE","DATA_GAP"],"entry_close":15.0}],
  "strong":["…"]}}
```

`entry_close` is the close printed in the row on that date, frozen. `bench_close` is VNINDEX on the same date, so
excess return needs no second lookup and no assumption about which calendar to use.

## 4. How an outcome is measured

- **Horizon = trading sessions on the VNINDEX calendar**, not calendar days: 5 (`1w`), 20 (`1m`), 60 (`3m`), 250
  (`1y`). A holiday week must not shorten a “1 week” window.
- **Return** = `close(on t+h) / entry_close − 1`; **excess** = return − benchmark return over the same two dates. The
  benchmark leg is what stops a market-wide rally being credited to the signal.
- **States, never silent drops:** `pending` (fewer than h sessions have elapsed), `ok`, `no_bar` (the symbol stopped
  printing before t+h — delisted, suspended, or removed from the feed) and `stale` (the close at t+h is unchanged from
  a week earlier, i.e. a non-trade). `no_bar` is **reported, not excluded**: dropping it is the survivorship bias this
  repository already carries and must not compound.
- **Basis drift:** if the stored price series later disagrees with the frozen `entry_close` by more than 0.5 % (an
  adjustment rewrote the past), the pick records both prices and flags `basis_drift: true`. The return is then measured
  on the **current** series — frozen entry against the rewritten exit would mix two bases — so it stays self-consistent
  and the flag says the printed entry price is no longer what the series contains.
- **Costs:** net of the round-trip cost frozen at publication (`cost_bps` in the snapshot row: `SIGNAL_COST_*` plus the
  1.2.0 sqrt-impact estimate), because a 60-session hold of a 3 bn VND name does not cost the same as a 100 bn one.
- **Max adverse move:** the worst close between the entry session and t+h (entry bar excluded), because a −30 % path
  that ends at +5 % is not the same experience as a straight line up.

## 5. Files, and where it runs

```
data/tracker/journal/<as_of>.json     append-only, one per session, ~10 KB  (frozen facts; never rewritten)
data/tracker/picks/<as_of>.json       the outcome of that day's picks at 5/20/60/250 sessions (rewritten as they fill)
data/tracker/episodes.json            the same picks collapsed into positions: one row per continuous spell (~15 KB)
data/tracker/outcomes.json            aggregates per list/class/tier/horizon/version/recorded + coverage (~25 KB)
```

`picks/` exists because the measurement is not a fact: a pick moves `pending → ok` once its window fills, so those files
are rewritten (write-if-changed, so only the files that actually changed are touched). Keeping them out of
`outcomes.json` is what stops one file from growing past the 4 MB site budget: a year of live picks is ~5 MB, spread
over 250 small files that the per-pick drawer reads one at a time.

- `backend/tracker.py` — pure: builds the journal payload from `(snapshot rows, summary lists, date)` and the outcome
  table from `(journal entries, price panels, benchmark)`. No I/O, no vendor names, no look-ahead: an outcome at t+h
  reads bars up to t+h only, and a test truncates the history to prove it.
- `backend/calculate_tracker.py` — I/O: writes today's journal entry (and refuses to rewrite one that exists, logging
  `exists (differs, kept)` if the payload would differ), rebuilds `picks/` and `outcomes.json` through
  `store.write_if_changed`, then prints the aggregate line for the log. `--no-journal` only re-measures.
- `daily_update.yml`: one step after the signals step, `continue-on-error: true` like signals, so a tracker failure
  never blocks the data run. It is committed by the existing `git add -A data`.
- No `as_of`-less timestamps, no NaN in JSON, `null` for “not measurable” — the same rules as every other file here.

## 6. Aggregation, and the rules that keep it honest

`outcomes.json` carries, per `(list, class, liq_tier, horizon, method_version, recorded)`: `n`, `n_ok`, `n_pending`,
`n_no_bar`, `n_stale`, `n_no_calendar`, `n_basis_drift`, the `sample` verdict, hit rate (share of excess > 0), mean and
median excess, mean return (gross and net), mean max adverse move, and a Newey-West t-statistic on the mean excess for
the overlapping windows (lag = h−1, capped at half the sample). Rows exist for every combination present, plus one per
class across tiers and one total per list — the card in phase 4 reads the class rows and the total.

Non-negotiables, encoded in the file rather than in a footnote:

1. **A minimum sample before a number is shown.** Under `n_ok = 30` the entry reads `insufficient` and the UI shows
   “not enough data yet”, exactly like the `Experimental – not validated` badge. A 71% hit rate on 14 picks is noise.
2. **`published` and `reconstructed` are never pooled.** See §7. Mixing them is how a track record lies.
3. **Every cell reports `n` next to it.** No bare percentages.
4. **No best-cell reporting.** The UI shows every class × horizon, not the one that looks good.
5. **The method version is a column.** A change to the engine starts a new row; it never edits the old one.

## 7. Backfill, so month one is not empty

The journal can be filled backwards without inventing anything: `python -m backend.calculate_signals --date 2025-12-01`
already re-runs the engine as of a past session using only data known then (that is how the backtest works). Running it
across past sessions and writing the same journal payload with `"recorded": "reconstructed"` gives 6–12 months of
evidence on day one.

What that backfill **is**: what the current method would have published on each of those dates.
What it **is not**: what the site actually published. It is a backtest in the shape of a track record, so it carries
`recorded: "reconstructed"`, is reported in its own rows, and is never summed with the live entries. The first live
entry is the day the step ships.

## 8. What the owner sees

**Shipped:** its own tab, **`/track-record`** ("Track record" in the nav and the ⌘K palette), rendering
`frontend/components/signals/TrackRecord.tsx` through `frontend/lib/tracker.ts`. It moved off the Signals tab because that
tab had become eleven screens long; the Signals tab now carries only a counts card (`TrackRecordLink.tsx`) — frozen
since, positions, readable columns — plus the `collecting · N of 4 columns readable` badge, so the caveat never leaves the
numbers it qualifies. It renders without data — a one-line note — so an empty deployment never looks broken.

- **“Track record”** with a horizon switcher (`1w` `1m` `3m` `1y`, a dot on the ones that are readable), a row per class
  and one total per list, each showing `n`, measured `n_ok`, the verdict and the Newey-West `t`. A cell below the
  minimum sample reads *“not enough data yet (7 of 30)”* — never a hit rate from seven names.
- A coverage line: *“first pick 2026-12-18 · 1 session · 31 picks — evaluated 1w 0/30 · …”* so nobody mistakes an empty
  column for a good one, plus a `collecting · 0 of 4 columns readable` chip.
- **“Tracked stocks”** — the frozen picks of the most recent sessions (up to five files, newest first, Opportunities
  before Strong bullish): entry date, entry price, the live close from the snapshot, change since picked (marked as *not
  a horizon*: no costs, no index leg), and one column per horizon holding the excess once the window is complete and
  `sessions so far / needed` until then. `adjusted` marks a pick whose stored entry price moved (basis drift),
  `reconstructed` marks backfill rows.
- **Positions / Every pick**: the table opens as *positions* — one row per stock per continuous spell — and can be
  switched to *picks*, the published name-days the aggregates use. Section 14 explains why both exist and what
  "Since picked" means in each.
- **Sorting**: every column of the tracked-stocks table is a sort, `Symbol`, `List`, `Picked`, `Entry`, `Now`,
  `Since picked` and the four horizons. A first click uses the column's natural direction (A→Z, list order, newest
  date, biggest number), a second click flips it, and a `default order` button returns to the reading order (newest
  session, Opportunities before Strong bullish, best score). Two rules make it honest: a pick that cannot be measured
  (`pending`, `no_bar`, `stale`, no live price) sorts **last in both directions** — it is unknown, not the worst — and
  ties fall back to the reading order so rows never shuffle between renders. The 60-row cap is applied *after* the
  sort, so sorting can reach the tail of the table.
- Tooltips carry the rest of the per-pick detail: exit date and close, gross return, index return, excess, worst close
  in the window, and the round-trip cost frozen at entry. **Not built yet:** the standalone drawer and the
  warning/liquidity facts per pick — they are in the journal, the card just does not open them yet.

The nav bar had to change to keep "Data monitor" reachable once this card existed: the bar now starts at `xl`, shows
short labels below 1700px (`Analysis`, `Breadth`, `Stock`, `Monitor`), drops the brand text below 1360px and the clock
below 1500px, and keeps the full labels in the tablet drawer.

## 9. When each column becomes readable

At ~75 picks a day and 250 sessions a year:

| horizon | meaningful after | why |
|---|---|---|
| 5 sessions | ~6 weeks | needs ~30 evaluated picks, i.e. about two non-overlapping weeks |
| 20 sessions | ~4 months | 30 evaluated picks × 20 sessions |
| 60 sessions | ~9 months | overlapping windows, so the effective n is smaller than it looks |
| 250 sessions | ~1.5 years | one year of picks, one year of waiting |

The reconstructed backfill (§7) is the only way to say something useful before then — and it must stay labelled.

## 10. Build plan

| phase | content | deliverable |
|---|---|---|
| 1 **(shipped)** | `backend/tracker.py` + `backend/calculate_tracker.py`, journal for `opportunities` and `strong`, outcome table, tests | `data/tracker/*.json`, workflow step |
| 2 | `shadow` and `risks` lists (the gate comparison and the inverted-signal check) | same files, three more rows |
| 3 | backfill command, labelled `reconstructed` | a year of evidence |
| 4 **(card shipped)** | the card on the Signals tab + per-pick drawer | visible answer |
| 5 | splits by tier, regime and entity type; calibration curve | research view |

Phase 1 is small: one pure module, one I/O module, one workflow line, and tests for the four things that break —
horizon alignment on the trading calendar, the frozen entry price, `no_bar` handling, and no-look-ahead at t+h.

## 11. What this deliberately does not do

- **No portfolio simulation.** No cash, no position sizing, no compounding. That is a different (and much easier to
  fool yourself with) artefact; `net_score` and `days_to_exit` already carry the per-name cost view.
- **No “the signal is validated” claim.** The tracker reports; §9 of `docs/SIGNALS.md` keeps its own bar for the badge,
  and passing the tracker's thresholds is necessary but not sufficient.
- **No retroactive editing.** A wrong entry is corrected by a new `erratum` entry that points at the original, never by
  rewriting the journal.

## 12. Decisions taken by the owner (2026-12-11)

1. **Headline list: the 25 published opportunities** — the list a reader could have acted on. `strong_bullish` is
   recorded alongside it as the second list, so “is the top of the ranking better than the rest?” stays answerable.
2. **Backfill: yes, labelled `reconstructed`** and reported in its own rows. It is built in phase 3, and it is never
   pooled with the live record (§6, rule 2).
3. **Horizons: 5 / 20 / 60 / 250 sessions.** No 10-session column; four columns, each stated in sessions.

## 13. What phase 1 shipped (and what it does not do yet)

| Shipped | Where |
|---|---|
| Freezing the published lists, with `entry_close`, `bench_close`, tier, gate reason, `net_score`, cost and warning codes | `backend/tracker.py::freeze_row` / `journal_payload`, `backend/calculate_tracker.py::build_journal` |
| Write-once journal: a second run on the same session returns `unchanged`, and a changed payload is refused, not applied | `calculate_tracker.py::save_journal` |
| Outcomes at 5/20/60/250 **benchmark sessions** with `pending` / `ok` / `no_bar` / `stale` / `no_calendar`, excess vs the frozen benchmark level, net of the 1.2.0 round-trip cost, worst close inside the window | `tracker.py::horizon_outcome` |
| Aggregates per (list, class, tier, horizon, method version, recorded) with `n`, every state counted, `insufficient` under 30 evaluated picks, Newey-West t-stat | `tracker.py::group_rows` / `_metrics` |
| Basis drift flagged from the frozen vs stored entry price, return kept on one basis | `tracker.py::pick_outcome` |
| Nightly step after the signals step, `continue-on-error` | `.github/workflows/daily_update.yml` |
| 23 tests: session alignment, missing bars, pending, `no_bar`, `stale`, no entry bar, frozen benchmark, costs, max adverse, basis drift, no-look-ahead (truncated history gives the same outcome), minimum sample, published≠reconstructed, coverage, write-once journal, end-to-end rebuild | `tests/test_tracker.py` |
| Data check: journal says what date it is, has a benchmark level, and every pick has a frozen entry price; group counts add up | `tools/check_data.py::check_tracker` |
| The card: horizon switcher, per-class rows with `n`, a coverage line, the tracked-stock table with the live mark and the four horizon columns | `frontend/components/signals/TrackRecord.tsx`, `frontend/lib/tracker.ts` |
| 1,414 node checks on the wording, the sorting rules and the real `data/tracker/*.json` shapes | `tools/test_tracker_logic.mjs` |
| Column sorting on the tracked-stocks table, unknown values last in both directions | `frontend/lib/tracker.ts::sortTracked` |
| Positions: 92 name-days → 31 positions (25 open, 6 closed), re-picks numbered, `left_list` exits priced from frozen closes | `backend/tracker.py::episodes`, `data/tracker/episodes.json` |
| The card's Positions / Every pick switch and the Status column | `frontend/components/signals/TrackRecord.tsx` |
| Data check: no stock open twice, every closed position has an exit, entry dates are journal days | `tools/check_data.py::check_tracker` |

Not built yet: the `shadow` and `risks` lists (phase 2), the `reconstructed` backfill (phase 3), the per-pick drawer
(phase 4, the table covers it for now), tier/regime splits (phase 5). Nor is there an erratum mechanism yet:
`save_journal` refuses to rewrite a frozen day, which is the safe half of the rule — the correction path is phase 2.

## 14. Re-picks, positions and exits

### A stock that is picked twice

The lists repeat: the three sessions 2026-12-18 .. 2026-12-22 published **92 name-days for 31 stocks** (23 of the 25
names carried from Friday to Monday, 21 of 25 from Monday to Tuesday). Both readings are true and they answer
different questions, so the tracker keeps both and never mixes them:

| view | unit | answers | where |
|---|---|---|---|
| **name-days** (`picks/`, the aggregates) | each published row | *does the published list work?* — every row is what the tab showed that day | `outcomes.json`, `picks/<day>.json` |
| **positions** (`episodes.json`) | each continuous spell on the list | *what would I be holding?* — you buy once, not once a day | the card's default view |

The 92-vs-31 gap is not cosmetic: a name that stays on the list for twenty sessions contributes twenty correlated
observations to a mean, which is why the aggregate carries a Newey-West t-stat and why the position count is the honest
`n` for a reader. The name-days are still the right sample for the rule's edge — they are simply not a portfolio.

**Rules (implemented in `backend/tracker.py::episodes`, derived every run, never edited):**

1. A position opens on the first journal day the stock appears on any tracked list, at that day's frozen close. Its
   5/20/60/250 clocks start there, not at the latest re-pick.
2. A repeat while it is still listed is the **same position**: `name_days` counts the rows, `sessions_listed` the days.
   There is no second entry price and no second cost.
3. It closes on the first journal day the stock is **absent** from every tracked list (`exit_reason: left_list`), at the
   frozen close of the last day it was listed. A journal day that does not exist closes nothing.
4. A later appearance is a **new, numbered** position with its own entry price, cost and clocks, and it points at the
   previous one (`previous`, `re_pick_after`). The card shows `#2 re-pick` with the first episode's ending.
5. Nothing is deleted: closed positions stay in `episodes.json` and in the record forever.

### "Since picked"

It is attached to the **position**, not to the row: `now / entry_close − 1`, where `entry_close` is the price frozen on
the session the stock *first* appeared. That is the one number a reader can act on, and it does not reset every time the
tab reprints the same name.

The return of the *second* signal — "what did reprinting A on 09/12 add?" — is a different question and lives in the
*picks* view, where each name-day is measured from its own entry. Two columns with the same heading would be how a table
lies to itself, so there are two views instead.

### When a stock keeps falling

The automatic rule already exists and needs no threshold: **the tab stops listing it, and the position closes**
(`left_list`, frozen exit price, `exit_return` / `exit_excess` recorded). A name that falls out of the top 25, loses its
bullish class, or fails the liquidity gate is therefore out of the reader's view — and the record says so, with the
close it left at. Note what `left_list` cannot distinguish: capped out by the 25-name limit, class downgrade and gate
failure all look the same in the journal, because only the 25 published rows are frozen. That is reported as one reason
rather than guessed.

What is **not** implemented, on purpose: stop-losses, trailing stops or "sell on a critical warning". Each of those is a
policy decision with a threshold nobody has chosen yet, and adding one would silently change what the record measures
(the same 5/20/60/250 columns would then describe a strategy, not the picks). When they are added, the rule is:

- the threshold is a `config.py` constant labelled *assumption — verify*, like the position size and the impact model;
- every closed position records `exit_reason` and the exit price, and the aggregates count `n` by reason, so a rule that
  fires constantly is visible instead of flattering the numbers;
- **fixed-horizon rows and policy-exit rows are never pooled** — the first answers "did the signal work", the second
  "did the exit rule help". The value of a stop can only be judged against the same picks held to the horizon.

Until then, the honest review signal is visible in the UI: an open position whose stock is no longer bullish in the live
snapshot is the next thing to leave the list, and its `Since picked` and `max adverse` are the numbers to look at.
