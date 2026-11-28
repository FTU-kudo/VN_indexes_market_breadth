"use client";
import { fmt, Row, num } from "@/lib/data";
import { IndexCategory, IndexMeta } from "@/lib/market-analysis";

const GROUPS: IndexCategory[] = ["Main Market", "Broad Market", "Sector", "Other"];

export default function IndexHeatmap({
  indexes,
  overviewRows,
  selected,
  onSelect,
}: {
  indexes: IndexMeta[];
  overviewRows: Row[];
  selected: string;
  onSelect: (sym: string) => void;
}) {
  const bySym = new Map(overviewRows.map((r) => [String(r.symbol), r]));

  const cellBg = (pct: number | null) => {
    if (pct === null) return "border-slate-800 bg-slate-950 text-slate-400";
    if (pct >= 1.5) return "border-emerald-700/60 bg-emerald-500/20 text-emerald-300";
    if (pct > 0) return "border-emerald-800/40 bg-emerald-500/10 text-emerald-400";
    if (pct <= -1.5) return "border-rose-700/60 bg-rose-500/20 text-rose-300";
    if (pct < 0) return "border-rose-800/40 bg-rose-500/10 text-rose-400";
    return "border-slate-800 bg-slate-950 text-slate-300";
  };

  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
      <h3 className="border-b border-slate-800 pb-2 text-sm font-bold text-slate-100">Index Heatmap (Click any index to analyze)</h3>
      <div className="mt-3 space-y-4">
        {GROUPS.map((g) => {
          const list = indexes.filter((i) => i.category === g);
          if (!list.length) return null;
          return (
            <div key={g}>
              <div className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">{g}</div>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-6">
                {list.map((idx) => {
                  const r = bySym.get(idx.symbol);
                  const close = num(r, "close");
                  const pct1d = num(r, "pct_change") ?? num(r, "change_pct");
                  return (
                    <button
                      key={idx.symbol}
                      type="button"
                      onClick={() => onSelect(idx.symbol)}
                      className={`rounded-lg border p-2.5 text-left transition hover:scale-[1.01] ${cellBg(pct1d)} ${idx.symbol === selected ? "ring-2 ring-blue-500" : ""}`}
                    >
                      <div className="flex items-center justify-between text-xs font-bold">
                        <span>{idx.symbol}</span>
                        <span>{pct1d !== null ? `${pct1d > 0 ? "+" : ""}${fmt(pct1d)}%` : "–"}</span>
                      </div>
                      <div className="mt-1 truncate text-[10px] opacity-80">{idx.name}</div>
                      <div className="mt-1 text-[11px] font-semibold tabular-nums">{fmt(close)}</div>
                    </button>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
