"use client";
import { fmt, tone } from "@/lib/data";
import { PerfStats } from "@/lib/market-analysis";

export default function PerformanceStatistics({ stats, bars }: { stats: PerfStats | null; bars: number }) {
  if (!stats) return null;
  const rows: [string, string, string?][] = [
    ["1-Day Return", stats.r1d !== null ? `${fmt(stats.r1d)}%` : "–", tone(stats.r1d)],
    ["5-Day Return", stats.r5d !== null ? `${fmt(stats.r5d)}%` : "–", tone(stats.r5d)],
    ["10-Day Return", stats.r10d !== null ? `${fmt(stats.r10d)}%` : "–", tone(stats.r10d)],
    ["20-Day Return", stats.r20d !== null ? `${fmt(stats.r20d)}%` : "–", tone(stats.r20d)],
    ["60-Day Return", stats.r60d !== null ? `${fmt(stats.r60d)}%` : "–", tone(stats.r60d)],
    ["120-Day Return", stats.r120d !== null ? `${fmt(stats.r120d)}%` : "–", tone(stats.r120d)],
    ["252-Day Return", stats.r252d !== null ? `${fmt(stats.r252d)}%` : "–", tone(stats.r252d)],
    ["YTD Return", stats.ytd !== null ? `${fmt(stats.ytd)}%` : "–", tone(stats.ytd)],
    ["Annualized Volatility (252D)", stats.annVol252d !== null ? `${fmt(stats.annVol252d)}%` : "–"],
    ["Maximum Drawdown", stats.maxDrawdown !== null ? `${fmt(stats.maxDrawdown)}%` : "–", "text-rose-400"],
    ["Sharpe Ratio (252D, rf=4%)", stats.sharpe252d !== null ? fmt(stats.sharpe252d) : "–"],
    ["Best Trading Day", stats.bestDay ? `+${fmt(stats.bestDay.pct)}% (${stats.bestDay.date})` : "–", "text-emerald-400"],
    ["Worst Trading Day", stats.worstDay ? `${fmt(stats.worstDay.pct)}% (${stats.worstDay.date})` : "–", "text-rose-400"],
    ["Positive Trading Days", stats.posDaysPct !== null ? `${fmt(stats.posDaysPct)}%` : "–"],
  ];

  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
      <div className="flex items-center justify-between border-b border-slate-800 pb-2">
        <h3 className="text-sm font-bold text-slate-100">Historical Performance Statistics</h3>
        <span className="text-[11px] text-slate-400">Sample: {bars} trading days</span>
      </div>
      <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {rows.map(([k, v, cls]) => (
          <div key={k} className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs tabular-nums">
            <span className="text-slate-400">{k}</span>
            <span className={`font-bold ${cls ?? "text-slate-100"}`}>{v}</span>
          </div>
        ))}
      </div>
    </section>
  );
}
