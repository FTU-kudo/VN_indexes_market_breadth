// frontend/lib/tracker.ts
/**
 * Reading the track record (docs/TRACKER.md) without inventing a number.
 *
 * `data/tracker/outcomes.json` holds the aggregates; `data/tracker/picks/<day>.json` holds what happened to the picks
 * published that day. Everything here is pure so `tools/test_tracker_logic.mjs` can pin the wording and the rules:
 * a cell below the minimum sample prints "not enough data yet", never a hit rate, and a `pending` / `no_bar` / `stale`
 * pick is described for what it is instead of being shown as 0 %.
 */

export type TrackerHorizon = "1w" | "1m" | "3m" | "1y";
export type TrackerState = "ok" | "pending" | "no_bar" | "stale" | "no_calendar";

export type TrackerOutcome = {
  sessions: number;
  state: TrackerState;
  exit_date: string | null;
  exit_close: number | null;
  sessions_elapsed: number | null;
  return: number | null;
  return_net: number | null;
  bench_return: number | null;
  excess: number | null;
  excess_net: number | null;
  max_adverse: number | null;
  reason: string | null;
  last_bar: string | null;
  sessions_since_last_bar: number | null;
};

export type TrackedPick = {
  list: string;
  as_of: string;
  symbol: string;
  signal: string | null;
  liq_tier: string | null;
  score: number | null;
  net_score: number | null;
  method_version: string;
  recorded: "published" | "reconstructed";
  entry_date: string;
  entry_close: number | null;
  stored_entry_close: number | null;
  basis_drift: boolean | null;
  cost_bps: number | null;
  bench_entry: number | null;
  horizons: Record<TrackerHorizon, TrackerOutcome>;
};

export type TrackGroup = {
  list: string;
  signal: string;
  liq_tier: string;
  method_version: string;
  recorded: "published" | "reconstructed";
  horizon: TrackerHorizon;
  n_basis_drift: number;
  sessions: number;
  n: number;
  n_ok: number;
  n_pending: number;
  n_no_bar: number;
  n_stale: number;
  n_no_calendar: number;
  sample: "ok" | "insufficient";
  hit_rate: number | null;
  mean_excess: number | null;
  median_excess: number | null;
  mean_return: number | null;
  mean_return_net: number | null;
  mean_max_adverse: number | null;
  t_stat: number | null;
};

export type TrackerCoverage = {
  sessions: number;
  first_date: string | null;
  last_date: string | null;
  picks: number;
  published: number;
  reconstructed: number;
  evaluated: Record<TrackerHorizon, number>;
};

export type TrackerOutcomes = {
  as_of: string;
  days: string[];
  benchmark: string;
  horizons: Record<TrackerHorizon, number>;
  min_sample: number;
  method_versions: string[];
  coverage: Record<string, TrackerCoverage>;
  groups: TrackGroup[];
};

export type TrackerDay = { as_of: string; picks: TrackedPick[] };

export const HORIZONS: TrackerHorizon[] = ["1w", "1m", "3m", "1y"];
export const HORIZON_LABEL: Record<TrackerHorizon, string> = { "1w": "1 week", "1m": "1 month", "3m": "3 months", "1y": "1 year" };
export const LIST_LABEL: Record<string, string> = { opportunities: "Opportunities", strong: "Strong bullish", shadow: "Gate-capped", risks: "Risks" };
export const STATE_LABEL: Record<TrackerState, string> = {
  ok: "measured",
  pending: "pending",
  no_bar: "no bar",
  stale: "stale print",
  no_calendar: "off-calendar",
};

/** One cell of the aggregate table: a number only when the sample allows it. */
export type TrackCell = { text: string; title: string; tone: string; muted: boolean };

const TONE_UP = "text-emerald-600 dark:text-emerald-400";
const TONE_DOWN = "text-rose-600 dark:text-rose-400";
const TONE_MUTED = "text-slate-500";

export function signPct(v: number | null | undefined, d = 1): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "–";
  return `${v > 0 ? "+" : ""}${(v * 100).toFixed(d)}%`;
}

export function toneFor(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v) || v === 0) return TONE_MUTED;
  return v > 0 ? TONE_UP : TONE_DOWN;
}

