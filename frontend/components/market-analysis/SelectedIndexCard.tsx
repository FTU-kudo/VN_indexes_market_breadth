"use client";
import { ChevronDown, ChevronUp, X } from "lucide-react";
import { useMemo, useState } from "react";
import { Columnar, fmt, tone, useJSON } from "@/lib/data";
import { getIndexAvailability } from "@/lib/index-registry";
import { computePerfStats, extractOhlcv, IndexMeta } from "@/lib/market-analysis";
import IndexPriceChart from "./IndexPriceChart";
import IndexSummary from "./IndexSummary";
import IndicatorPanels from "./IndicatorPanels";
import PerformanceStatistics from "./PerformanceStatistics";
import TechnicalSummary from "./TechnicalSummary";

type Props = {
  meta: IndexMeta;
  defaultExpanded: boolean;
  showFullDetails: boolean;
  onRemove: (sym: string) => void;
};

export default function SelectedIndexCard({ meta, defaultExpanded, showFullDetails, onRemove }: Props) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  const idxCol = useJSON<Columnar>(`indicators/indexes/${meta.symbol}.json`);
  const series = useMemo(() => extractOhlcv(idxCol.data), [idxCol.data]);
  const stats = useMemo(() => (series ? computePerfStats(series) : null), [series]);
  const availability = useMemo(() => getIndexAvailability(series), [series]);

  return (
    <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-950/40 p-4">
      {/* Card Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-lg font-bold text-slate-100">{meta.symbol}</h2>
          <span className="text-xs text-slate-400">{meta.name}</span>
          <span className="rounded bg-blue-500/10 px-2 py-0.5 text-[11px] font-semibold text-blue-400">{meta.category}</span>
          <span className={`rounded px-2 py-0.5 text-[11px] font-semibold ${
            availability.status === "AVAILABLE" ? "bg-emerald-500/15 text-emerald-400" :
            availability.status === "UNAVAILABLE" ? "bg-rose-500/15 text-rose-400" :
            "bg-amber-500/15 text-amber-400"
          }`}>
            {availability.status}
          </span>
        </div>

        <div className="flex items-center gap-4 tabular-nums">
          {stats && (
            <div className="flex items-baseline gap-2 text-sm">
              <span className="font-bold text-slate-100">{fmt(stats.latestClose)}</span>
              <span className={`text-xs font-semibold ${tone(stats.dailyChangePct)}`}>
                {stats.dailyChangePct !== null ? `${stats.dailyChangePct > 0 ? "+" : ""}${fmt(stats.dailyChangePct)}%` : "–"}
              </span>
            </div>
          )}
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="inline-flex items-center gap-1 rounded border border-slate-800 bg-slate-900 px-2 py-1 text-xs text-slate-300 hover:bg-slate-800"
          >
            {expanded ? <><ChevronUp className="h-3.5 w-3.5" /> Collapse</> : <><ChevronDown className="h-3.5 w-3.5" /> Expand</>}
          </button>
          <button
            type="button"
            onClick={() => onRemove(meta.symbol)}
            aria-label={`Remove ${meta.symbol}`}
            className="rounded border border-slate-800 bg-slate-900 p-1 text-slate-400 hover:text-rose-400"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {idxCol.loading && (
        <div className="space-y-3 py-2">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
            {Array.from({ length: 6 }).map((_, i) => (
              <div key={i} className="h-12 animate-pulse rounded-lg bg-slate-800/50" />
            ))}
          </div>
          <div className="h-[360px] animate-pulse rounded-xl bg-slate-800/40" />
        </div>
      )}

      {!idxCol.loading && availability.status === "UNAVAILABLE" && (
        <div className="rounded-lg border border-rose-900/50 bg-rose-950/20 p-4 text-xs text-rose-300">
          <b>{meta.symbol}</b>: {availability.reason}
        </div>
      )}

      {expanded && series && (
        <div className="space-y-4">
          {(availability.status === "PARTIAL" || availability.status === "STALE") && (
            <div className="rounded-lg border border-amber-800/50 bg-amber-950/20 px-3 py-2 text-xs text-amber-300">
              <b>{availability.status}:</b> {availability.reason}
            </div>
          )}
          <IndexSummary stats={stats} />
          <IndexPriceChart data={series} symbol={meta.symbol} />
          {showFullDetails && (
            <>
              <IndicatorPanels data={series} />
              <TechnicalSummary data={series} stats={stats} />
              <PerformanceStatistics stats={stats} bars={series.c.length} />
            </>
          )}
        </div>
      )}
    </div>
  );
}
