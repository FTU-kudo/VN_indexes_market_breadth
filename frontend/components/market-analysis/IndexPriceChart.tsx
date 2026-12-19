"use client";
import { createChart, ColorType } from "lightweight-charts";
import type { IChartApi, ISeriesApi, LogicalRange, Time } from "lightweight-charts";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { fmt } from "@/lib/data";
import type { OhlcvSeries } from "@/lib/market-analysis";
import { dateFromChartTime, dayChange, formatDayChange, formatTradingDate, signedNumber } from "@/lib/chart-time";
import type { ChartTime } from "@/lib/chart-time";
import {
  GROUP_LABELS,
  INDICATOR_DEFS,
  buildPartLookup,
  computeChartIndicators,
  defaultActiveIndicators,
  formatIndicatorValue,
  partId,
  valueOn,
} from "@/lib/chart-indicators";
import type { ComputedIndicators, IndicatorGroup } from "@/lib/chart-indicators";
import IndicatorBoard from "./indicators/IndicatorBoard";

type Mode = "candle" | "line" | "area";
type Range = "1M" | "3M" | "6M" | "1Y" | "2Y" | "ALL" | "CUSTOM";

// Indicator chips are grouped so ~30 switches stay readable; all groups write to the same `active` state.
const CHIP_GROUPS: { group: IndicatorGroup; title: string; keys: string[] }[] = [
  { group: "overlay", title: "Overlays", keys: INDICATOR_DEFS.filter((d) => d.group === "overlay").map((d) => d.key) },
  { group: "momentum", title: "Momentum & trend", keys: INDICATOR_DEFS.filter((d) => d.group === "momentum" || d.group === "trend").map((d) => d.key) },
  { group: "volume", title: "Volatility & volume", keys: INDICATOR_DEFS.filter((d) => d.group === "volatility" || d.group === "volume").map((d) => d.key) },
];

const READOUT_GROUPS: IndicatorGroup[] = ["overlay", "momentum", "trend", "volatility", "volume"];

