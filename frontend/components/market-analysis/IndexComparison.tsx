"use client";
import { createChart, ColorType, Time } from "lightweight-charts";
import { useEffect, useMemo, useRef, useState } from "react";
import { Columnar, getJSON } from "@/lib/data";
import { extractOhlcv, IndexMeta, OhlcvSeries } from "@/lib/market-analysis";

const COLORS = ["#3b82f6", "#10b981", "#f59e0b", "#a855f7", "#f43f5e"];

export default function IndexComparison({ indexes, initial }: { indexes: IndexMeta[]; initial: string }) {
  const [selected, setSelected] = useState<string[]>(() => [initial, "VN30", "HNXINDEX"].filter((v, i, a) => a.indexOf(v) === i));
  const [mode, setMode] = useState<"perf" | "price" | "rs">("perf");
  const [cache, setCache] = useState<Record<string, OhlcvSeries>>({});
  const chartRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    selected.forEach((sym) => {
      if (cache[sym]) return;
      getJSON<Columnar>(`indicators/indexes/${sym}.json`).then((col) => {
        const ex = extractOhlcv(col);
        if (ex) setCache((prev) => ({ ...prev, [sym]: ex }));
      });
    });
  }, [selected, cache]);

  const toggleSym = (sym: string) => {
    setSelected((prev) =>
      prev.includes(sym) ? (prev.length > 1 ? prev.filter((x) => x !== sym) : prev) : prev.length < 5 ? [...prev, sym] : prev
    );
  };

  const aligned = useMemo(() => {
    const ready = selected.filter((s) => cache[s]);
    if (!ready.length) return null;
    // Trading-date intersection (no forward-filling)
    let common = new Set(cache[ready[0]].dates);
    for (let i = 1; i < ready.length; i++) {
      const s = new Set(cache[ready[i]].dates);
      common = new Set([...common].filter((d) => s.has(d)));
    }
    const dates = [...common].sort().slice(-252);
    if (!dates.length) return null;

    const maps = Object.fromEntries(
      ready.map((sym) => {
        const m = new Map<string, number>();
        cache[sym].dates.forEach((d, i) => m.set(d, cache[sym].c[i]));
        return [sym, m];
      })
    );
    return { ready, dates, maps };
  }, [selected, cache]);

  useEffect(() => {
    const el = chartRef.current;
    if (!el || !aligned) return;
    const chart = createChart(el, {
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: "#94a3b8" },
      grid: { vertLines: { color: "rgba(148,163,184,0.08)" }, horzLines: { color: "rgba(148,163,184,0.08)" } },
      width: el.clientWidth,
      height: 300,
      // Same reason as the price chart: without a locale the library falls back to the browser
      // language and the timeline reads "Tháng 7" instead of "Jul" for Vietnamese visitors.
      localization: { locale: "en-US" },
    });

    const baseSym = aligned.ready[0];
    aligned.ready.forEach((sym, idx) => {
      const m = aligned.maps[sym];
      const baseM = aligned.maps[baseSym];
      const first = m.get(aligned.dates[0]) ?? 1;
      const firstBase = baseM.get(aligned.dates[0]) ?? 1;
      const ls = chart.addLineSeries({ color: COLORS[idx % COLORS.length], lineWidth: 2, title: sym });
      ls.setData(
        aligned.dates.map((d) => {
          const val = m.get(d)!;
          const bVal = baseM.get(d)!;
          const y = mode === "perf" ? (val / first) * 100 : mode === "rs" ? ((val / first) / (bVal / firstBase)) * 100 : val;
          return { time: d as Time, value: y };
        })
      );
    });
    chart.timeScale().fitContent();
    const onResize = () => chartRef.current && chart.applyOptions({ width: chartRef.current.clientWidth });
    window.addEventListener("resize", onResize);
    return () => { window.removeEventListener("resize", onResize); chart.remove(); };
  }, [aligned, mode]);

  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
        <div>
          <h3 className="text-sm font-bold text-slate-100">Multi-Index Comparison (up to 5, Trading-Date Aligned)</h3>
          <p className="text-[11px] text-slate-400">Normalized to 100 at start of common 252D window; no artificial forward-filling.</p>
        </div>
        <div className="inline-flex rounded-md border border-slate-800 bg-slate-950 p-0.5 text-xs">
          {(["perf", "price", "rs"] as const).map((m) => (
            <button key={m} type="button" onClick={() => setMode(m)} className={`rounded px-2.5 py-1 font-medium ${mode === m ? "bg-blue-600 text-white" : "text-slate-400"}`}>
              {m === "perf" ? "Normalized (100)" : m === "price" ? "Price" : `Rel. Strength vs ${selected[0]}`}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-3 flex flex-wrap gap-1.5">
        {indexes.slice(0, 18).map((idx) => {
          const on = selected.includes(idx.symbol);
          return (
            <button
              key={idx.symbol}
              type="button"
              onClick={() => toggleSym(idx.symbol)}
              className={`rounded border px-2 py-0.5 text-[11px] font-semibold ${on ? "border-blue-500 bg-blue-600 text-white" : "border-slate-800 bg-slate-950 text-slate-400 hover:text-slate-200"}`}
            >
              {idx.symbol}
            </button>
          );
        })}
      </div>

      <div ref={chartRef} className="mt-3 w-full" />
    </section>
  );
}
