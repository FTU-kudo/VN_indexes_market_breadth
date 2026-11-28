"use client";
import { useEffect, useMemo, useState } from "react";
import { Columnar, Row, useJSON } from "@/lib/data";
import { getAvailableIndexes, getIndexAvailability } from "@/lib/index-registry";
import { classifyIndex, computePerfStats, extractOhlcv } from "@/lib/market-analysis";
import IndexSelector from "@/components/market-analysis/IndexSelector";
import IndexSummary from "@/components/market-analysis/IndexSummary";
import IndexPriceChart from "@/components/market-analysis/IndexPriceChart";
import IndicatorPanels from "@/components/market-analysis/IndicatorPanels";
import TechnicalSummary from "@/components/market-analysis/TechnicalSummary";
import IndexComparison from "@/components/market-analysis/IndexComparison";
import IndexHeatmap from "@/components/market-analysis/IndexHeatmap";
import PerformanceStatistics from "@/components/market-analysis/PerformanceStatistics";

export default function MarketAnalysisPage() {
  const overview = useJSON<{ indexes?: Row[]; rows?: Row[] } | Row[]>("overview.json");
  const overviewRows = useMemo(() => {
    if (!overview.data) return [];
    if (Array.isArray(overview.data)) return overview.data;
    return overview.data.indexes ?? overview.data.rows ?? [];
  }, [overview.data]);

  const indexes = useMemo(() => {
    const reg = getAvailableIndexes(overviewRows);
    return reg.length ? reg : ["VNINDEX", "VN30", "HNXINDEX", "UPCOMINDEX"].map(classifyIndex);
  }, [overviewRows]);

  const [selected, setSelected] = useState("VNINDEX");
  const [favorites, setFavorites] = useState<string[]>([]);
  const [recent, setRecent] = useState<string[]>([]);

  useEffect(() => {
    try {
      const f = JSON.parse(localStorage.getItem("vn_idx_favs") || "[]");
      const r = JSON.parse(localStorage.getItem("vn_idx_recent") || "[]");
      const last = localStorage.getItem("vn_idx_last");
      if (Array.isArray(f)) setFavorites(f);
      if (Array.isArray(r)) setRecent(r);
      if (last) setSelected(last);
    } catch {}
  }, []);

  const handleSelect = (sym: string) => {
    setSelected(sym);
    try { localStorage.setItem("vn_idx_last", sym); } catch {}
    setRecent((prev) => {
      const next = [sym, ...prev.filter((x) => x !== sym)].slice(0, 8);
      try { localStorage.setItem("vn_idx_recent", JSON.stringify(next)); } catch {}
      return next;
    });
  };

  const toggleFavorite = (sym: string) => {
    setFavorites((prev) => {
      const next = prev.includes(sym) ? prev.filter((x) => x !== sym) : [...prev, sym];
      try { localStorage.setItem("vn_idx_favs", JSON.stringify(next)); } catch {}
      return next;
    });
  };

  const idxCol = useJSON<Columnar>(`indicators/indexes/${selected}.json`);
  const series = useMemo(() => extractOhlcv(idxCol.data), [idxCol.data]);
  const stats = useMemo(() => (series ? computePerfStats(series) : null), [series]);
  const availability = useMemo(() => getIndexAvailability(series), [series]);

  return (
    <main className="mx-auto max-w-[1440px] space-y-4 px-4 py-4 lg:px-6">
      <IndexSelector
        indexes={indexes}
        selected={selected}
        onSelect={handleSelect}
        favorites={favorites}
        onToggleFavorite={toggleFavorite}
        recent={recent}
        latestClose={stats?.latestClose}
        dailyPts={stats?.dailyChangePts}
        dailyPct={stats?.dailyChangePct}
        volume={series ? series.v[series.v.length - 1] : null}
        lastDate={series ? series.dates[series.dates.length - 1] : null}
      />

      {idxCol.loading && (
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-8 text-center text-sm text-slate-400">
          Loading historical OHLCV data for {selected}...
        </div>
      )}

      {!idxCol.loading && availability.status === "UNAVAILABLE" && (
        <div className="rounded-xl border border-rose-900/50 bg-rose-950/20 p-6 text-center text-sm text-rose-300">
          <b>{selected}</b>: {availability.reason}
        </div>
      )}

      {!idxCol.loading && (availability.status === "PARTIAL" || availability.status === "STALE") && (
        <div className="rounded-lg border border-amber-800/50 bg-amber-950/20 px-4 py-2 text-xs text-amber-300">
          <b>{availability.status}:</b> {availability.reason}
        </div>
      )}

      {series && (
        <>
          <IndexSummary stats={stats} />
          <IndexPriceChart data={series} symbol={selected} />
          <IndicatorPanels data={series} />
          <TechnicalSummary data={series} stats={stats} />
          <PerformanceStatistics stats={stats} bars={series.c.length} />
        </>
      )}

      <IndexComparison indexes={indexes} initial={selected} />
      <IndexHeatmap indexes={indexes} overviewRows={overviewRows} selected={selected} onSelect={handleSelect} />
    </main>
  );
}
