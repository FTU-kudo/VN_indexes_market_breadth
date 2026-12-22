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

/**
 * One position: a stock's continuous spell on the published lists. Derived in `backend/tracker.py::episodes` from the
 * same name-days as `picks/`, so a name that stays on the list for three weeks is one row here and 15 rows there.
 */
export type Episode = {
  id: string;
  symbol: string;
  episode_number: number;
  entry_list: string;
  lists: string[];
  entry_date: string;
  entry_close: number | null;
  entry_signal: string | null;
  entry_score: number | null;
  liq_tier: string | null;
  cost_bps: number | null;
  method_version: string;
  recorded: "published" | "reconstructed";
  basis_drift: boolean | null;
  sessions_listed: number;
  name_days: number;
  first_listed: string;
  last_listed: string;
  last_close: number | null;
  status: "open" | "closed";
  exit_reason: string | null;
  exit_date: string | null;
  exit_close: number | null;
  exit_return: number | null;
  exit_excess: number | null;
  sessions_held: number | null;
  re_pick_after: number | null;
  previous: { id: string; exit_date: string; exit_reason: string; exit_return: number | null } | null;
  horizons: Record<TrackerHorizon, TrackerOutcome>;
};

export type EpisodesFile = {
  as_of: string;
  benchmark: string;
  horizons: Record<TrackerHorizon, number>;
  counts: { episodes: number; open: number; closed: number; re_picks: number; name_days: number; listed_sessions: number };
  episodes: Episode[];
};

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
export function sincePicked(pick: { entry_close: number | null }, current: number | null | undefined): number | null {
  if (pick.entry_close === null || current === null || current === undefined || pick.entry_close === 0) return null;
  return current / pick.entry_close - 1;
}

/** Everything a column needs to sort on, whether it came from a name-day or from a position. */
export type Sortable = {
  symbol: string;
  list: string;
  entry_date: string;
  entry_close: number | null;
  score: number | null;
  horizons: Record<TrackerHorizon, TrackerOutcome>;
};

export type TrackRow = Sortable & { pick?: TrackedPick; episode?: Episode };

/** A name-day as a table row: the pick's own entry price and its own 5/20/60/250 clocks. */
export const pickRow = (p: TrackedPick): TrackRow => ({
  symbol: p.symbol, list: p.list, entry_date: p.entry_date, entry_close: p.entry_close, score: p.score,
  horizons: p.horizons, pick: p,
});

/** A position as a table row: the *first* pick's entry price and clocks, so the header dates stay trustworthy. */
export const episodeRow = (e: Episode): TrackRow => ({
  symbol: e.symbol, list: e.entry_list, entry_date: e.entry_date, entry_close: e.entry_close, score: e.entry_score,
  horizons: e.horizons, episode: e,
});

/** "open · 3 sessions" / "closed · left the list · −1.7 %" — the position's state, never a silent disappearance. */
export function positionStatus(e: Episode): { text: string; title: string } {
  const n = `${e.sessions_listed} session${e.sessions_listed === 1 ? "" : "s"}`;
  if (e.status === "open") {
    return { text: `open · ${n}`, title: `Listed on ${n} so far (${e.first_listed} → ${e.last_listed}). It stays open until the tab stops listing it.` };
  }
  const why = e.exit_reason === "left_list" ? "left the list" : (e.exit_reason ?? "closed");
  const at = e.exit_date ? ` on ${e.exit_date}` : "";
  return {
    text: `closed · ${why}`,
    title: `Held ${n}, ${why}${at} at ${e.exit_close ?? "–"}. Close-to-close on the frozen prices: ${signPct(e.exit_return, 1)}`
      + (e.exit_excess === null ? "" : `, ${signPct(e.exit_excess, 1)} vs the index`) + " (no cost applied).",
  };
}

/** "#2 re-pick" with the first episode's ending in the tooltip; null for a first appearance. */
export function rePickText(e: Episode): { text: string; title: string } | null {
  if (e.episode_number <= 1 || !e.previous) return null;
  const gap = e.re_pick_after === null ? "" : ` after ${e.re_pick_after} session${e.re_pick_after === 1 ? "" : "s"}`;
  return {
    text: `#${e.episode_number} re-pick`,
    title: `Picked, dropped and picked again${gap}. The first episode ended ${e.previous.exit_date} `
      + `(${e.previous.exit_reason === "left_list" ? "left the list" : e.previous.exit_reason}) at ${signPct(e.previous.exit_return, 1)}.`,
  };
}

