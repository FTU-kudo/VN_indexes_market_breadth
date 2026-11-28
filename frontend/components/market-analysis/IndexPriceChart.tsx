"use client";
import { createChart, ColorType, IChartApi, Time } from "lightweight-charts";
import { useEffect, useMemo, useRef, useState } from "react";
import { fmt } from "@/lib/data";
import { OhlcvSeries } from "@/lib/market-analysis";
import { bollinger, ema, ichimoku, parabolicSar, sma, supertrend } from "@/lib/ta";

type Mode = "candle" | "line" | "area";
type Range = "1M" | "3M" | "6M" | "1Y" | "2Y" | "ALL" | "CUSTOM";

function timeToDateStr(t: Time): string {
  if (typeof t === "string") return t.slice(0, 10);
  if (typeof t === "number") return new Date(t * 1000).toISOString().slice(0, 10);
  return `${t.year}-${String(t.month).padStart(2, "0")}-${String(t.day).padStart(2, "0")}`;
}

const DAILY_FMT = new Intl.DateTimeFormat("vi-VN", {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  timeZone: "UTC",
});

function formatDailyCrosshair(t: Time): string {
  const s = timeToDateStr(t);
  const d = new Date(`${s}T00:00:00Z`);
  return Number.isNaN(d.getTime()) ? s : DAILY_FMT.format(d);
}

const OVERLAY_DEFS = [
  { key: "sma10", label: "SMA 10", color: "#38bdf8" },
  { key: "sma20", label: "SMA 20", color: "#f59e0b" },
  { key: "sma50", label: "SMA 50", color: "#a855f7" },
  { key: "sma100", label: "SMA 100", color: "#ec4899" },
  { key: "sma200", label: "SMA 200", color: "#ef4444" },
  { key: "ema9", label: "EMA 9", color: "#22d3ee" },
  { key: "ema12", label: "EMA 12", color: "#10b981" },
  { key: "ema20", label: "EMA 20", color: "#fbbf24" },
  { key: "ema26", label: "EMA 26", color: "#8b5cf6" },
  { key: "ema50", label: "EMA 50", color: "#f43f5e" },
  { key: "bb", label: "Bollinger (20,2)", color: "#64748b" },
  { key: "ichimoku", label: "Ichimoku", color: "#14b8a6" },
  { key: "psar", label: "Parabolic SAR", color: "#eab308" },
  { key: "supertrend", label: "Supertrend", color: "#22c55e" },
] as const;

type OverlayKey = (typeof OVERLAY_DEFS)[number]["key"];

