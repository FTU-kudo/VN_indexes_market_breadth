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

// ---------------------------------------------------------------------------------------------- sorting
const OK = (x) => ({ state: "ok", sessions: 5, excess: x, return: x, return_net: x, bench_return: 0, excess_net: x,
  max_adverse: -0.01, exit_date: "2026-12-30", exit_close: 10, sessions_elapsed: 5, reason: null, last_bar: null,
  sessions_since_last_bar: null });
const PEND = (sessions) => ({ state: "pending", sessions, excess: null, return: null, return_net: null, bench_return: null,
  excess_net: null, max_adverse: null, exit_date: null, exit_close: null, sessions_elapsed: 1, reason: null, last_bar: null,
  sessions_since_last_bar: null });
const NOBAR = { state: "no_bar", sessions: 5, excess: null, return: null, return_net: null, bench_return: null,
  excess_net: null, max_adverse: null, exit_date: null, exit_close: null, sessions_elapsed: 5, reason: "no_bar_at_horizon",
  last_bar: "2026-12-22", sessions_since_last_bar: 3 };

const mk = (symbol, over = {}) => ({
  symbol, list: "opportunities", entry_date: "2026-12-21", entry_close: 10, score: 70, as_of: "2026-12-21",
  signal: "bullish", liq_tier: "L2", net_score: 65, method_version: "1.2.0", recorded: "published",
  stored_entry_close: 10, basis_drift: false, cost_bps: 30, bench_entry: 1600,
  horizons: { "1w": OK(0.02), "1m": PEND(20), "3m": PEND(60), "1y": PEND(250) },
  ...over,
});
const book = [
  mk("ZZZ", { entry_close: 10 }),                                     // now 11 -> +10%
  mk("AAA", { entry_close: 12.5 }),                                   // now 11 -> -12%
  mk("MID", { entry_close: null }),                                   // no entry price
  mk("EAR", { entry_date: "2026-12-18" }),
  mk("STR", { list: "strong", score: 90 }),
];
const closes = new Map([["ZZZ", 11], ["AAA", 11], ["MID", 13]]);
const names = (rows) => rows.map((r) => r.symbol);
const sym = (rows) => names(rows).join(",");
const by = (key, dir) => sym(T.sortTracked(book, key, dir, closes));

eq(by("symbol", "asc"), "AAA,EAR,MID,STR,ZZZ");
eq(by("symbol", "desc"), "ZZZ,STR,MID,EAR,AAA");
eq(names(T.sortTracked(book, "list", "asc", closes)).pop(), "STR", "list order: Opportunities before Strong bullish");
eq(names(T.sortTracked(book, "list", "desc", closes))[0], "STR", "list desc starts with Strong bullish");
eq(names(T.sortTracked(book, "picked", "desc", closes)).indexOf("EAR"), 4, "newest session first when sorting by date desc");
eq(names(T.sortTracked(book, "picked", "asc", closes))[0], "EAR");
eq(by("entry", "desc"), "AAA,ZZZ,STR,EAR,MID",
  "a pick with no entry price sinks to the bottom; the three at 10.00 keep the reading order");
eq(by("entry", "asc"), "ZZZ,STR,EAR,AAA,MID", "... and stays at the bottom when the direction flips");
eq(names(T.sortTracked(book, "now", "desc", closes))[0], "MID", "MID has a live price (13) even though its entry price is missing");
eq(names(T.sortTracked(book, "now", "asc", closes)).slice(-2).sort().join(","), "EAR,STR",
  "picks with no live price are last in both directions");

// Since picked: ZZZ +10 %, AAA -12 %, and three with nothing to compute (no entry price or no live price)
eq(names(T.sortTracked(book, "since", "desc", closes))[0], "ZZZ", "the biggest live mark leads");
eq(names(T.sortTracked(book, "since", "desc", closes))[1], "AAA", "-12 % is second, not pushed to the bottom");
eq(names(T.sortTracked(book, "since", "asc", closes))[0], "AAA", "ascending puts the worst first");
eq(names(T.sortTracked(book, "since", "asc", closes)).slice(2).sort().join(","), "EAR,MID,STR",
  "the three without a live mark are last when ascending ...");
eq(names(T.sortTracked(book, "since", "desc", closes)).slice(2).sort().join(","), "EAR,MID,STR",
  "... and last when descending");

