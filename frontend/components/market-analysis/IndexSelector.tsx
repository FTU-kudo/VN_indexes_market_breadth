"use client";
import { Check, Search, Star, X } from "lucide-react";
import { useMemo, useState } from "react";
import { sortIndexesForDisplay } from "@/lib/index-registry";
import { IndexCategory, IndexMeta } from "@/lib/market-analysis";

const CATS: ("All" | IndexCategory)[] = ["All", "Main Market", "Broad Market", "Sector", "Other"];

type Props = {
  indexes: IndexMeta[];
  selectedList: string[];
  onToggle: (sym: string) => void;
  onSelectAll: (syms: string[]) => void;
  onClearAll: () => void;
  favorites: string[];
  onToggleFavorite: (sym: string) => void;
};

export default function IndexSelector({
  indexes, selectedList, onToggle, onSelectAll, onClearAll, favorites, onToggleFavorite,
}: Props) {
  const [query, setQuery] = useState("");
  const [cat, setCat] = useState<"All" | IndexCategory>("All");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = indexes.filter((idx) => {
      if (cat !== "All" && idx.category !== cat) return false;
      if (!q) return true;
      return idx.symbol.toLowerCase().includes(q) || idx.name.toLowerCase().includes(q);
    });
    return sortIndexesForDisplay(list);
  }, [indexes, query, cat]);

  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900 p-4 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
        <div>
          <h1 className="text-lg font-bold text-slate-100">Market Analysis — Multi-Index Selector</h1>
          <p className="text-xs text-slate-400">
            Select any combination of {indexes.length} discovered Vietnamese market indices.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="rounded-full bg-blue-500/15 px-2.5 py-1 font-semibold text-blue-400">
            {selectedList.length} selected
          </span>
          <button
            type="button"
            onClick={() => onSelectAll(filtered.map((i) => i.symbol))}
            className="rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1 font-medium text-slate-200 hover:bg-slate-800"
          >
            Select All ({filtered.length})
          </button>
          <button
            type="button"
            onClick={onClearAll}
            className="rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1 font-medium text-slate-300 hover:bg-slate-800"
          >
            Clear All
          </button>
        </div>
      </div>

      {/* Selected Chips */}
      {selectedList.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          {selectedList.map((sym) => (
            <span
              key={sym}
              className="inline-flex items-center gap-1 rounded-full bg-blue-600 px-2.5 py-0.5 text-xs font-semibold text-white"
            >
              {sym}
              <button type="button" onClick={() => onToggle(sym)} aria-label={`Remove ${sym}`} className="rounded-full p-0.5 hover:bg-blue-700">
                <X className="h-3 w-3" />
              </button>
            </span>
          ))}
        </div>
      )}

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

      {/* Multi-select Index Grid */}
      <div className="mt-3 flex max-h-36 flex-wrap gap-1.5 overflow-y-auto">
        {filtered.map((idx) => {
          const active = selectedList.includes(idx.symbol);
          const fav = favorites.includes(idx.symbol);
          return (
            <div
              key={idx.symbol}
              className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 text-xs font-semibold transition ${
                active
                  ? "border-blue-500 bg-blue-600/20 text-blue-300"
                  : "border-slate-800 bg-slate-950 text-slate-200 hover:border-slate-700 hover:bg-slate-800"
              }`}
            >
              <button type="button" onClick={() => onToggle(idx.symbol)} className="inline-flex items-center gap-1.5" title={`${idx.name} (${idx.category})`}>
                <span className={`flex h-3.5 w-3.5 items-center justify-center rounded border ${active ? "border-blue-400 bg-blue-600 text-white" : "border-slate-600"}`}>
                  {active && <Check className="h-2.5 w-2.5" />}
                </span>
                <span>{idx.symbol}</span>
              </button>
              <button type="button" onClick={() => onToggleFavorite(idx.symbol)} aria-label={`Favorite ${idx.symbol}`} className="ml-0.5 text-slate-500 hover:text-amber-400">
                <Star className={`h-3 w-3 ${fav ? "fill-amber-400 text-amber-400" : ""}`} />
              </button>
            </div>
          );
        })}
        {filtered.length === 0 && <span className="text-xs text-slate-500">No matching indices found.</span>}
      </div>
    </section>
  );
}
