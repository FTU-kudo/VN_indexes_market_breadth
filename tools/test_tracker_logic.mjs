// tools/test_tracker_logic.mjs
// Pins the wording and the rules of the track-record card (frontend/lib/tracker.ts, compiled to /tmp/trackerout):
// a cell below the minimum sample must not print a hit rate, and pending / no-bar / stale picks must be described
// for what they are instead of being shown as 0 %.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
const T = createRequire(import.meta.url)("/tmp/trackerout/tracker.js");

let checks = 0;
const eq = (a, b, msg) => { assert.equal(a, b, msg); checks++; };
const ok = (v, msg) => { assert.ok(v, msg); checks++; };

// ---------------------------------------------------------------------------------------------- formatting
eq(T.signPct(0.0123), "+1.2%");
eq(T.signPct(-0.05), "-5.0%");
eq(T.signPct(0), "0.0%");
eq(T.signPct(null), "–");
eq(T.signPct(undefined), "–");
eq(T.signPct(Number.NaN), "–");
eq(T.signPct(0.12345, 2), "+12.35%");
ok(T.toneFor(0.01).includes("emerald"), "a gain is green");
ok(T.toneFor(-0.01).includes("rose"), "a loss is red");
ok(T.toneFor(0).includes("slate"), "zero is neither");
ok(T.toneFor(null).includes("slate"), "a missing number never gets a colour");

// ---------------------------------------------------------------------------------------------- the aggregate cell
const cell = (over) => ({
  list: "opportunities", signal: "strong_bullish", liq_tier: "all", method_version: "1.2.0", recorded: "published",
  horizon: "1w", n_basis_drift: 0, sessions: 5, n: 25, n_ok: 0, n_pending: 25, n_no_bar: 0, n_stale: 0,
  n_no_calendar: 0, sample: "insufficient", hit_rate: null, mean_excess: null, median_excess: null, mean_return: null,
  mean_return_net: null, mean_max_adverse: null, t_stat: null, ...over,
});

let c = T.aggregateCell(cell({}), 30);
eq(c.muted, true);
eq(c.text, "not enough data yet (0 of 30)");
ok(c.title.includes("25 pick(s)"), "the tooltip still reports n");
ok(c.title.includes("25 still filling"), "and how many are still pending");

c = T.aggregateCell(cell({ n: 31, n_ok: 31, n_pending: 0, sample: "ok", hit_rate: 0.4194, mean_excess: -0.0123, t_stat: -1.4 }), 30);
eq(c.muted, false);
eq(c.text, "42% beat the index · -1.2% avg");
ok(c.tone.includes("rose"), "negative mean excess is red even with a 42% hit rate");
ok(c.title.includes("0 still filling"), "no pending picks left");

c = T.aggregateCell(cell({ n: 30, n_ok: 30, n_pending: 0, n_no_bar: 2, n_stale: 1, sample: "ok", hit_rate: 0.5, mean_excess: 0.02 }), 30);
ok(c.text.startsWith("50% beat the index"), "the minimum sample is enough");
ok(c.title.includes("2 without a bar"), "no_bar is reported in the tooltip, not hidden");

c = T.aggregateCell(null, 30);
eq(c.text, "–");
ok(c.muted, "a missing group prints a dash, never 0");

// ---------------------------------------------------------------------------------------------- rows and totals
const groups = [
  cell({ signal: "bullish", n: 19, n_ok: 19, n_pending: 0, sample: "ok", hit_rate: 0.52, mean_excess: 0.01 }),
  cell({ signal: "strong_bullish", n: 6, n_pending: 6, n_ok: 0 }),
  cell({ signal: "all", n: 25, n_ok: 19, n_pending: 6 }),
  cell({ signal: "bullish", liq_tier: "L1", n: 4 }),
  cell({ list: "strong", signal: "all", n: 6 }),
  cell({ recorded: "reconstructed", n: 99 }),
  cell({ horizon: "1m", signal: "bullish", n: 12 }),
];
const classes = T.classRows(groups, "opportunities", "1w");
eq(classes.length, 2, "class rows only: no tier rows, no total, no other list, no other horizon");
eq(classes[0].signal, "bullish", "sorted by n, biggest first");
eq(classes[0].recorded, "published", "published and reconstructed never share a row");

const total = T.totalRow(groups, "opportunities", "1w");
eq(total.signal, "all"); eq(total.liq_tier, "all"); eq(total.n, 25);
eq(T.totalRow(groups, "opportunities", "1y"), null);
const recon = T.classRows(groups, "opportunities", "1w", "reconstructed");
eq(recon.length, 1, "the reconstructed row is reachable, but on its own");
eq(recon[0].recorded, "reconstructed");

// ---------------------------------------------------------------------------------------------- coverage line
let line = T.coverageLine({ sessions: 1, first_date: "2026-12-18", last_date: "2026-12-18", picks: 31, published: 31,
  reconstructed: 0, evaluated: { "1w": 0, "1m": 0, "3m": 0, "1y": 0 } }, 30);
eq(line, "first pick 2026-12-18 · 1 session · 31 picks — evaluated 1w 0/30 · 1m 0/30 · 3m 0/30 · 1y 0/30");
line = T.coverageLine({ sessions: 250, first_date: "2026-01-05", last_date: "2026-12-18", picks: 7750, published: 7600,
  reconstructed: 150, evaluated: { "1w": 7700, "1m": 6000, "3m": 2000, "1y": 40 } }, 30);