// The horizon columns: measured first, pending / no-bar last in BOTH directions
const withStates = [
  mk("LOSS", { horizons: { "1w": OK(-0.05), "1m": PEND(20), "3m": PEND(60), "1y": PEND(250) } }),
  mk("WIN", { horizons: { "1w": OK(0.08), "1m": PEND(20), "3m": PEND(60), "1y": PEND(250) } }),
  mk("PEND", { horizons: { "1w": PEND(5), "1m": PEND(20), "3m": PEND(60), "1y": PEND(250) } }),
  mk("GONE", { horizons: { "1w": NOBAR, "1m": PEND(20), "3m": PEND(60), "1y": PEND(250) } }),
];
const h1 = names(T.sortTracked(withStates, "1w", "desc", closes));
eq(h1.slice(0, 2).join(","), "WIN,LOSS", "descending: the best excess first");
ok(h1.slice(2).includes("PEND") && h1.slice(2).includes("GONE"), "unmeasured picks come after the measured ones");
const h2 = names(T.sortTracked(withStates, "1w", "asc", closes));
eq(h2.slice(0, 2).join(","), "LOSS,WIN");
ok(h2.slice(2).includes("PEND") && h2.slice(2).includes("GONE"), "and they are still last when the direction flips");
eq(names(T.sortTracked(withStates, "1m", "desc", closes)).length, 4, "a horizon with no measured pick is still a valid sort");
eq(names(T.sortTracked(withStates, "1m", "desc", closes)).join(","), "GONE,LOSS,PEND,WIN",
  "with nothing measured the tiebreaker decides - same day, list and score, so by symbol, never randomly");

// Ties never reshuffle: the default reading order breaks them
const tie = [mk("B1", { entry_date: "2026-12-18" }), mk("A1", { entry_date: "2026-12-21" })];
eq(sym(T.sortTracked(tie, "1w", "desc", closes)), "A1,B1", "equal excess -> newest session first, as in the default order");
eq(sym(T.sortPicks(tie)), "A1,B1", "the default order is the tiebreaker itself");

// Clicking: same column flips, a new column starts in its natural direction
eq(T.nextSort(null, "symbol").dir, "asc");
eq(T.nextSort(null, "since").dir, "desc");
eq(T.nextSort({ key: "symbol", dir: "asc" }, "symbol").dir, "desc");
eq(T.nextSort({ key: "symbol", dir: "desc" }, "1m").dir, "desc");
eq(T.nextSort({ key: "1m", dir: "desc" }, "1m").dir, "asc");
for (const k of ["symbol", "list", "picked", "entry", "now", "since", ...T.HORIZONS]) {
  ok(typeof T.SORT_LABEL[k] === "string" && T.SORT_START[k], `sort key ${k} has a label and a start direction`);
  ok(T.sortHint(k, "VNINDEX").length > 10, `sort key ${k} explains itself`);
}
ok(T.sortHint("1m", "VNINDEX").includes("always go last"), "the horizon hint states the unmeasured rule");
ok(T.sortHint("since", "VNINDEX").includes("go last"), "the live-mark hint states the missing-price rule");

// The table caps rows AFTER sorting, so a sort can reach the tail of the list
const many = Array.from({ length: 80 }, (_, i) => mk(`S${String(i).padStart(2, "0")}`,
  { horizons: { "1w": OK(i / 1000), "1m": PEND(20), "3m": PEND(60), "1y": PEND(250) } }));
const ranked = T.sortTracked(many, "1w", "desc", closes).slice(0, 60);
eq(ranked.length, 60);
eq(ranked[0].symbol, "S79", "the first row is the best excess, not the newest pick");
ok(!ranked.some((r) => r.symbol === "S00"), "the weakest pick is outside the first 60 - proof the cap follows the sort");

// ---------------------------------------------------------------------------------------------- positions
const EP = (over = {}) => ({
  id: "ABC-2026-12-18", symbol: "ABC", episode_number: 1, entry_list: "opportunities", lists: ["opportunities"],
  entry_date: "2026-12-18", entry_close: 10, entry_signal: "bullish", entry_score: 70, liq_tier: "L2", cost_bps: 40,
  method_version: "1.2.0", recorded: "published", basis_drift: false, sessions_listed: 2, name_days: 2,
  first_listed: "2026-12-18", last_listed: "2026-12-21", last_close: 9.5, status: "open", exit_reason: null,
  exit_date: null, exit_close: null, exit_return: null, exit_excess: null, sessions_held: 2, re_pick_after: null,
  previous: null, horizons: { "1w": OK(0.01), "1m": PEND(20), "3m": PEND(60), "1y": PEND(250) }, ...over,
});

