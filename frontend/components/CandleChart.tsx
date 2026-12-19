// frontend/components/CandleChart.tsx
"use client";
import { createChart, ISeriesApi, Time } from "lightweight-charts";
import { useEffect, useMemo, useRef, useState } from "react";
import { chartOptions, Ser } from "./LineChart";
import { useTheme } from "./ThemeProvider";
import { DayChange, dayChange, formatDayChange, formatTradingDate, signedNumber } from "@/lib/chart-time";

export type Candle = { time: string; open: number; high: number; low: number; close: number; volume: number };
/** The bar shown in the readout: the one under the crosshair, or the last bar when the crosshair is away. */
type Shown = { date: string; open: number; high: number; low: number; close: number; volume: number; change: DayChange | null };

function formatTime(t: Time): string {
  if (typeof t === "string") return t;
  if (typeof t === "number") return new Date(t * 1000).toISOString().slice(0, 10);
  return `${t.year}-${String(t.month).padStart(2, "0")}-${String(t.day).padStart(2, "0")}`;
}

const compactVolume = (v: number) =>
  new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 }).format(v);

/**
 * Open/high/low/close, the day's move and the volume for the bar under the crosshair (or the latest bar).
 *
 * The move is measured against the previous session's close, which is what "how much did it move that day" means;
 * it is shown as the signed price move and the percentage, coloured by direction. When there is no previous close
 * (the first bar of the series, or a zero print) the percentage reads "–" instead of an invented 0.00%.
 */
function BarReadout({ shown, hovering }: { shown: Shown | null; hovering: boolean }) {
  if (!shown) return null;
  const chg = shown.change;
  const tone = chg === null ? "text-slate-400" : chg.abs > 0
    ? "text-emerald-600 dark:text-emerald-400"
    : chg.abs < 0 ? "text-rose-600 dark:text-rose-400" : "text-slate-400";
  return (
    <div className="mb-2 flex flex-wrap items-baseline gap-x-3 gap-y-1 text-xs tabular-nums text-slate-300" data-testid="candle-readout">
      <span className="rounded bg-slate-800/70 px-1.5 py-0.5 text-[11px] font-semibold text-slate-100" title={hovering ? "Bar under the crosshair" : "Latest bar"}>
        {hovering && shown.date ? formatTradingDate(shown.date) : "Latest"}
      </span>
      {([["O", shown.open], ["H", shown.high], ["L", shown.low]] as [string, number][]).map(([k, v]) => (
        <span key={k} className="text-slate-500">{k}: <b className="font-semibold text-slate-200">{v.toFixed(2)}</b></span>
      ))}
      <span className="text-slate-500">
        C: <b className={`font-semibold ${shown.close >= shown.open ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"}`}>{shown.close.toFixed(2)}</b>
      </span>
      <span className={`font-semibold ${tone}`} title="Close versus the previous session's close">
        {chg === null ? "–" : `${signedNumber(chg.abs)} (${formatDayChange(chg)})`}
      </span>
      <span className="text-slate-500">Vol: <b className="font-semibold text-slate-200">{compactVolume(shown.volume)}</b></span>
    </div>
  );
}