/** The headline cell for one list/class at one horizon. */
export function aggregateCell(group: TrackGroup | null | undefined, minSample: number): TrackCell {
  if (!group) return { text: "–", title: "This list has no picks at this horizon yet", tone: TONE_MUTED, muted: true };
  const title =
    `${group.n} pick(s): ${group.n_ok} measured, ${group.n_pending} still filling, ${group.n_no_bar} without a bar on the ` +
    `horizon session, ${group.n_stale} with an unchanged close (a non-trade, not 0%).` +
    (group.n_basis_drift ? ` ${group.n_basis_drift} flagged basis_drift (an adjustment rewrote the stored entry price).` : "");
  if (group.sample !== "ok" || group.hit_rate === null) {
    return { text: `not enough data yet (${group.n_ok} of ${minSample})`, title, tone: TONE_MUTED, muted: true };
  }
  return { text: `${Math.round(group.hit_rate * 100)}% beat the index · ${signPct(group.mean_excess, 1)} avg`, title, tone: toneFor(group.mean_excess), muted: false };
}

/** The class rows the card reads: one per class across tiers, never the fine tier rows. */
export function classRows(groups: TrackGroup[], list: string, horizon: TrackerHorizon, recorded = "published"): TrackGroup[] {
  return groups
    .filter((g) => g.list === list && g.horizon === horizon && g.recorded === recorded && g.liq_tier === "all" && g.signal !== "all")
    .sort((a, b) => b.n - a.n || a.signal.localeCompare(b.signal));
}

export function totalRow(groups: TrackGroup[], list: string, horizon: TrackerHorizon, recorded = "published"): TrackGroup | null {
  return groups.find((g) => g.list === list && g.horizon === horizon && g.recorded === recorded && g.liq_tier === "all" && g.signal === "all") ?? null;
}

/** "first pick 2026-12-18 · 1 session · 31 picks · 1w 0/30 evaluated" — so an empty column is never mistaken for a good one. */
export function coverageLine(cov: TrackerCoverage | undefined, minSample: number): string {
  if (!cov) return "No journal yet — the nightly step writes it after the next signals run.";
  const parts = [
    cov.first_date ? `first pick ${cov.first_date}` : "no picks yet",
    `${cov.sessions} session${cov.sessions === 1 ? "" : "s"}`,
    `${cov.picks} pick${cov.picks === 1 ? "" : "s"}`,
  ];
  if (cov.reconstructed > 0) parts.push(`${cov.reconstructed} reconstructed`);
  const ev = HORIZONS.map((h) => `${h} ${cov.evaluated[h] ?? 0}/${minSample}`).join(" · ");
  return `${parts.join(" · ")} — evaluated ${ev}`;
}

/** A pending pick still needs sessions; say how many instead of showing 0 %. */
export function progressText(o: TrackerOutcome | undefined): string {
  if (!o) return "–";
  switch (o.state) {
    case "pending":
      return `${o.sessions_elapsed ?? 0} of ${o.sessions} sessions`;
    case "no_bar":
      return o.reason === "no_entry_price"
        ? "no entry bar"
        : `no bar on exit${o.last_bar ? ` (last ${o.last_bar})` : ""}`;
    case "stale":
      return "unchanged close over a week";
    case "no_calendar":
      return "not a session";
    default:
      return `${signPct(o.excess, 1)} vs index`;
  }
}

/** Change since the pick was published, from the live snapshot. Not a horizon: no costs, no index leg. */
export function sincePicked(pick: TrackedPick, current: number | null | undefined): number | null {
  if (pick.entry_close === null || current === null || current === undefined || pick.entry_close === 0) return null;
  return current / pick.entry_close - 1;
}

/** Newest first, Opportunities before Strong bullish, then by score — the order the record is read in. */
export function sortPicks(picks: TrackedPick[]): TrackedPick[] {
  const order = Object.keys(LIST_LABEL);
  return [...picks].sort(
    (a, b) =>
      b.entry_date.localeCompare(a.entry_date) ||
      (order.indexOf(a.list) - order.indexOf(b.list)) ||
      (b.score ?? -1) - (a.score ?? -1) ||
      a.symbol.localeCompare(b.symbol),
  );
}

/** How many of the four columns can be read at all today. */
export function readableHorizons(cov: TrackerCoverage | undefined, minSample: number): TrackerHorizon[] {
  if (!cov) return [];
  return HORIZONS.filter((h) => (cov.evaluated[h] ?? 0) >= minSample);
}