let row = T.episodeRow(EP());
eq(row.list, "opportunities", "the list a position shows is the one it was entered on");
eq(row.entry_date, "2026-12-18");
eq(row.entry_close, 10);
eq(row.score, 70);
eq(row.horizons["1w"].excess, 0.01, "the position carries the first pick's clocks, not the last one's");

eq(T.positionStatus(EP()).text, "open · 2 sessions");
eq(T.positionStatus(EP({ sessions_listed: 1 })).text, "open · 1 session");
ok(T.positionStatus(EP()).title.includes("stays open"), "an open position says when it closes");
const closed = EP({ status: "closed", exit_reason: "left_list", exit_date: "2026-12-21", exit_close: 9.5,
  exit_return: -0.05, exit_excess: -0.03 });
eq(T.positionStatus(closed).text, "closed · left the list");
ok(T.positionStatus(closed).title.includes("-5.0%"), "the tooltip carries the close-to-close outcome");
ok(T.positionStatus(closed).title.includes("vs the index"), "... and the excess");
eq(T.positionStatus(closed).text.includes("2 sessions"), false, "the closed cell says why, not how long");

eq(T.rePickText(EP()), null, "a first appearance is not a re-pick");
const again = EP({ episode_number: 2, re_pick_after: 3,
  previous: { id: "ABC-2026-12-18", exit_date: "2026-12-19", exit_reason: "left_list", exit_return: -0.02 } });
eq(T.rePickText(again).text, "#2 re-pick");
ok(T.rePickText(again).title.includes("after 3 sessions"));
ok(T.rePickText(again).title.includes("2026-12-19"), "the tooltip names when the first episode ended");

// Positions sort exactly like picks: on the episode's own entry date, price and clocks
const pos = [
  EP({ symbol: "BBB", entry_close: 10, entry_date: "2026-12-18" }),
  EP({ symbol: "AAA", entry_close: 20, entry_date: "2026-12-21" }),
  EP({ symbol: "CCC", entry_close: 15, entry_date: "2026-12-19",
       horizons: { "1w": PEND(5), "1m": PEND(20), "3m": PEND(60), "1y": PEND(250) } }),
].map(T.episodeRow);
eq(sym(T.sortTracked(pos, "entry", "desc", closes)), "AAA,CCC,BBB");
eq(sym(T.sortTracked(pos, "picked", "desc", closes)), "AAA,CCC,BBB");
eq(sym(T.sortTracked(pos, "1w", "desc", closes)), "AAA,BBB,CCC",
  "measured first (tied here, so the reading order decides), the pending position last when sorting descending");
eq(sym(T.sortTracked(pos, "1w", "asc", closes)), "AAA,BBB,CCC",
  "... and the pending one stays last when the direction flips");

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
  try {
    const eps = JSON.parse(readFileSync(new URL("../data/tracker/episodes.json", import.meta.url), "utf8"));
    const rowsE = eps.episodes;
    eq(eps.counts.episodes, rowsE.length, "episode count matches the rows");
    eq(eps.counts.open + eps.counts.closed, rowsE.length);
    ok(eps.counts.name_days >= eps.counts.listed_sessions, "name-days >= listed sessions (two lists on one day)");
    const open = rowsE.filter((e) => e.status === "open").map((e) => e.symbol);
    eq(open.length, new Set(open).size, "a stock cannot be open twice at the same time");
    for (const e of rowsE.filter((x) => x.status === "closed")) {
      ok(e.exit_date && e.exit_close !== null && e.exit_return !== null, `${e.symbol}: a closed position has an exit`);
    }
    for (const e of rowsE) {
      ok(e.sessions_listed >= 1 && e.name_days >= e.sessions_listed, `${e.symbol}: listing counts add up`);
      ok(T.HORIZONS.every((h) => e.horizons[h] && e.horizons[h].sessions === real.horizons[h]),
        `${e.symbol}: the position uses the configured horizons`);
      if (e.episode_number > 1) ok(e.previous && e.previous.id, `${e.symbol}: a re-pick points at the first episode`);
    }
  } catch (e) {
    if (e?.code !== "ENOENT") throw e;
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
