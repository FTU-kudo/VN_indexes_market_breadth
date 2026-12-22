// frontend/components/signals/TrackRecord.tsx
"use client";
import { History } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { getJSON } from "@/lib/data";
import { CLASS_BADGE, CLASS_LABEL, SignalClass } from "@/lib/signals";
import {
  aggregateCell, classRows, coverageLine, episodeRow, HORIZONS, HORIZON_LABEL, LIST_LABEL, nextSort, pickRow,
  positionStatus, progressText, readableHorizons, rePickText, signPct, sincePicked, sortHint, sortPicks, sortTracked,
  toneFor, totalRow, Episode, EpisodesFile, SORT_LABEL, TrackedPick, TrackerDay, TrackerHorizon, TrackerOutcomes,
  TrackSort, TrackSortKey, SortDir,
} from "@/lib/tracker";

const RECENT_DAYS = 5;      // the per-pick table reads the last few journal days, not the whole history
const MAX_ROWS = 60;

/**
 * "Did the published picks work?" — the audit trail, not the walk-forward backtest above it.
 *
 * Every number here comes from `data/tracker/`, which freezes each list on the day it was published: the entry price
 * the reader saw, the index level, the tier and the cost. A pick whose window has not filled says how many sessions
 * it still needs; a cell below the minimum sample says so instead of printing a hit rate from a handful of names.
 */
