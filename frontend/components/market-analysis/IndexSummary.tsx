"use client";
import { fmt, tone } from "@/lib/data";
import { PerfStats } from "@/lib/market-analysis";

export default function IndexSummary({ stats }: { stats: PerfStats | null }) {
  if (!stats) return null;
  const items: { label: string; value: string; cls?: string }[] = [
    { label: "Latest Close", value: fmt(stats.latestClose) },
    { label: "Daily (1D)", value: stats.r1d !== null ? `${stats.r1d > 0 ? "+" : ""}${fmt(stats.r1d)}%` : "–", cls: tone(stats.r1d) },
    { label: "Weekly (5D)", value: stats.r5d !== null ? `${stats.r5d > 0 ? "+" : ""}${fmt(stats.r5d)}%` : "–", cls: tone(stats.r5d) },
    { label: "Monthly (20D)", value: stats.r20d !== null ? `${stats.r20d > 0 ? "+" : ""}${fmt(stats.r20d)}%` : "–", cls: tone(stats.r20d) },
    { label: "Quarterly (60D)", value: stats.r60d !== null ? `${stats.r60d > 0 ? "+" : ""}${fmt(stats.r60d)}%` : "–", cls: tone(stats.r60d) },
    { label: "YTD", value: stats.ytd !== null ? `${stats.ytd > 0 ? "+" : ""}${fmt(stats.ytd)}%` : "–", cls: tone(stats.ytd) },
    { label: "52W High", value: fmt(stats.high52w) },
    { label: "52W Low", value: fmt(stats.low52w) },
    { label: "From 52W High", value: stats.dist52wHighPct !== null ? `${fmt(stats.dist52wHighPct)}%` : "–", cls: tone(stats.dist52wHighPct) },
    { label: "Volatility (Ann.)", value: stats.annVol252d !== null ? `${fmt(stats.annVol252d)}%` : "–" },
    { label: "Avg Vol (20D)", value: stats.avgVol20d ? Math.round(stats.avgVol20d).toLocaleString("en-US") : "–" },
    { label: "Max Drawdown", value: stats.maxDrawdown !== null ? `${fmt(stats.maxDrawdown)}%` : "–", cls: "text-rose-600 dark:text-rose-400" },
  ];

  return (
    <section className="grid grid-cols-2 divide-y divide-slate-800/60 overflow-hidden rounded-xl border border-slate-800/70 bg-slate-900/50 sm:grid-cols-3 sm:divide-x lg:grid-cols-6">
      {items.map((it) => (
        <div key={it.label} className="px-3 py-2.5">
          <div className="text-[11px] font-normal text-slate-400">{it.label}</div>
          <div className={`mt-0.5 text-sm font-bold tabular-nums ${it.cls ?? "text-slate-100"}`}>{it.value}</div>
        </div>
      ))}
    </section>
  );
}
