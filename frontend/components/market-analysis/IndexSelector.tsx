"use client";
import { Star, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { fmt, tone } from "@/lib/data";
import { IndexCategory, IndexMeta } from "@/lib/market-analysis";

const CATS: ("All" | IndexCategory)[] = ["All", "Main Market", "Broad Market", "Sector", "Other"];

type Props = {
  indexes: IndexMeta[];
  selected: string;
  onSelect: (sym: string) => void;
  favorites: string[];
  onToggleFavorite: (sym: string) => void;
  recent: string[];
  latestClose?: number | null;
  dailyPts?: number | null;
  dailyPct?: number | null;
  volume?: number | null;
  lastDate?: string | null;
};

export default function IndexSelector({
  indexes, selected, onSelect, favorites, onToggleFavorite, recent,
  latestClose, dailyPts, dailyPct, volume, lastDate,
}: Props) {
  const [query, setQuery] = useState("");
  const [cat, setCat] = useState<"All" | IndexCategory>("All");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return indexes.filter((idx) => {
      if (cat !== "All" && idx.category !== cat) return false;
      if (!q) return true;
      return idx.symbol.toLowerCase().includes(q) || idx.name.toLowerCase().includes(q);
    });
  }, [indexes, query, cat]);

  const current = indexes.find((i) => i.symbol === selected);

  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900 p-4 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-800 pb-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold text-slate-100">{current?.symbol ?? selected}</h1>
            <span className="rounded bg-blue-500/10 px-2 py-0.5 text-xs font-semibold text-blue-500">{current?.category ?? "Index"}</span>
            <span className="rounded border border-slate-700 px-2 py-0.5 text-xs text-slate-400">{current?.exchange ?? "VN"}</span>
            <button
              type="button"
              onClick={() => onToggleFavorite(selected)}
              title="Toggle favorite"
              className="ml-1 text-slate-400 hover:text-amber-400"
            >
              <Star className={`h-4 w-4 ${favorites.includes(selected) ? "fill-amber-400 text-amber-400" : ""}`} />
            </button>
          </div>
          <p className="mt-0.5 text-xs text-slate-400">{current?.name ?? selected}</p>
        </div>

        <div className="flex flex-wrap items-baseline gap-6 tabular-nums">
          <div>
            <div className="text-[11px] uppercase tracking-wider text-slate-400">Last Close</div>
            <div className="text-2xl font-bold text-slate-100">{fmt(latestClose)}</div>
          </div>
          <div>
            <div className="text-[11px] uppercase tracking-wider text-slate-400">Daily Change</div>
            <div className={`text-sm font-semibold ${tone(dailyPts)}`}>
              {dailyPts !== null && dailyPts !== undefined ? `${dailyPts > 0 ? "+" : ""}${fmt(dailyPts)} (${dailyPct !== null && dailyPct !== undefined ? `${dailyPct > 0 ? "+" : ""}${fmt(dailyPct)}%` : "–"})` : "–"}
            </div>
          </div>
          <div>
            <div className="text-[11px] uppercase tracking-wider text-slate-400">Volume</div>
            <div className="text-sm font-semibold text-slate-200">{volume ? volume.toLocaleString("en-US") : "–"}</div>
          </div>
          <div>
            <div className="text-[11px] uppercase tracking-wider text-slate-400">Last Updated</div>
            <div className="text-xs font-medium text-slate-300">{lastDate ?? "–"}</div>
          </div>
        </div>
      </div>

      {/* Filter & Search Bar */}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1">
          {CATS.map((c) => (
            <button
              key={c}
              type="button"
              onClick={() => setCat(c)}
              className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                cat === c ? "bg-blue-600 text-white" : "bg-slate-950 text-slate-300 hover:bg-slate-800"
              }`}
            >
              {c}
            </button>
          ))}
        </div>
        <div className="relative w-full sm:w-64">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search index code or name..."
            className="h-8 w-full rounded-md border border-slate-800 bg-slate-950 pl-8 pr-2.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-blue-500 focus:outline-none"
          />
        </div>
      </div>

      {/* Favorites / Recent */}
      {(favorites.length > 0 || recent.length > 0) && (
        <div className="mt-2.5 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-400">
          {favorites.length > 0 && (
            <>
              <span className="font-semibold text-amber-400">★ Favorites:</span>
              {favorites.map((s) => (
                <button key={s} type="button" onClick={() => onSelect(s)} className={`rounded px-2 py-0.5 font-medium ${s === selected ? "bg-blue-600 text-white" : "bg-slate-950 text-slate-300 hover:bg-slate-800"}`}>{s}</button>
              ))}
            </>
          )}
          {recent.length > 0 && (
            <>
              <span className="ml-2 font-semibold text-slate-400">Recent:</span>
              {recent.slice(0, 6).map((s) => (
                <button key={s} type="button" onClick={() => onSelect(s)} className={`rounded px-2 py-0.5 font-medium ${s === selected ? "bg-blue-600 text-white" : "bg-slate-950 text-slate-300 hover:bg-slate-800"}`}>{s}</button>
              ))}
            </>
          )}
        </div>
      )}

      {/* Index Pills */}
      <div className="mt-3 flex max-h-28 flex-wrap gap-1.5 overflow-y-auto">
        {filtered.map((idx) => (
          <button
            key={idx.symbol}
            type="button"
            onClick={() => onSelect(idx.symbol)}
            title={`${idx.name} (${idx.category})`}
            className={`rounded-md border px-2.5 py-1 text-xs font-semibold transition ${
              idx.symbol === selected
                ? "border-blue-500 bg-blue-600 text-white"
                : "border-slate-800 bg-slate-950 text-slate-200 hover:border-slate-700 hover:bg-slate-800"
            }`}
          >
            {idx.symbol}
          </button>
        ))}
        {filtered.length === 0 && <span className="text-xs text-slate-500">No matching indices found.</span>}
      </div>
    </section>
  );
}