export default function TrackRecord({ outcomes, current }: {
  outcomes: TrackerOutcomes | null;
  current: Map<string, number | null>;
}) {
  const [horizon, setHorizon] = useState<TrackerHorizon>("1w");
  // null = the reading order (newest session, Opportunities first, best score first). A click on a header sets a sort.
  const [sort, setSort] = useState<TrackSort | null>(null);
  const [picks, setPicks] = useState<TrackedPick[]>([]);
  // undefined = not fetched yet, null = the file is missing (a deployment before the first tracker run).
  const [episodes, setEpisodes] = useState<EpisodesFile | null | undefined>(undefined);
  // Positions = one row per stock per continuous spell (you buy once); picks = the published name-days.
  const [view, setView] = useState<"positions" | "picks">("positions");
  const days = useMemo(() => (outcomes?.days ?? []).slice(-RECENT_DAYS), [outcomes]);
  const key = days.join(",");

  useEffect(() => {
    let live = true;
    getJSON<EpisodesFile>("tracker/episodes.json").then((doc) => { if (live) setEpisodes(doc ?? null); });
    if (!key) { setPicks([]); return () => { live = false; }; }
    Promise.all(days.map((d) => getJSON<TrackerDay>(`tracker/picks/${d}.json`)))
      .then((docs) => { if (live) setPicks(sortPicks(docs.flatMap((d) => d?.picks ?? []))); });
    return () => { live = false; };
  }, [key]);  // eslint-disable-line react-hooks/exhaustive-deps

  if (!outcomes) {
    return (
      <section className="rounded-xl border border-slate-800 bg-slate-900 p-2.5 shadow-sm">
        <h2 className="flex items-center gap-1.5 text-sm font-bold text-slate-100">
          <History className="h-4 w-4 text-fuchsia-500" aria-hidden /> Track record
        </h2>
        <p className="mt-1 text-[11px] text-slate-500">
          No journal yet. The nightly update freezes the lists it publishes and starts measuring them from that day.
        </p>
      </section>
    );
  }

  const minSample = outcomes.min_sample ?? 30;
  const readable = readableHorizons(outcomes.coverage.opportunities, minSample);
  const lists = Object.keys(LIST_LABEL).filter((l) => outcomes.coverage[l]);
  // Positions and name-days are the same shape for the table, so one row type and one sort serve both views.
  const items = view === "positions" ? (episodes?.episodes ?? []).map(episodeRow) : picks.map(pickRow);
  // Sort the whole set, then cap: the cap must not decide which rows a sort can reach.
  const ordered = sort ? sortTracked(items, sort.key, sort.dir, current) : items;
  const rows = ordered.slice(0, MAX_ROWS);

  /** A sortable header. Unmeasured picks sink to the bottom in both directions (see `sortValue`). */
  const th = (k: TrackSortKey, label: string, right = false) => {
    const dir: SortDir | null = sort?.key === k ? sort.dir : null;
    return (
      <th
        key={k}
        className={right ? "text-right" : ""}
        aria-sort={dir === "asc" ? "ascending" : dir === "desc" ? "descending" : "none"}
        title={sortHint(k, outcomes.benchmark)}
      >
        <button
          type="button"
          onClick={() => setSort(nextSort(sort, k))}
          className={`inline-flex w-full items-center gap-0.5 font-semibold transition ${
            right ? "justify-end" : "justify-start"
          } ${dir ? "text-fuchsia-600 dark:text-fuchsia-400" : "text-slate-400 hover:text-slate-200"}`}
        >
          <span>{label}</span>
          <span className={`text-[9px] ${dir ? "opacity-100" : "opacity-40"}`} aria-hidden>
            {dir === "asc" ? "▲" : dir === "desc" ? "▼" : "↕"}
          </span>
        </button>
      </th>
    );
  };

  return (
    <section id="track-record" className="scroll-mt-20 rounded-xl border border-slate-800 bg-slate-900 shadow-sm">
      <div className="flex flex-wrap items-center gap-2 border-b border-slate-800 p-2.5 text-[11px]">
        <h2 className="flex items-center gap-1.5 text-sm font-bold text-slate-100">
          <History className="h-4 w-4 text-fuchsia-500" aria-hidden /> Track record
        </h2>
        <span
          className={`rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider ${
            readable.length === HORIZONS.length
              ? "border-emerald-300 bg-emerald-50 text-emerald-800 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300"
              : "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/50 dark:text-amber-200"
          }`}
          title={`A column is readable once ${minSample} picks have a completed window. ${readable.length} of 4 today.`}
        >
          collecting · {readable.length} of 4 columns readable
        </span>
        <span className="text-slate-400">
          {coverageLine(outcomes.coverage.opportunities, minSample)}
        </span>
      </div>

      <p className="px-2.5 pt-2 text-[11px] leading-snug text-slate-400">
        What the tab published, frozen at the price and index level of that session — not the walk-forward backtest
        above (that one re-simulates history weekly on the whole universe; this one only ever grows). A pick is measured
        at {HORIZONS.map((h) => `${outcomes.horizons[h]} sessions`).join(" / ")} on the {outcomes.benchmark} calendar,
        against the index and net of the cost frozen at entry.
      </p>

      <div className="flex flex-wrap items-center gap-1 p-2.5">
        <div className="inline-flex rounded-lg border border-slate-700 p-0.5 text-[11px] font-bold">
          {HORIZONS.map((h) => (
            <button
              key={h}
              type="button"
              onClick={() => setHorizon(h)}
              title={`${HORIZON_LABEL[h]} = ${outcomes.horizons[h]} trading sessions on the ${outcomes.benchmark} calendar`}
              className={`rounded-md px-2 py-0.5 ${horizon === h ? "bg-slate-800 text-slate-100" : "text-slate-400 hover:text-slate-200"}`}
            >
              {h}
              {readable.includes(h) ? <span className="ml-1 text-emerald-500">•</span> : null}
            </button>
          ))}
        </div>
        <span className="text-[10px] text-slate-500">
          {HORIZON_LABEL[horizon]} — {outcomes.horizons[horizon]} sessions. Hit rate = share of picks whose excess over the
          index was positive; every cell shows n.
        </span>
      </div>

      <div className="overflow-x-auto px-2.5">
        <table className="w-full text-xs">
          <thead>
            <tr>
              <th>List</th><th>Class</th><th className="text-right">Picks</th><th className="text-right">Measured</th>
              <th>Result at {horizon}</th><th className="text-right" title="Newey-West t-statistic on the mean excess, corrected for overlapping windows">t</th>
            </tr>
          </thead>
          <tbody>
            {lists.map((list) => {
              const cov = outcomes.coverage[list];
              if (!cov || cov.picks === 0) return null;
              const classes = classRows(outcomes.groups, list, horizon);
              const total = totalRow(outcomes.groups, list, horizon);
              const line = (g: NonNullable<typeof total>, label: string, badge: string | null, bold: boolean) => {
                const cell = aggregateCell(g, minSample);
                return (
                  <tr key={`${list}-${label}`} className={`border-t border-slate-800/70 ${bold ? "bg-slate-950/40" : ""}`}>
                    <td className={`${bold ? "font-bold text-slate-100" : "text-slate-300"}`}>{LIST_LABEL[list] ?? list}</td>
                    <td>
                      {badge ? (
                        <span className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${CLASS_BADGE[badge as SignalClass] ?? "border-slate-700 text-slate-300"}`}>
                          {CLASS_LABEL[badge as SignalClass] ?? badge}
                        </span>
                      ) : <span className="text-[10px] text-slate-500">all classes</span>}
                    </td>
                    <td className="text-right tabular-nums text-slate-300">{g.n}</td>
                    <td className="text-right tabular-nums text-slate-400" title={`${g.n_pending} pending · ${g.n_no_bar} no bar · ${g.n_stale} stale`}>{g.n_ok}</td>
                    <td className={cell.muted ? "text-[10px] text-slate-500" : `font-semibold tabular-nums ${cell.tone}`} title={cell.title}>{cell.text}</td>
                    <td className="text-right tabular-nums text-slate-400">{g.t_stat === null ? "–" : g.t_stat.toFixed(1)}</td>
                  </tr>
                );
              };
              return [
                ...classes.map((g) => line(g, g.signal, g.signal, false)),
                total ? line(total, "all", null, true) : null,
              ];
            })}
          </tbody>
        </table>
      </div>

      <div className="mt-2 border-t border-slate-800">
        <div className="flex flex-wrap items-center gap-2 px-2.5 pt-2 text-[11px]">
          <h3 className="font-bold text-slate-200">Tracked stocks</h3>
          <div className="inline-flex rounded-lg border border-slate-700 p-0.5 text-[10px] font-bold">
            {([["positions", `Positions (${episodes?.counts.episodes ?? 0})`],
               ["picks", `Every pick (${picks.length})`]] as const).map(([v, label]) => (
              <button
                key={v}
                type="button"
                onClick={() => setView(v)}
                title={v === "positions"
                  ? "One row per stock per continuous spell on the list: entry price from the session it first appeared, closed when the tab stops listing it. A repeat is the same position, not a new one."
                  : "One row per published name-day — the sample the aggregates above use. A stock that stays on the list repeats here, once per session."}
                className={`rounded-md px-2 py-0.5 ${view === v ? "bg-slate-800 text-slate-100" : "text-slate-400 hover:text-slate-200"}`}
              >
                {label}
              </button>
            ))}
          </div>
          <span className="text-slate-500">
            {view === "positions"
              ? (episodes === undefined
                ? "positions still loading"
                : episodes
                  ? `${episodes.counts.name_days} name-days → ${episodes.counts.episodes} positions · ${episodes.counts.open} open, `
                    + `${episodes.counts.closed} closed${episodes.counts.re_picks ? `, ${episodes.counts.re_picks} re-pick(s)` : ""}`
                  : "no positions file yet")
              : `${days.length} most recent session${days.length === 1 ? "" : "s"} · ${picks.length} pick${picks.length === 1 ? "" : "s"}`}
            {ordered.length > MAX_ROWS ? ` · showing ${MAX_ROWS}` : null}
            {sort ? ` · sorted by ${SORT_LABEL[sort.key]} ${sort.dir === "asc" ? "↑" : "↓"}` : null}
          </span>
          {sort ? (
            <button
              type="button"
              onClick={() => setSort(null)}
              className="rounded border border-slate-700 px-1.5 py-0.5 text-[10px] font-semibold text-slate-300 hover:border-slate-500"
              title="Back to the reading order: newest entry first, Opportunities before Strong bullish, then by score"
            >
              default order
            </button>
          ) : null}
        </div>
        <div className="max-h-[24rem] overflow-auto">
          <table className="w-full text-xs">
            <thead className="[&_th]:sticky [&_th]:top-0 [&_th]:bg-slate-900">
              <tr>
                {th("symbol", "Symbol")}
                {th("list", "List")}
                {view === "positions" ? <th title="A position stays open until the tab stops listing the name, then closes at the frozen close of the last listed session">Status</th> : null}
                {th("picked", view === "positions" ? "First picked" : "Picked")}
                {th("entry", "Entry", true)}
                {th("now", "Now", true)}
                {th("since", "Since picked", true)}
                {HORIZONS.map((h) => th(h, h, true))}
              </tr>
            </thead>
            <tbody>
              {rows.map((it) => {
                const now = current.get(it.symbol) ?? null;
                const since = sincePicked(it, now);
                const ep = it.episode;
                const re = ep ? rePickText(ep) : null;
                const st = ep ? positionStatus(ep) : null;
                const drift = ep ? ep.basis_drift : it.pick?.basis_drift;
                const recorded = ep ? ep.recorded : it.pick?.recorded;
                return (
                  <tr key={ep ? ep.id : `${it.pick?.as_of}-${it.list}-${it.symbol}`} className="border-t border-slate-800/70 hover:bg-slate-950">
                    <td className="font-bold text-slate-100">
                      {it.symbol}
                      {re ? (
                        <span className="ml-1 rounded border border-fuchsia-300 px-1 py-0.5 text-[9px] font-semibold text-fuchsia-700 dark:border-fuchsia-800/70 dark:text-fuchsia-300" title={re.title}>
                          {re.text}
                        </span>
                      ) : null}
                      {drift ? (
                        <span className="ml-1 rounded border border-amber-300 px-1 py-0.5 text-[9px] font-semibold text-amber-700 dark:border-amber-800/70 dark:text-amber-300"
                          title={`Adjusted: the stored series moved away from the frozen entry price. The return is measured on the current series.`}>
                          adjusted
                        </span>
                      ) : null}
                      {recorded === "reconstructed" ? (
                        <span className="ml-1 rounded border border-slate-600 px-1 py-0.5 text-[9px] font-semibold text-slate-400"
                          title="Reconstructed backfill: what this method would have published, not what the site published.">
                          reconstructed
                        </span>
                      ) : null}
                    </td>
                    <td className="text-[10px] text-slate-400">
                      {LIST_LABEL[it.list] ?? it.list}
                      {ep && ep.lists.length > 1 ? (
                        <span className="text-slate-500" title={`On ${ep.lists.map((l) => LIST_LABEL[l] ?? l).join(" + ")}: one position, not one per list.`}>
                          {" "}+{ep.lists.length - 1}
                        </span>
                      ) : null}
                    </td>
                    {view === "positions" ? (
                      <td
                        className={`text-[10px] ${ep?.status === "closed" ? "text-slate-500" : "text-emerald-600 dark:text-emerald-400"}`}
                        title={st?.title}
                      >
                        {st?.text ?? "–"}
                      </td>
                    ) : null}
                    <td className="tabular-nums text-slate-400">{it.entry_date}</td>
                    <td className="text-right tabular-nums text-slate-300">{it.entry_close === null ? "–" : it.entry_close.toFixed(2)}</td>
                    <td className="text-right tabular-nums text-slate-300">{now === null ? "–" : now.toFixed(2)}</td>
                    <td className={`text-right tabular-nums ${toneFor(since)}`}
                      title={ep?.cost_bps || it.pick?.cost_bps
                        ? `Round-trip cost frozen at entry: ${(ep?.cost_bps ?? it.pick?.cost_bps)?.toFixed(1)} bp`
                        : undefined}>
                      {since === null ? "–" : signPct(since, 1)}
                    </td>
                    {HORIZONS.map((h) => {
                      const o = it.horizons[h];
                      if (!o || o.state !== "ok") {
                        return (
                          <td key={h} className="text-right text-[10px] text-slate-500" title={progressText(o)}>
                            {o?.state === "pending" ? `${o.sessions_elapsed ?? 0}/${o.sessions}` : progressText(o)}
                          </td>
                        );
                      }
                      return (
                        <td key={h} className={`text-right tabular-nums ${toneFor(o.excess)}`}
                          title={`${o.exit_date}: ${signPct(o.return, 1)} gross, index ${signPct(o.bench_return, 1)}, excess ${signPct(o.excess, 1)}; worst close in the window ${signPct(o.max_adverse, 1)}`}>
                          {signPct(o.excess, 1)}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
              {rows.length === 0 ? (
                <tr><td colSpan={(view === "positions" ? 7 : 6) + HORIZONS.length} className="py-3 text-center text-xs text-slate-500">
                  {view === "positions"
                    ? (episodes === null
                      ? "data/tracker/episodes.json is not published yet — the nightly tracker writes it."
                      : "No positions yet — the first journal day opens them.")
                    : "No per-pick file for the most recent sessions yet."}
                </td></tr>
              ) : null}
            </tbody>
          </table>
        </div>
      </div>

      <p className="px-2.5 py-2 text-[10px] leading-snug text-slate-500">
        <b>Positions vs every pick.</b> A stock stays on the list for days — the three sessions above are 92 name-days for
        31 stocks. <span className="text-slate-400">Positions</span> collapses each continuous spell into one row: entry
        price from the first session it appeared, closed when the tab stops listing it (<span className="text-slate-400">left
        the list</span>, at the frozen close of the last listed session), and a later appearance opens a numbered re-pick
        with its own entry price — so <b>Since picked</b> is one number per stock, not one per day.{" "}
        <span className="text-slate-400">Every pick</span> keeps the name-days the aggregates use.
        <br />
        <b>How to read it.</b> <span className="text-slate-400">pending</span> = the window has not filled (sessions so far
        / sessions needed); <span className="text-slate-400">no bar</span> = the symbol did not print on the horizon
        session (delisted, suspended) — reported, never dropped; <span className="text-slate-400">stale print</span> = the
        close did not move over a week, which is a non-trade, not a 0 % return. Horizon cells show excess over{" "}
        {outcomes.benchmark} after the cost frozen at entry; <b>Since picked</b> is a live mark with neither. Below{" "}
        {minSample} measured picks a cell says so instead of printing a hit rate — and reconstructed backfill never shares
        a row with the published record. Full method: <span className="font-semibold text-slate-400">docs/TRACKER.md</span>.
      </p>
    </section>
  );
}