ok(line.includes("150 reconstructed"), "the backfill is named in the coverage line");
eq(T.coverageLine(undefined, 30), "No journal yet — the nightly step writes it after the next signals run.");
eq(T.coverageLine({ sessions: 1, first_date: "2026-12-18", last_date: "2026-12-18", picks: 1, published: 1, reconstructed: 0,
  evaluated: { "1w": 0, "1m": 0, "3m": 0, "1y": 0 } }, 30).includes("1 pick —"), true, "singular pick");

// ---------------------------------------------------------------------------------------------- per-pick states
const o = (over) => ({ sessions: 5, state: "ok", exit_date: null, exit_close: null, sessions_elapsed: null, return: null,
  return_net: null, bench_return: null, excess: null, excess_net: null, max_adverse: null, reason: null, last_bar: null,
  sessions_since_last_bar: null, ...over });

eq(T.progressText(o({ state: "pending", sessions: 5, sessions_elapsed: 2 })), "2 of 5 sessions");
eq(T.progressText(o({ state: "no_bar", reason: "no_bar_at_horizon", last_bar: "2026-12-10" })), "no bar on exit (last 2026-12-10)");
eq(T.progressText(o({ state: "no_bar", reason: "no_entry_price" })), "no entry bar");
eq(T.progressText(o({ state: "stale" })), "unchanged close over a week");
eq(T.progressText(o({ state: "no_calendar" })), "not a session");
eq(T.progressText(o({ state: "ok", excess: 0.0412 })), "+4.1% vs index");
eq(T.progressText(undefined), "–");
for (const s of ["ok", "pending", "no_bar", "stale", "no_calendar"]) ok(T.STATE_LABEL[s].length > 0, `state ${s} has a label`);

ok(Math.abs(T.sincePicked({ entry_close: 15 }, 16.5) - 0.1) < 1e-12, "16.5 against a 15.00 entry is +10%");
eq(T.sincePicked({ entry_close: 15 }, null), null);
eq(T.sincePicked({ entry_close: null }, 16), null);
eq(T.sincePicked({ entry_close: 0 }, 16), null);

// ---------------------------------------------------------------------------------------------- ordering
const picks = [
  { symbol: "ZZZ", list: "strong", entry_date: "2026-12-18", score: 80 },
  { symbol: "ABB", list: "opportunities", entry_date: "2026-12-18", score: 79 },
  { symbol: "ABC", list: "opportunities", entry_date: "2026-12-18", score: 60 },
  { symbol: "OLD", list: "strong", entry_date: "2026-12-17", score: 90 },
];
eq(T.sortPicks(picks).map((p) => p.symbol).join(","), "ABB,ABC,ZZZ,OLD", "newest day first, opportunities first, then score");

// ---------------------------------------------------------------------------------------------- what is readable
eq(T.readableHorizons({ sessions: 3, first_date: null, last_date: null, picks: 90, published: 90, reconstructed: 0,
  evaluated: { "1w": 31, "1m": 0, "3m": 0, "1y": 0 } }, 30).join(","), "1w");
eq(T.readableHorizons(undefined, 30).length, 0);

// ---------------------------------------------------------------------------------------------- the real file, if present
try {
  const real = JSON.parse(readFileSync(new URL("../data/tracker/outcomes.json", import.meta.url), "utf8"));
  ok(Array.isArray(real.days) && real.days.length > 0, "outcomes.json lists its journal days");
  ok(typeof real.min_sample === "number", "outcomes.json carries the minimum sample");
  ok(real.groups.length > 0, "outcomes.json has aggregate rows");
  for (const g of real.groups) {
    for (const k of ["list", "signal", "liq_tier", "horizon", "recorded", "method_version", "n", "n_ok", "n_pending",
      "n_no_bar", "n_stale", "n_no_calendar", "sample", "hit_rate"]) {
      ok(k in g, `group row has ${k}`);
    }
    eq(g.n, g.n_ok + g.n_pending + g.n_no_bar + g.n_stale + g.n_no_calendar, `states add up for ${g.list}/${g.horizon}`);
    if (g.sample !== "ok") eq(g.hit_rate, null, "a cell below the minimum sample prints no hit rate");
    if (g.sample === "ok") ok(g.hit_rate !== null && g.n_ok >= real.min_sample, "a printed hit rate has the sample behind it");
    ok(T.HORIZONS.includes(g.horizon), `known horizon ${g.horizon}`);
  }
  for (const [list, cov] of Object.entries(real.coverage)) {
    for (const h of T.HORIZONS) ok((cov.evaluated[h] ?? 0) <= cov.picks, `${list} ${h}: evaluated never exceeds picks`);
  }
  const first = real.days[0];
  const day = JSON.parse(readFileSync(new URL(`../data/tracker/picks/${first}.json`, import.meta.url), "utf8"));
  ok(day.picks.length > 0, "the picks file has rows");
  for (const p of day.picks) {
    for (const k of ["list", "as_of", "symbol", "entry_date", "entry_close", "horizons", "recorded"]) ok(k in p, `pick has ${k}`);
    for (const h of T.HORIZONS) eq(p.horizons[h].sessions, real.horizons[h], `${p.symbol} ${h} uses the configured horizon`);
  }
  ok(day.picks.every((p) => p.recorded === "published"), "the live journal is labelled published");
} catch (e) {
  if (e?.code !== "ENOENT") throw e;
  console.log("  (no data/tracker yet — file checks skipped)");
}

console.log(`tracker logic: ${checks} checks passed`);
