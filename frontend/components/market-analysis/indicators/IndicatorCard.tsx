// frontend/components/market-analysis/indicators/IndicatorCard.tsx
// One indicator: coloured identity, prominent value(s) for the bar currently selected on the chart,
// descriptive status badges, a small visualisation and an expandable "Formula & method" panel.
//
// The card never computes indicator maths itself — it receives the already-computed series and the
// date-indexed lookup from the chart, so opening it does not touch the chart or recalculate anything.
"use client";
import { EyeOff, ChevronDown, ChevronUp } from "lucide-react";
import { useMemo, useState } from "react";
import type { IndicatorDef } from "@/lib/chart-indicators";
import { formatIndicatorValue } from "@/lib/chart-indicators";
import type { IndicatorDoc } from "@/lib/indicator-docs";
import type { Signal } from "@/lib/indicator-signals";
import { buildSignals } from "@/lib/indicator-signals";
import { formatTradingDate } from "@/lib/chart-time";
import IndicatorGauge from "./IndicatorGauge";
import type { GaugeZone } from "./IndicatorGauge";
import IndicatorSparkline from "./IndicatorSparkline";
import IndicatorMethodology from "./IndicatorMethodology";
import IndicatorStatus from "./IndicatorStatus";

const GAUGE_SPEC: Record<string, { min: number; max: number; zones: GaugeZone[]; ticks: { at: number; label: string }[] }> = {
  rsi: { min: 0, max: 100, zones: [{ from: 0, to: 30, tone: "low" }, { from: 30, to: 70, tone: "mid" }, { from: 70, to: 100, tone: "high" }], ticks: [{ at: 30, label: "30" }, { at: 50, label: "50" }, { at: 70, label: "70" }] },
  stoch: { min: 0, max: 100, zones: [{ from: 0, to: 20, tone: "low" }, { from: 20, to: 80, tone: "mid" }, { from: 80, to: 100, tone: "high" }], ticks: [{ at: 20, label: "20" }, { at: 80, label: "80" }] },
  stochRsi: { min: 0, max: 100, zones: [{ from: 0, to: 20, tone: "low" }, { from: 20, to: 80, tone: "mid" }, { from: 80, to: 100, tone: "high" }], ticks: [{ at: 20, label: "20" }, { at: 80, label: "80" }] },
  mfi: { min: 0, max: 100, zones: [{ from: 0, to: 20, tone: "low" }, { from: 20, to: 80, tone: "mid" }, { from: 80, to: 100, tone: "high" }], ticks: [{ at: 20, label: "20" }, { at: 80, label: "80" }] },
  willr: { min: -100, max: 0, zones: [{ from: -100, to: -80, tone: "low" }, { from: -80, to: -20, tone: "mid" }, { from: -20, to: 0, tone: "high" }], ticks: [{ at: -80, label: "−80" }, { at: -20, label: "−20" }] },
  adx: { min: 0, max: 60, zones: [{ from: 0, to: 20, tone: "mid" }, { from: 20, to: 25, tone: "high" }, { from: 25, to: 60, tone: "high" }], ticks: [{ at: 20, label: "20" }, { at: 25, label: "25" }] },
};

function gaugeKey(key: string): string | null {
  if (key.startsWith("rsi")) return "rsi";
  if (key === "stoch" || key === "stochRsi" || key === "mfi" || key === "willr" || key === "adx") return key;
  return null;
}