export default function IndexPriceChart({ data, symbol }: { data: OhlcvSeries; symbol: string }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const overlayRefs = useRef<Map<string, ISeriesApi<"Line">>>(new Map());
  const savedViewRef = useRef<{ dataset: string; range: LogicalRange | null } | null>(null);
  const [mode, setMode] = useState<Mode>("candle");
  const [range, setRange] = useState<Range>("1Y");
  const [customFrom, setCustomFrom] = useState("");
  const [customTo, setCustomTo] = useState("");
  const [active, setActive] = useState<Record<string, boolean>>(defaultActiveIndicators);
  // The crosshair is tracked as a *trading date*, not an array index: every displayed value is then
  // looked up by date, so a gap or a re-ordered dataset can never show a neighbouring bar's value.
  const [hoverDate, setHoverDate] = useState<string | null>(null);

  // Read inside the chart effect without making it a dependency (that is what forced a full
  // chart re-init on every indicator toggle before).
  const activeRef = useRef(active);
  activeRef.current = active;

  const toggle = (k: string) => setActive((prev) => ({ ...prev, [k]: !prev[k] }));

  // Computed once per dataset load — the crosshair handler never recalculates anything.
  const computed: ComputedIndicators = useMemo(() => computeChartIndicators(data), [data]);
  const lookup = useMemo(() => buildPartLookup(data.dates, computed), [data, computed]);
  const dateIndex = useMemo(() => {
    const m = new Map<string, number>();
    data.dates.forEach((d, i) => m.set(d, i));
    return m;
  }, [data]);

  const applyRange = useCallback(
    (chart: IChartApi, r: Range) => {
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
    },
    [data, customFrom, customTo],
  );

  // Latest range helpers, read by the create effect without becoming its dependency
  // (otherwise typing in the date inputs would tear the chart down on every keystroke).
  const applyRangeRef = useRef(applyRange);
  applyRangeRef.current = applyRange;
  const rangeRef = useRef(range);
  rangeRef.current = range;

  useEffect(() => {
    const el = containerRef.current;
    if (!el || !data.dates.length) return;

    const dataset = `${symbol}:${data.dates[0]}:${data.dates.length}`;
    const chart = createChart(el, {
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: "#94a3b8" },
      grid: { vertLines: { color: "rgba(148,163,184,0.08)" }, horzLines: { color: "rgba(148,163,184,0.08)" } },
      width: el.clientWidth,
      height: 430,
      crosshair: { mode: 1 },
      timeScale: {
        borderColor: "rgba(148,163,184,0.2)",
        // Daily bars carry a 00:00 UTC timestamp. With timeVisible the built-in formatter renders the
        // clock part too ("30 Oct '26 00:00:00"); turning it off is the root fix for the suffix.
        timeVisible: false,
        secondsVisible: false,
      },
      // locale is pinned to "en-US": the library defaults to navigator.language, which rendered the
      // axis and crosshair month names in Vietnamese ("Tháng 12") for vi-VN visitors. It also drives
      // the axis tick marks (Dec / 2026 / 3), so the whole timeline stays English.
      //
      // timeFormatter additionally guarantees a date-only label. In lightweight-charts 4.2 it feeds
      // *only* the crosshair label (tick marks use tickMarkFormatter), and it receives the original
      // time ("2026-10-30"), which we print as-is: no UTC+7 conversion, no day shift.
      localization: {
        locale: "en-US",
        timeFormatter: (t: Time) => formatTradingDate(t as ChartTime),
      },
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

    // Every price-scale overlay is created once, hidden or not. Toggling a chip only flips `visible`,
    // so the chart is never re-created (zoom/pan/crosshair survive). Hidden series are excluded from
    // autoscale by lightweight-charts, so the visible y-range is identical to adding only active ones.
    const seriesMap = new Map<string, ISeriesApi<"Line">>();
    for (const def of INDICATOR_DEFS) {
      if (!def.draw) continue;
      const arrays = computed[def.key];
      if (!arrays) continue;
      def.parts.forEach((part, p) => {
        const arr = arrays[p];
        if (!arr) return;
        const points = data.dates
          .map((d, i) => (arr[i] !== null && arr[i] !== undefined ? { time: d as Time, value: arr[i] as number } : null))
          .filter((x): x is { time: Time; value: number } => x !== null);
        if (!points.length) return;
        const ls = chart.addLineSeries({
          color: part.color,
          lineWidth: part.width ?? 1,
          title: part.label,
          priceLineVisible: false,
          lastValueVisible: false,
          visible: !!activeRef.current[def.key],
        });
        ls.setData(points);
        seriesMap.set(partId(def.key, p), ls);
      });
    }
    overlayRefs.current = seriesMap;

    const saved = savedViewRef.current;
    if (saved && saved.dataset === dataset && saved.range) {
      chart.timeScale().setVisibleLogicalRange(saved.range);
    } else {
      applyRangeRef.current(chart, rangeRef.current);
    }

    // Single subscription per chart instance; removed together with the chart.
    chart.subscribeCrosshairMove((param) => {
      const next = param.time === undefined ? null : dateFromChartTime(param.time as ChartTime);
      setHoverDate((prev) => (prev === next ? prev : next));
    });

    const onResize = () => {
      if (containerRef.current) chart.applyOptions({ width: containerRef.current.clientWidth });
    };
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      savedViewRef.current = { dataset, range: chart.timeScale().getVisibleLogicalRange() };
      overlayRefs.current = new Map();
      chart.remove();
      chartRef.current = null;
    };
    // `active` is intentionally absent: indicator toggles must not re-initialise the chart.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, mode, computed, symbol]);

  // Toggling an indicator = one applyOptions call per line series. No re-init, no data change.
  useEffect(() => {
    overlayRefs.current.forEach((series, id) => {
      const key = id.split("#")[0];
      series.applyOptions({ visible: !!active[key] });
    });
  }, [active]);

  useEffect(() => {
    if (chartRef.current) applyRange(chartRef.current, range);
  }, [range, applyRange]);

  const lastDate = data.dates.length ? data.dates[data.dates.length - 1] : null;
  const shownDate = hoverDate && dateIndex.has(hoverDate) ? hoverDate : hoverDate === null ? lastDate : null;
  const activeIdx = shownDate ? dateIndex.get(shownDate) : undefined;
  // Day's move for the shown bar: close against the previous session's close. Null on the first bar (no previous
  // close) and on a zero print, and rendered as "–" rather than as an invented 0.00%.
  const shownChange = activeIdx !== undefined && activeIdx > 0
    ? dayChange(data.c[activeIdx], data.c[activeIdx - 1])
    : null;
  const shown = shownDate && activeIdx !== undefined
    ? { date: shownDate, o: data.o[activeIdx], h: data.h[activeIdx], l: data.l[activeIdx], c: data.c[activeIdx], v: data.v[activeIdx] }
    : null;

  const activeDefs = INDICATOR_DEFS.filter((d) => active[d.key]);
  const readoutGroups = READOUT_GROUPS
    .map((g) => ({ group: g, defs: activeDefs.filter((d) => d.group === g) }))
    .filter((x) => x.defs.length > 0);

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

      {/* Crosshair panel: the bar under the cursor (or the last bar) plus every enabled indicator
          value for that exact trading date. Values come from the date-keyed lookup, never from the
          latest bar, and missing observations stay N/A. */}
      {shown && (
        <div className="mt-2 rounded-lg border border-slate-800/70 bg-slate-950/50 px-3 py-2" data-testid="crosshair-panel">
          <div className="flex flex-wrap items-baseline gap-x-3.5 gap-y-1 text-xs tabular-nums text-slate-300" data-testid="ohlcv-readout">
            <span
              className="rounded bg-slate-800/80 px-1.5 py-0.5 text-[11px] font-semibold text-slate-100"
              title={hoverDate === null ? "Latest bar" : "Bar under the crosshair"}
            >
              {formatTradingDate(shown.date)}
            </span>
            {([["O", shown.o], ["H", shown.h], ["L", shown.l]] as [string, number][]).map(([k, v]) => (
              <span key={k} className="text-slate-500">{k}: <b className="font-semibold text-slate-200">{fmt(v)}</b></span>
            ))}
            <span className="text-slate-500">
              C: <b className={`font-semibold ${shown.c >= shown.o ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"}`}>{fmt(shown.c)}</b>
            </span>
            <span className="text-slate-500">Vol: <b className="font-semibold text-slate-200">{shown.v.toLocaleString("en-US")}</b></span>
            <span
              className={`font-semibold ${
                shownChange === null ? "text-slate-500" : shownChange.abs > 0
                  ? "text-emerald-600 dark:text-emerald-400" : shownChange.abs < 0 ? "text-rose-600 dark:text-rose-400" : "text-slate-300"}`}
              data-testid="day-change"
              title="Close versus the previous session's close"
            >
              {shownChange === null ? "Chg: –" : `Chg: ${signedNumber(shownChange.abs)} (${formatDayChange(shownChange)})`}
            </span>
          </div>

          {activeDefs.length > 0 && (
            <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] tabular-nums" data-testid="indicator-readout">
              {readoutGroups.map(({ group, defs }, gi) => (
                <span key={group} className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
                  {gi > 0 && <span className="mr-1 h-3 w-px bg-slate-800" aria-hidden />}
                  <span className="text-[9px] font-semibold uppercase tracking-wider text-slate-500">{GROUP_LABELS[group]}</span>
                  {defs.map((def) => (
                    <span key={def.key} className="inline-flex items-center gap-1 rounded border border-slate-800/70 bg-slate-900/60 px-1.5 py-0.5">
                      {def.parts.map((part, p) => {
                        const v = valueOn(lookup, def.key, p, shown.date);
                        const text = formatIndicatorValue(v, part.format);
                        return (
                          <span
                            key={part.label}
                            className="inline-flex items-baseline gap-1"
                            data-indicator={`${def.key}.${p}`}
                            data-value={v === null ? "" : String(v)}
                            title={`${part.label} on ${shown.date}`}
                          >
                            <i className="inline-block h-1.5 w-1.5 rounded-full" style={{ backgroundColor: part.color }} aria-hidden />
                            <span className="text-slate-500">{part.label}</span>
                            <b className={v === null ? "font-medium text-slate-500" : "font-semibold text-slate-100"}>{text}</b>
                          </span>
                        );
                      })}
                    </span>
                  ))}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Indicator switches (same chip design, grouped into three wrapping rows) */}
      <div className="mt-2 space-y-1">
        {CHIP_GROUPS.map(({ group, title, keys }) => (
          <div key={group} className="flex flex-wrap items-center gap-1.5">
            <span className="mr-0.5 w-[104px] shrink-0 text-[10px] font-semibold uppercase tracking-wide text-slate-500">{title}</span>
            {keys.map((key) => {
              const ov = INDICATOR_DEFS.find((d) => d.key === key)!;
              return (
                <button
                  key={ov.key}
                  type="button"
                  onClick={() => toggle(ov.key)}
                  aria-pressed={!!active[ov.key]}
                  className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[11px] font-medium transition ${
                    active[ov.key] ? "border-slate-600 bg-slate-800 text-slate-100" : "border-slate-800 bg-slate-950 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <span className="h-2 w-2 rounded-full" style={{ backgroundColor: ov.color }} />
                  {ov.label}
                </button>
              );
            })}
          </div>
        ))}
      </div>

      <div ref={containerRef} className="mt-3 w-full" />

      {/* Cards live outside the chart element: expanding a formula panel cannot re-create the chart */}
      <IndicatorBoard
        active={active}
        computed={computed}
        shownDate={shownDate}
        index={activeIdx ?? -1}
        close={shown?.c ?? null}
        isHovering={hoverDate !== null}
        onToggle={toggle}
      />
    </section>
  );
}