export default function CandleChart({ candles, overlays, height = 420 }: { candles: Candle[]; overlays: Ser[]; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const overlayRefs = useRef<Map<string, ISeriesApi<"Line">>>(new Map());
  const [hidden, setHidden] = useState<Record<string, boolean>>({});
  const [hover, setHover] = useState<{ date: string; vals: Record<string, number | null>; bar: Shown | null } | null>(null);
  const { theme } = useTheme();

  const latest = useMemo(() => {
    const vals: Record<string, number | null> = {};
    for (const o of overlays) {
      for (let i = o.data.length - 1; i >= 0; i--) {
        if (o.data[i].value !== null) {
          vals[o.name] = o.data[i].value;
          break;
        }
      }
    }
    const date = candles.length ? candles[candles.length - 1].time : "";
    return { date, vals };
  }, [candles, overlays]);

  // The last bar, used by the readout when the crosshair is off the data (and as the change baseline).
  const lastBar = useMemo<Shown | null>(() => {
    if (!candles.length) return null;
    const c = candles[candles.length - 1];
    const prev = candles.length > 1 ? candles[candles.length - 2].close : null;
    return { date: c.time, open: c.open, high: c.high, low: c.low, close: c.close, volume: c.volume,
             change: dayChange(c.close, prev) };
  }, [candles]);

  useEffect(() => {
    if (!ref.current) return;
    const chart = createChart(ref.current, chartOptions(height, theme === "dark"));
    const cs = chart.addCandlestickSeries({ upColor: "#10b981", downColor: "#f43f5e", wickUpColor: "#10b981", wickDownColor: "#f43f5e", borderVisible: false });
    cs.setData(candles.map(({ time, open, high, low, close }) => ({ time, open, high, low, close })));
    const vol = chart.addHistogramSeries({ priceFormat: { type: "volume" }, priceScaleId: "vol" });
    chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    vol.setData(candles.map((c) => ({ time: c.time, value: c.volume, color: c.close >= c.open ? "#10b98155" : "#f43f5e55" })));

    const map = new Map<string, ISeriesApi<"Line">>();
    overlays.forEach((o) => {
      const l = chart.addLineSeries({ color: o.color, visible: !hidden[o.name], lineWidth: (o.width ?? 1) as 1 | 2 | 3 | 4, priceLineVisible: false, lastValueVisible: false });
      l.setData(o.data.filter((p) => p.value !== null).map((p) => ({ time: p.time, value: p.value as number })));
      map.set(o.name, l);
    });
    overlayRefs.current = map;
    chart.timeScale().fitContent();

    // Date -> index, so the bar under the crosshair can be compared with the session before it.
    const indexByDate = new Map<string, number>();
    candles.forEach((c, i) => indexByDate.set(c.time, i));

    chart.subscribeCrosshairMove((param) => {
      if (!param.time || !param.seriesData.size) {
        setHover(null);
        return;
      }
      const vals: Record<string, number | null> = {};
      map.forEach((api, name) => {
        const d = param.seriesData.get(api);
        vals[name] = d && "value" in d && typeof d.value === "number" ? d.value : null;
      });
      // OHLC + the day's move for the hovered bar. The candle series is the source of truth; the stored
      // candle is the fallback, and the previous close comes from the bar before it (never from "today").
      const date = formatTime(param.time);
      const idx = indexByDate.get(date);
      const cd = param.seriesData.get(cs) as { open?: number; high?: number; low?: number; close?: number } | undefined;
      const vd = param.seriesData.get(vol) as { value?: number } | undefined;
      let bar: Shown | null = null;
      if (cd && [cd.open, cd.high, cd.low, cd.close].every((x) => typeof x === "number")) {
        bar = { date, open: cd.open as number, high: cd.high as number, low: cd.low as number, close: cd.close as number,
                volume: typeof vd?.value === "number" ? vd.value : idx !== undefined ? candles[idx].volume : 0,
                change: dayChange(cd.close, idx !== undefined && idx > 0 ? candles[idx - 1].close : null) };
      } else if (idx !== undefined) {
        const c = candles[idx];
        bar = { date, open: c.open, high: c.high, low: c.low, close: c.close, volume: c.volume,
                change: dayChange(c.close, idx > 0 ? candles[idx - 1].close : null) };
      }
      setHover({ date, vals, bar });
    });

    return () => { overlayRefs.current.clear(); setHover(null); chart.remove(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [candles, overlays, height, theme]);

  useEffect(() => {
    overlayRefs.current.forEach((api, name) => {
      api.applyOptions({ visible: !hidden[name] });
    });
  }, [hidden]);

  const toggle = (name: string) => setHidden((prev) => ({ ...prev, [name]: !prev[name] }));
  const activeVals = hover ? hover.vals : latest.vals;

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900 p-3 shadow-sm">
      <div className="mb-2 flex min-h-[26px] flex-wrap items-center gap-1.5 text-xs">
        {hover ? (
          <span className="rounded border border-blue-200 bg-blue-50 px-2 py-0.5 text-[11px] font-semibold tabular-nums text-blue-900 dark:border-blue-800/80 dark:bg-blue-950/80 dark:text-blue-100">
            {hover.date}
          </span>
        ) : latest.date ? (
          <span className="rounded border border-slate-700/80 bg-slate-950 px-2 py-0.5 text-[11px] font-medium tabular-nums text-slate-400">
            Latest: {latest.date}
          </span>
        ) : null}
        {overlays.map((s) => {
          const isHidden = !!hidden[s.name];
          const val = activeVals[s.name];
          return (
            <button
              key={s.name}
              type="button"
              onClick={() => toggle(s.name)}
              aria-pressed={!isHidden}
              title="Click to show/hide"
              className={`inline-flex cursor-pointer select-none items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs transition-all ${
                isHidden
                  ? "border-slate-800 bg-slate-900 font-medium text-slate-500 line-through hover:border-slate-700 hover:text-slate-300"
                  : "border-slate-700 bg-slate-950 font-semibold text-slate-100 hover:border-slate-600"
              }`}
            >
              <i className={`inline-block h-2 w-2.5 rounded-sm transition-opacity ${isHidden ? "opacity-35" : ""}`} style={{ background: s.color }} aria-hidden />
              <span>{s.name}</span>
              {!isHidden && val !== null && val !== undefined && (
                <span className="tabular-nums text-slate-400">: {val.toFixed(2)}</span>
              )}
            </button>
          );
        })}
      </div>
      <BarReadout shown={hover?.bar ?? lastBar} hovering={!!hover} />
      <div ref={ref} style={{ height }} />
    </div>
  );
}