export default function IndexPriceChart({ data, symbol }: { data: OhlcvSeries; symbol: string }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [mode, setMode] = useState<Mode>("candle");
  const [range, setRange] = useState<Range>("1Y");
  const [customFrom, setCustomFrom] = useState("");
  const [customTo, setCustomTo] = useState("");
  const [active, setActive] = useState<Record<OverlayKey, boolean>>({
    sma10: false, sma20: true, sma50: true, sma100: false, sma200: false,
    ema9: false, ema12: false, ema20: false, ema26: false, ema50: false,
    bb: false, ichimoku: false, psar: false, supertrend: false,
  });
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  const toggle = (k: OverlayKey) => setActive((prev) => ({ ...prev, [k]: !prev[k] }));

  const overlays = useMemo(() => {
    const { c, h, l } = data;
    return {
      sma10: sma(c, 10),
      sma20: sma(c, 20),
      sma50: sma(c, 50),
      sma100: sma(c, 100),
      sma200: sma(c, 200),
      ema9: ema(c, 9),
      ema12: ema(c, 12),
      ema20: ema(c, 20),
      ema26: ema(c, 26),
      ema50: ema(c, 50),
      bb: bollinger(c, 20, 2),
      ichimoku: ichimoku(h, l),
      psar: parabolicSar(h, l),
      supertrend: supertrend(h, l, c, 10, 3),
    };
  }, [data]);

  const applyRange = (chart: IChartApi, r: Range) => {
    const n = data.dates.length;
    if (!n) return;
    if (r === "CUSTOM" && customFrom && customTo) {
      const fromIdx = data.dates.findIndex((d) => d >= customFrom);
      let toIdx = n - 1;
      for (let i = n - 1; i >= 0; i--) { if (data.dates[i] <= customTo) { toIdx = i; break; } }
      if (fromIdx >= 0 && toIdx >= fromIdx) {
        chart.timeScale().setVisibleLogicalRange({ from: fromIdx, to: toIdx });
        return;
      }
    }
    const bars: Record<Exclude<Range, "CUSTOM">, number> = { "1M": 22, "3M": 65, "6M": 130, "1Y": 252, "2Y": 504, ALL: n };
    const count = Math.min(bars[r === "CUSTOM" ? "ALL" : r], n);
    chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, n - count), to: n - 1 });
  };

  useEffect(() => {
    const el = containerRef.current;
    if (!el || !data.dates.length) return;

    const chart = createChart(el, {
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: "#94a3b8" },
      grid: { vertLines: { color: "rgba(148,163,184,0.08)" }, horzLines: { color: "rgba(148,163,184,0.08)" } },
      width: el.clientWidth,
      height: 430,
      crosshair: { mode: 1 },
      timeScale: { borderColor: "rgba(148,163,184,0.2)", timeVisible: true },
      rightPriceScale: { borderColor: "rgba(148,163,184,0.2)" },
    });
    chartRef.current = chart;

    if (mode === "candle") {
      const s = chart.addCandlestickSeries({
        upColor: "#10b981", downColor: "#f43f5e",
        borderUpColor: "#10b981", borderDownColor: "#f43f5e",
        wickUpColor: "#10b981", wickDownColor: "#f43f5e",
      });
      s.setData(data.dates.map((d, i) => ({ time: d as Time, open: data.o[i], high: data.h[i], low: data.l[i], close: data.c[i] })));
    } else if (mode === "area") {
      const s = chart.addAreaSeries({
        lineColor: "#3b82f6",
        topColor: "rgba(59, 130, 246, 0.35)",
        bottomColor: "rgba(59, 130, 246, 0.02)",
        lineWidth: 2,
      });
      s.setData(data.dates.map((d, i) => ({ time: d as Time, value: data.c[i] })));
    } else {
      const s = chart.addLineSeries({ color: "#3b82f6", lineWidth: 2 });
      s.setData(data.dates.map((d, i) => ({ time: d as Time, value: data.c[i] })));
    }

    const addLine = (arr: (number | null)[], color: string, title: string, lineWidth: 1 | 2 = 1) => {
      const pts = data.dates
        .map((d, i) => (arr[i] !== null ? { time: d as Time, value: arr[i] as number } : null))
        .filter((x): x is { time: Time; value: number } => x !== null);
      if (!pts.length) return;
      const ls = chart.addLineSeries({ color, lineWidth, title, priceLineVisible: false, lastValueVisible: false });
      ls.setData(pts);
    };

    (["sma10", "sma20", "sma50", "sma100", "sma200", "ema9", "ema12", "ema20", "ema26", "ema50"] as const).forEach((k) => {
      if (active[k]) {
        const def = OVERLAY_DEFS.find((d) => d.key === k)!;
        addLine(overlays[k], def.color, def.label);
      }
    });
    if (active.bb) {
      addLine(overlays.bb.up, "#64748b", "BB Upper");
      addLine(overlays.bb.mid, "#94a3b8", "BB Mid");
      addLine(overlays.bb.lo, "#64748b", "BB Lower");
    }
    if (active.ichimoku) {
      addLine(overlays.ichimoku.tenkan, "#38bdf8", "Tenkan");
      addLine(overlays.ichimoku.kijun, "#f43f5e", "Kijun");
      addLine(overlays.ichimoku.senkouA, "#10b981", "Senkou A");
      addLine(overlays.ichimoku.senkouB, "#f59e0b", "Senkou B");
    }
    if (active.psar) addLine(overlays.psar, "#eab308", "PSAR");
    if (active.supertrend) addLine(overlays.supertrend.line, "#22c55e", "Supertrend", 2);

    applyRange(chart, range);

    const byDate = new Map<string, number>();
    data.dates.forEach((d, i) => byDate.set(d, i));
    chart.subscribeCrosshairMove((param) => {
      if (!param.time) { setHoverIdx(null); return; }
      const idx = byDate.get(timeToDateStr(param.time));
      setHoverIdx(idx !== undefined ? idx : null);
    });

    const onResize = () => {
      if (containerRef.current) chart.applyOptions({ width: containerRef.current.clientWidth });
    };
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.remove();
    };
  }, [data, mode, active, overlays]);

  useEffect(() => {
    if (chartRef.current) applyRange(chartRef.current, range);
  }, [range]);

  const activeIdx = hoverIdx ?? (data.c.length > 0 ? data.c.length - 1 : -1);
  const shown = activeIdx >= 0 ? { date: data.dates[activeIdx], o: data.o[activeIdx], h: data.h[activeIdx], l: data.l[activeIdx], c: data.c[activeIdx], v: data.v[activeIdx] } : null;

  const getOverlayValue = (k: OverlayKey): string | null => {
    if (activeIdx < 0) return null;
    if (k === "bb") {
      const u = overlays.bb.up[activeIdx], m = overlays.bb.mid[activeIdx], l = overlays.bb.lo[activeIdx];
      return u !== null && m !== null && l !== null ? `${fmt(u)} / ${fmt(m)} / ${fmt(l)}` : null;
    }
    if (k === "ichimoku") {
      const t = overlays.ichimoku.tenkan[activeIdx], kj = overlays.ichimoku.kijun[activeIdx];
      return t !== null && kj !== null ? `${fmt(t)} / ${fmt(kj)}` : null;
    }
    if (k === "supertrend") return overlays.supertrend.line[activeIdx] !== null ? fmt(overlays.supertrend.line[activeIdx]) : null;
    const arr = overlays[k] as (number | null)[];
    return arr[activeIdx] !== null ? fmt(arr[activeIdx]) : null;
  };

  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900 p-4 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-bold text-slate-100">{symbol} Price Chart</span>
          <div className="inline-flex rounded-md border border-slate-800 bg-slate-950 p-0.5 text-xs">
            <button type="button" onClick={() => setMode("candle")} className={`rounded px-2 py-1 font-medium ${mode === "candle" ? "bg-blue-600 text-white" : "text-slate-400"}`}>Candlestick</button>
            <button type="button" onClick={() => setMode("line")} className={`rounded px-2 py-1 font-medium ${mode === "line" ? "bg-blue-600 text-white" : "text-slate-400"}`}>Line</button>
            <button type="button" onClick={() => setMode("area")} className={`rounded px-2 py-1 font-medium ${mode === "area" ? "bg-blue-600 text-white" : "text-slate-400"}`}>Area</button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1 text-xs">
          {(["1M", "3M", "6M", "1Y", "2Y", "ALL"] as Range[]).map((r) => (
            <button
              key={r}
              type="button"
              onClick={() => setRange(r)}
              className={`rounded px-2.5 py-1 font-semibold ${range === r ? "bg-blue-600 text-white" : "bg-slate-950 text-slate-300 hover:bg-slate-800"}`}
            >
              {r}
            </button>
          ))}
          <input type="date" value={customFrom} onChange={(e) => { setCustomFrom(e.target.value); setRange("CUSTOM"); }} className="h-7 rounded border border-slate-800 bg-slate-950 px-1.5 text-[11px] text-slate-300" aria-label="From date" />
          <input type="date" value={customTo} onChange={(e) => { setCustomTo(e.target.value); setRange("CUSTOM"); }} className="h-7 rounded border border-slate-800 bg-slate-950 px-1.5 text-[11px] text-slate-300" aria-label="To date" />
          <button
            type="button"
            onClick={() => chartRef.current && applyRange(chartRef.current, range)}
            className="ml-1 rounded border border-slate-800 bg-slate-950 px-2.5 py-1 text-slate-300 hover:bg-slate-800"
          >
            Reset Zoom
          </button>
        </div>
      </div>

      {/* OHLCV Readout */}
      {shown && (
        <div className="mt-2 flex flex-wrap gap-4 text-xs tabular-nums text-slate-300">
          <span className="font-semibold text-slate-100">{shown.date}</span>
          <span>O: <b>{fmt(shown.o)}</b></span>
          <span>H: <b>{fmt(shown.h)}</b></span>
          <span>L: <b>{fmt(shown.l)}</b></span>
          <span>C: <b>{fmt(shown.c)}</b></span>
          <span>Vol: <b>{shown.v.toLocaleString("en-US")}</b></span>
        </div>
      )}

      {/* Overlays */}
      <div className="mt-2 flex flex-wrap gap-1.5">
        {OVERLAY_DEFS.map((ov) => (
          <button
            key={ov.key}
            type="button"
            onClick={() => toggle(ov.key)}
            className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[11px] font-medium transition ${
              active[ov.key] ? "border-slate-600 bg-slate-800 text-slate-100" : "border-slate-800 bg-slate-950 text-slate-400 hover:text-slate-200"
            }`}
          >
            <span className="h-2 w-2 rounded-full" style={{ backgroundColor: ov.color }} />
            {ov.label}
          </button>
        ))}
      </div>

      <div ref={containerRef} className="mt-3 w-full" />
    </section>
  );
}
