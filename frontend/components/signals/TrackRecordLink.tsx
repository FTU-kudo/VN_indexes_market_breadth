// frontend/components/signals/TrackRecordLink.tsx
"use client";
import { ArrowRight, History } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { getJSON } from "@/lib/data";
import { HORIZONS, HORIZON_LABEL, readableHorizons, type EpisodesFile, type TrackerHorizon, type TrackerOutcomes } from "@/lib/tracker";

/**
 * The audit trail in one card: how much has been frozen, how many positions it is, and which columns are readable yet.
 *
 * The table itself (one row per position, the 60-row cap, the sorts, the per-horizon cells) lives on /track-record. This
 * card keeps the counts next to the list they describe, because "0 of 4 columns readable" is the single most important
 * caveat on the tab — hiding it behind a click would be exactly the wrong trade.
 */
export default function TrackRecordLink({ outcomes }: { outcomes: TrackerOutcomes | null }) {
  const [episodes, setEpisodes] = useState<EpisodesFile | null>(null);

  useEffect(() => {
    let live = true;
    getJSON<EpisodesFile>("tracker/episodes.json").then((d) => { if (live) setEpisodes(d ?? null); });
    return () => { live = false; };
  }, []);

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
  const opp = outcomes.coverage.opportunities;
  const counts = episodes?.counts;
  const evaluated = (h: TrackerHorizon) => opp.evaluated?.[h] ?? 0;

  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900 p-2.5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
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
        </div>
        <Link
          href="/track-record"
          className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1 text-[11px] font-semibold text-slate-200 transition hover:border-fuchsia-400 hover:text-fuchsia-300"
        >
          The positions, their entry price and every horizon
          <ArrowRight className="h-3 w-3" aria-hidden />
        </Link>
      </div>

      <div className="mt-1.5 grid gap-1.5 text-[11px] sm:grid-cols-3">
        <div className="rounded-lg border border-slate-800 bg-slate-950 p-1.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500">Frozen since</div>
          <div className="mt-0.5 tabular-nums text-slate-300">
            {opp.first_date ?? "–"} · {opp.sessions} session{opp.sessions === 1 ? "" : "s"}
          </div>
          <div className="text-[10px] leading-snug text-slate-500">
            {opp.picks} name-days frozen at the price and index level of that session, never rewritten.
          </div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-950 p-1.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500">Positions</div>
          <div className="mt-0.5 tabular-nums text-slate-300">
            {counts ? `${counts.episodes} · ${counts.open} open, ${counts.closed} closed` : "–"}
          </div>
          <div className="text-[10px] leading-snug text-slate-500">
            {counts
              ? `One per continuous spell on the list${counts.re_picks ? `, ${counts.re_picks} numbered re-pick(s)` : ""}. A repeat while still listed is the same position.`
              : "Positions are built from the picks; the file is not published yet."}
          </div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-950 p-1.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500">Readable columns</div>
          <div className="mt-0.5 text-slate-300">
            {HORIZONS.map((h) => (
              <span key={h} className="mr-1.5 tabular-nums" title={`${evaluated(h)} of the ${minSample} picks a column needs`}>
                {HORIZON_LABEL[h]} {readable.includes(h) ? `${evaluated(h)}` : `${evaluated(h)}/${minSample}`}
              </span>
            ))}
          </div>
          <div className="text-[10px] leading-snug text-slate-500">
            A cell stays blank until {minSample} picks have a completed window — the record is {opp.sessions} session
            {opp.sessions === 1 ? "" : "s"} old.
          </div>
        </div>
      </div>
    </section>
  );
}
