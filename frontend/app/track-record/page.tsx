// frontend/app/track-record/page.tsx
"use client";
import { ArrowLeft, History } from "lucide-react";
import Link from "next/link";
import { useMemo } from "react";
import TrackRecord from "@/components/signals/TrackRecord";
import { Loading, Page } from "@/components/Ui";
import { useJSON } from "@/lib/data";
import { readableHorizons, type TrackerOutcomes } from "@/lib/tracker";
import { SignalSnapshot } from "@/lib/signals";

/**
 * The audit trail of what the Signals tab published, on its own tab.
 *
 * It was the second-biggest card on /signals: the aggregates, the horizon switcher and a table of up to 60 positions with
 * entry price, live mark and four horizons. It is a different question from today's list ("what did we say, and how did it
 * turn out?"), so it gets its own page, and the Signals tab keeps the counts plus the "collecting · N of 4 columns
 * readable" badge, which is the caveat that must never move out of sight.
 */
export default function TrackRecordPage() {
  const outcomes = useJSON<TrackerOutcomes>("tracker/outcomes.json");
  // The live mark per symbol comes from the same snapshot the Signals tab reads; without it the "Now" column is blank.
  const snap = useJSON<SignalSnapshot>("signals/snapshot.json");
  const current = useMemo(
    () => new Map((snap.data?.rows ?? []).map((r) => [r.symbol, r.close ?? null])),
    [snap.data],
  );
  const readable = readableHorizons(outcomes.data?.coverage?.opportunities, outcomes.data?.min_sample ?? 30);
  const days = outcomes.data?.days?.length ?? 0;

  return (
    <Page title="Track record">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <Link
          href="/signals"
          className="inline-flex items-center gap-1 rounded-full border border-slate-700 px-2.5 py-1 font-semibold text-slate-300 transition hover:border-blue-400 hover:text-blue-300"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden /> Back to today&apos;s signals
        </Link>
        <span className="inline-flex items-center gap-1 rounded-full border border-fuchsia-300 bg-fuchsia-50 px-2.5 py-1 font-bold text-fuchsia-700 dark:border-fuchsia-800/70 dark:bg-fuchsia-950/50 dark:text-fuchsia-300">
          <History className="h-3.5 w-3.5" aria-hidden /> {readable.length} of 4 columns readable
        </span>
        {outcomes.data ? (
          <span className="text-slate-500">
            {days} session{days === 1 ? "" : "s"} frozen, {outcomes.data.coverage?.opportunities?.picks ?? 0} name-days,
            benchmark {outcomes.data.benchmark}
          </span>
        ) : null}
      </div>

      <p className="rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-[11px] leading-snug text-slate-400">
        Everything this page shows was written down on the day it was published — the close, the index level, the tier, the
        cost and the warnings are frozen in <code className="text-[10px] text-slate-500">data/tracker/journal/</code> and
        never rewritten, so an adjustment tomorrow cannot flatter a pick made yesterday. A pick is measured at 5 / 20 / 60 /
        250 VNINDEX sessions against the index, net of the cost frozen at entry. This is an audit trail, not the walk-forward
        backtest: that one re-simulates the whole history weekly and lives on the{" "}
        <Link href="/method" className="text-blue-400 hover:underline">Method &amp; evidence</Link> tab.
      </p>

      {outcomes.loading && !outcomes.data ? (
        <Loading what="the track record" />
      ) : (
        <TrackRecord outcomes={outcomes.data} current={current} />
      )}

      <p className="pb-6 text-center text-[10px] text-slate-500">
        A track record of published lists, not investment advice. The sample is small and grows one session at a time; a
        cell stays blank until it is measurable.
      </p>
    </Page>
  );
}