export default function IndicatorCard({
  def,
  doc,
  values,
  latest,
  series,
  index,
  close,
  shownDate,
  isHovering,
  onHide,
}: {
  def: IndicatorDef;
  doc: IndicatorDoc;
  values: (number | null)[];
  latest: (number | null)[];
  series: (number | null)[][];
  index: number;
  close: number | null;
  shownDate: string;
  isHovering: boolean;
  onHide: () => void;
}) {
  const [open, setOpen] = useState(false);

  const signals: Signal[] = useMemo(
    () => buildSignals(def.key, { close, index, parts: values, series }).slice(0, 2),
    [def.key, close, index, values, series],
  );

  // 60 bars ending at the displayed bar — the sparkline follows the crosshair, not just "latest".
  const windowSeries = useMemo(
    () => series.map((s) => s.slice(Math.max(0, index - 59), index + 1)),
    [series, index],
  );

  const g = gaugeKey(def.key);
  const gauge = g ? GAUGE_SPEC[g] : null;
  const primary = values[0] ?? null;
  const latestPrimary = latest[0] ?? null;
  const isMulti = def.parts.length > 1;
  const bars = def.key === "macd"; // histogram visualisation

  return (
    <div className="rounded-lg border border-slate-800/80 bg-slate-950/60 p-3 transition hover:border-slate-700/80" data-card={def.key}>
      <div className="flex items-start justify-between gap-2">
        <div className="flex min-w-0 items-center gap-1.5">
          <span className="h-2 w-2 shrink-0 rounded-full" style={{ backgroundColor: def.color }} aria-hidden />
          <h4 className="truncate text-[11px] font-semibold uppercase tracking-wide text-slate-300">{def.label}</h4>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <span className="rounded bg-slate-800/70 px-1.5 py-0.5 text-[9px] font-medium uppercase tracking-wider text-slate-400">
            {doc.category}
          </span>
          <button
            type="button"
            onClick={onHide}
            className="rounded p-0.5 text-slate-500 hover:bg-slate-800 hover:text-slate-200"
            title={`Hide ${def.label}`}
            aria-label={`Hide ${def.label}`}
          >
            <EyeOff className="h-3 w-3" />
          </button>
        </div>
      </div>

      {/* value(s) */}
      {isMulti ? (
        <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1">
          {def.parts.map((part, i) => {
            const v = values[i] ?? null;
            return (
              <div key={part.label} className="min-w-0">
                <dt className="flex items-center gap-1 text-[10px] text-slate-500">
                  <i className="inline-block h-1.5 w-1.5 rounded-full" style={{ backgroundColor: part.color }} aria-hidden />
                  <span className="truncate">{part.label}</span>
                </dt>
                <dd
                  className={`truncate text-sm font-semibold tabular-nums ${v === null ? "text-slate-500" : "text-slate-100"}`}
                  data-part={`${def.key}.${i}`}
                >
                  {formatIndicatorValue(v, part.format)}
                </dd>
              </div>
            );
          })}
        </dl>
      ) : (
        <div className="mt-1 flex items-baseline gap-1.5">
          <span
            className={`text-2xl font-bold leading-tight tabular-nums ${primary === null ? "text-slate-500" : "text-slate-100"}`}
            data-part={`${def.key}.0`}
          >
            {formatIndicatorValue(primary, def.parts[0]?.format)}
          </span>
          {doc.unit && doc.unit !== "index" && <span className="text-[10px] text-slate-500">{doc.unit === "×" ? "" : doc.unit}</span>}
        </div>
      )}

      <p className="mt-0.5 truncate text-[10px] text-slate-500" title={doc.title}>{doc.title}</p>

      {/* descriptive classifications (value classes, not advice) */}
      <IndicatorStatus signals={signals} />

      {/* visualisation */}
      {gauge && (
        <IndicatorGauge value={primary} min={gauge.min} max={gauge.max} zones={gauge.zones} ticks={gauge.ticks} color={def.color} label={def.label} />
      )}
      {!gauge && windowSeries[0] && windowSeries[0].length > 1 && (
        <IndicatorSparkline
          values={bars ? windowSeries[2] ?? windowSeries[0] : windowSeries[0]}
          color={def.color}
          bars={bars}
          level={bars ? 0 : undefined}
          label={`${def.label}${isMulti ? ` — ${def.parts[0].label}` : ""} over the last ${windowSeries[0].length} bars`}
        />
      )}

      {/* reading context */}
      <div className="mt-1.5 flex flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5 text-[10px] text-slate-500">
        <span>{isHovering ? "Crosshair" : "Latest"}: <b className="font-semibold text-slate-400">{formatTradingDate(shownDate)}</b></span>
        {isHovering && latestPrimary !== null && (
          <span>
            Latest: <b className="font-semibold text-slate-400">{formatIndicatorValue(latestPrimary, def.parts[0]?.format)}</b>
          </span>
        )}
        {!isHovering && isMulti && <span>values as of the last bar</span>}
      </div>

      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="mt-2 inline-flex items-center gap-1 rounded border border-slate-800 bg-slate-900 px-1.5 py-0.5 text-[10px] font-medium text-slate-400 hover:border-slate-700 hover:text-slate-200"
      >
        {open ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
        Formula &amp; method
      </button>

      {open && <IndicatorMethodology doc={doc} />}
    </div>
  );
}