export type TrackSortKey = "symbol" | "list" | "picked" | "entry" | "now" | "since" | TrackerHorizon;
export type SortDir = "asc" | "desc";
export type TrackSort = { key: TrackSortKey; dir: SortDir };

/** The direction a column starts in when it is first clicked: A→Z and list order for text, biggest/newest first for numbers. */
export const SORT_START: Record<TrackSortKey, SortDir> = {
  symbol: "asc", list: "asc", picked: "desc", entry: "desc", now: "desc", since: "desc",
  "1w": "desc", "1m": "desc", "3m": "desc", "1y": "desc",
};

export const SORT_LABEL: Record<TrackSortKey, string> = {
  symbol: "Symbol", list: "List", picked: "Picked", entry: "Entry", now: "Now", since: "Since picked",
  "1w": "1w", "1m": "1m", "3m": "3m", "1y": "1y",
};

const LIST_ORDER = Object.keys(LIST_LABEL);

/** The default reading order: newest session first, Opportunities before Strong bullish, then by score. */
export function defaultOrder(a: Sortable, b: Sortable): number {
  return (
    b.entry_date.localeCompare(a.entry_date) ||
    LIST_ORDER.indexOf(a.list) - LIST_ORDER.indexOf(b.list) ||
    (b.score ?? -1) - (a.score ?? -1) ||
    a.symbol.localeCompare(b.symbol)
  );
}

export function sortPicks(picks: TrackedPick[]): TrackedPick[] {
  return [...picks].sort(defaultOrder);
}

/**
 * The value a column sorts on. `null` means "not measurable yet", and it always sorts **last** in both directions:
 * a pick whose 1-month window is still filling is not the worst performer, it is simply unknown. That is the same rule
 * the aggregate cells follow when they refuse to print a hit rate.
 */
export function sortValue(p: Sortable, key: TrackSortKey, current: Map<string, number | null>): number | string | null {
  switch (key) {
    case "symbol":
      return p.symbol;
    case "list":
      return LIST_ORDER.indexOf(p.list);
    case "picked":
      return p.entry_date;
    case "entry":
      return p.entry_close;
    case "now":
      return current.get(p.symbol) ?? null;
    case "since":
      return sincePicked(p, current.get(p.symbol) ?? null);
    default: {
      const o = p.horizons[key];
      return o && o.state === "ok" && o.excess !== null ? o.excess : null;
    }
  }
}

/** Click a column: same column flips direction, a new column starts in its natural direction. */
export function nextSort(current: TrackSort | null, key: TrackSortKey): TrackSort {
  if (current && current.key === key) return { key, dir: current.dir === "asc" ? "desc" : "asc" };
  return { key, dir: SORT_START[key] };
}

export function sortTracked<T extends Sortable>(
  rows: T[],
  key: TrackSortKey,
  dir: SortDir,
  current: Map<string, number | null>,
): T[] {
  const sign = dir === "asc" ? 1 : -1;
  return [...rows].sort((a, b) => {
    const va = sortValue(a, key, current);
    const vb = sortValue(b, key, current);
    if (va === null && vb === null) return defaultOrder(a, b);   // unknown picks keep the reading order
    if (va === null) return 1;                                    // ... and stay at the bottom
    if (vb === null) return -1;
    const c = typeof va === "string" || typeof vb === "string"
      ? String(va).localeCompare(String(vb))
      : (va as number) - (vb as number);
    return c * sign || defaultOrder(a, b);                        // ties never shuffle between renders
  });
}

/** Tooltip for a sortable header — the horizon columns explain why unmeasured picks sink. */
export function sortHint(key: TrackSortKey, benchmark: string): string {
  if ((HORIZONS as string[]).includes(key)) {
    return `Sort by excess over ${benchmark} once the window is complete. Picks still filling, without a bar or with a ` +
      `stale print have no value yet and always go last.`;
  }
  switch (key) {
    case "since":
      return "Sort by the live mark since the pick was published (before costs, without the index leg). Picks with no " +
        "current price go last.";
    case "list":
      return "Sort by list: Opportunities first, then Strong bullish.";
    case "picked":
      return "Sort by the session the pick was published on.";
    case "entry":
    case "now":
      return "Sort by price. Picks with no price go last.";
    default:
      return "Sort by symbol.";
  }
}

/** How many of the four columns can be read at all today. */
export function readableHorizons(cov: TrackerCoverage | undefined, minSample: number): TrackerHorizon[] {
  if (!cov) return [];
  return HORIZONS.filter((h) => (cov.evaluated[h] ?? 0) >= minSample);
}
