"use client";
import { fmt, tone } from "@/lib/data";
import { PerfStats } from "@/lib/market-analysis";

export default function IndexSummary({ stats }: { stats: PerfStats | null }) {
  if (!stats) return null;
  const items: { label: string; value: string; sub: string; cls?: string }[] = [
    { label: "Latest Close", value: fmt(stats.latestClose), sub: "Last trading day" },
    { label: "Daily Change", value: stats.r1d !== null ? `${stats.r1d > 0 ? "+" : ""}${fmt(stats.r1d)}%` : "–", sub: "1D return", cls: tone(stats.r1d) },
    { label: "Weekly (5D)", value: stats.r5d !== null ? `${stats.r5d > 0 ? "+" : ""}${fmt(stats.r5d)}%` : "–", sub: "5 trading days", cls: tone(stats.r5d) },
    { label: "Monthly (20D)", value: stats.r20d !== null ? `${stats.r20d > 0 ? "+" : ""}${fmt(stats.r20d)}%` : "–", sub: "20 trading days", cls: tone(stats.r20d) },
    { label: "Quarterly (60D)", value: stats.r60d !== null ? `${stats.r60d > 0 ? "+" : ""}${fmt(stats.r60d)}%` : "–", sub: "60 trading days", cls: tone(stats.r60d) },
    { label: "YTD", value: stats.ytd !== null ? `${stats.ytd > 0 ? "+" : ""}${fmt(stats.ytd)}%` : "–", sub: "Year-to-date", cls: tone(stats.ytd) },
    { label: "52W High", value: fmt(stats.high52w), sub: "252D high" },
    { label: "52W Low", value: fmt(stats.low52w), sub: "252D low" },
    { label: "From 52W High", value: stats.dist52wHighPct !== null ? `${fmt(stats.dist52wHighPct)}%` : "–", sub: "Drawdown vs 52W", cls: tone(stats.dist52wHighPct) },
    { label: "Volatility (Ann.)", value: stats.annVol252d !== null ? `${fmt(stats.annVol252d)}%` : "–", sub: "252D annualized" },
    { label: "Avg Volume (20D)", value: stats.avgVol20d ? Math.round(stats.avgVol20d).toLocaleString("en-US") : "–", sub: "20 trading days" },
    { label: "Max Drawdown", value: stats.maxDrawdown !== null ? `${fmt(stats.maxDrawdown)}%` : "–", sub: "Full sample", cls: "text-rose-500" },
  ];

  return (
    <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-6">
      {items.map((it) => (
        <div key={it.label} className="rounded-lg border border-slate-800 bg-slate-900 p-3">
          <div className="text-[11px] font-medium text-slate-400">{it.label}</div>
          <div className={`mt-1 text-base font-bold tabular-nums ${it.cls ?? "text-slate-100"}`}>{it.value}</div>
          <div className="text-[10px] text-slate-500">{it.sub}</div>
        </div>
      ))}
    </section>
  );
}
