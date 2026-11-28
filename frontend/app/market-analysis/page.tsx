"use client";
import { useEffect, useMemo, useState } from "react";
import { Row, useJSON } from "@/lib/data";
import { getAvailableIndexes, sortIndexesForDisplay } from "@/lib/index-registry";
import { classifyIndex } from "@/lib/market-analysis";
import IndexComparison from "@/components/market-analysis/IndexComparison";
import IndexHeatmap from "@/components/market-analysis/IndexHeatmap";
import IndexSelector from "@/components/market-analysis/IndexSelector";
import SelectedIndexCard from "@/components/market-analysis/SelectedIndexCard";

export default function MarketAnalysisPage() {
  const snap = useJSON<{ rows: Row[] }>("indicators/snapshot_indexes.json");
  const names = useJSON<{ code: string; name: string }[]>("indexes.json");
  const overviewRows = useMemo(() => snap.data?.rows ?? [], [snap.data]);

  const indexes = useMemo(() => {
    const reg = getAvailableIndexes(overviewRows);
    const byCode = new Map((names.data ?? []).map((n) => [n.code, n.name]));
    const merged = reg.map((r) => ({ ...r, name: byCode.get(r.symbol) || r.name }));
    // Include any index in indexes.json even if snapshot_indexes.json doesn't have it yet
    const seen = new Set(merged.map((m) => m.symbol));
    for (const n of names.data ?? []) {
      if (!seen.has(n.code)) {
        merged.push({ ...classifyIndex(n.code), name: n.name || n.code, latestClose: null, dailyChangePct: null, latestDate: null });
      }
    }
    return merged.length ? merged : ["VNINDEX", "VN30", "HNXINDEX", "UPCOMINDEX"].map(classifyIndex);
  }, [overviewRows, names.data]);

  const [selectedList, setSelectedList] = useState<string[]>(["VNINDEX"]);
  const [favorites, setFavorites] = useState<string[]>([]);
  const [cols, setCols] = useState<1 | 2 | 3>(1);

  useEffect(() => {
    try {
      const f = JSON.parse(localStorage.getItem("vn_idx_favs") || "[]");
      const s = JSON.parse(localStorage.getItem("vn_idx_selected") || "[]");
      if (Array.isArray(f)) setFavorites(f);
      if (Array.isArray(s) && s.length > 0) setSelectedList(s);
    } catch {}
  }, []);

  const persistSelected = (next: string[]) => {
    setSelectedList(next);
    try { localStorage.setItem("vn_idx_selected", JSON.stringify(next)); } catch {}
  };

  const toggleIndex = (sym: string) => {
    const next = selectedList.includes(sym) ? selectedList.filter((x) => x !== sym) : [...selectedList, sym];
    persistSelected(next);
  };

  const toggleFavorite = (sym: string) => {
    setFavorites((prev) => {
      const next = prev.includes(sym) ? prev.filter((x) => x !== sym) : [...prev, sym];
      try { localStorage.setItem("vn_idx_favs", JSON.stringify(next)); } catch {}
      return next;
    });
  };

  const gridCls = cols === 1 ? "grid-cols-1" : cols === 2 ? "grid-cols-1 lg:grid-cols-2" : "grid-cols-1 lg:grid-cols-3";

  return (
    <main className="mx-auto max-w-[1440px] space-y-4 px-4 py-4 lg:px-6">
      <IndexSelector
        indexes={indexes}
        selectedList={selectedList}
        onToggle={toggleIndex}
        onSelectAll={(syms) => persistSelected([...new Set([...selectedList, ...syms])])}
        onClearAll={() => persistSelected([])}
        favorites={favorites}
        onToggleFavorite={toggleFavorite}
      />

      {selectedList.length > 1 && (
        <div className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-900 px-4 py-2 text-xs">
          <span className="font-medium text-slate-300">
            Displaying {selectedList.length} independent index dashboards
          </span>
          <div className="flex items-center gap-1">
            <span className="mr-1 text-slate-400">Columns:</span>
            {([1, 2, 3] as const).map((c) => (
              <button
                key={c}
                type="button"
                onClick={() => setCols(c)}
                className={`rounded px-2 py-0.5 font-semibold ${cols === c ? "bg-blue-600 text-white" : "bg-slate-950 text-slate-400 hover:text-slate-200"}`}
              >
                {c}
              </button>
            ))}
          </div>
        </div>
      )}

      {selectedList.length === 0 ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-8 text-center text-sm text-slate-400">
          No indices selected. Choose one or more indices from the selector above to begin technical analysis.
        </div>
      ) : (
        <div className={`grid gap-4 ${gridCls}`}>
          {selectedList.map((sym, idx) => {
            const meta = indexes.find((i) => i.symbol === sym) ?? classifyIndex(sym);
            return (
              <SelectedIndexCard
                key={sym}
                meta={meta}
                defaultExpanded={idx < 5}
                showFullDetails={selectedList.length === 1 || cols === 1}
                onRemove={toggleIndex}
              />
            );
          })}
        </div>
      )}

      <IndexComparison indexes={indexes} initial={selectedList[0] ?? "VNINDEX"} />
      <IndexHeatmap
        indexes={indexes}
        overviewRows={overviewRows}
        selected={selectedList[0] ?? ""}
        onSelect={(sym) => {
          if (!selectedList.includes(sym)) persistSelected([...selectedList, sym]);
        }}
      />
    </main>
  );
}
