"use client";
import { Check, ChevronDown, Search, Star, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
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
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [cat, setCat] = useState<"All" | IndexCategory>("All");
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onDown = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, []);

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
    <section ref={wrapRef} className="relative rounded-xl border border-slate-800/70 bg-slate-900/60 px-4 py-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        {/* Left: Compact Combobox Trigger + Selected Chips */}
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            className="inline-flex h-8 shrink-0 items-center gap-2 rounded-lg border border-slate-700/80 bg-slate-950/80 px-3 text-xs font-semibold text-slate-100 transition hover:border-blue-500/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/30"
          >
            <Search className="h-3.5 w-3.5 text-blue-400" />
            <span>Indices ({selectedList.length}/{indexes.length})</span>
            <ChevronDown className={`h-3.5 w-3.5 text-slate-400 transition-transform ${open ? "rotate-180" : ""}`} />
          </button>

          <div className="flex flex-wrap items-center gap-1.5">
            {selectedList.map((sym) => (
              <span
                key={sym}
                className="inline-flex h-6 items-center gap-1 rounded-md border border-blue-500/30 bg-blue-500/15 px-2 text-[11px] font-semibold text-blue-300"
              >
                {sym}
                <button
                  type="button"
                  onClick={() => onToggle(sym)}
                  aria-label={`Remove ${sym}`}
                  className="rounded p-0.5 text-blue-300/80 transition hover:bg-blue-500/25 hover:text-white focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-blue-400"
                >
                  <X className="h-3 w-3" />
                </button>
              </span>
            ))}
          </div>
        </div>

        {/* Right: Quick Actions */}
        <div className="flex shrink-0 items-center gap-1.5 text-[11px]">
          <button
            type="button"
            onClick={() => onSelectAll(filtered.map((i) => i.symbol))}
            className="h-7 rounded-md border border-slate-800 bg-slate-950/70 px-2.5 font-medium text-slate-300 transition hover:border-slate-700 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/30"
          >
            Select All ({filtered.length})
          </button>
          <button
            type="button"
            onClick={onClearAll}
            className="h-7 rounded-md border border-slate-800 bg-slate-950/70 px-2.5 font-medium text-slate-400 transition hover:border-slate-700 hover:text-slate-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/30"
          >
            Clear
          </button>
        </div>
      </div>

      {/* Dropdown Combobox Popover */}
      {open && (
        <div className="absolute left-4 top-full z-40 mt-1.5 w-full max-w-2xl rounded-xl border border-slate-800 bg-slate-900 p-3 shadow-2xl">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2.5">
            <div className="relative flex-1 min-w-[180px]">
              <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search index code or name..."
                autoFocus
                className="h-8 w-full rounded-md border border-slate-800 bg-slate-950 pl-8 pr-2.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-blue-500 focus:outline-none"
              />
            </div>
            <div className="flex flex-wrap items-center gap-1">
              {CATS.map((c) => (
                <button
                  key={c}
                  type="button"
                  onClick={() => setCat(c)}
                  className={`rounded-md px-2 py-1 text-[11px] font-medium transition ${
                    cat === c ? "bg-blue-600 text-white" : "bg-slate-950 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {c}
                </button>
              ))}
            </div>
          </div>

          <div className="mt-2.5 grid max-h-64 grid-cols-2 gap-1.5 overflow-y-auto sm:grid-cols-3">
            {filtered.map((idx) => {
              const active = selectedList.includes(idx.symbol);
              const fav = favorites.includes(idx.symbol);
              return (
                <div
                  key={idx.symbol}
                  className={`flex items-center justify-between rounded-md border px-2 py-1.5 text-xs transition ${
                    active
                      ? "border-blue-500/50 bg-blue-500/15 text-blue-200"
                      : "border-slate-800/80 bg-slate-950/60 text-slate-300 hover:border-slate-700 hover:bg-slate-800/60"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => onToggle(idx.symbol)}
                    className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
                    title={`${idx.name} (${idx.category})`}
                  >
                    <span className={`flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded border ${active ? "border-blue-400 bg-blue-600 text-white" : "border-slate-600"}`}>
                      {active && <Check className="h-2.5 w-2.5" />}
                    </span>
                    <span className="truncate font-semibold">{idx.symbol}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onToggleFavorite(idx.symbol)}
                    aria-label={`Favorite ${idx.symbol}`}
                    className="ml-1 shrink-0 text-slate-500 hover:text-amber-400"
                  >
                    <Star className={`h-3 w-3 ${fav ? "fill-amber-400 text-amber-400" : ""}`} />
                  </button>
                </div>
              );
            })}
            {filtered.length === 0 && <p className="col-span-full py-4 text-center text-xs text-slate-500">No matching indices found.</p>}
          </div>
        </div>
      )}
    </section>
  );
}
