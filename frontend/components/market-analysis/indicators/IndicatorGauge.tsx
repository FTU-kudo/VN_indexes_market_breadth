// frontend/components/market-analysis/indicators/IndicatorGauge.tsx
// Horizontal gauge for bounded oscillators (RSI, stochastic, Williams %R, MFI, ADX).
// Zones are drawn as faint segments; the marker uses the indicator's own colour.
"use client";

export type GaugeZone = { from: number; to: number; tone: "low" | "mid" | "high" };

const ZONE_CLASS: Record<GaugeZone["tone"], string> = {
  low: "bg-sky-500/20",
  mid: "bg-slate-700/40",
  high: "bg-amber-500/20",
};

export default function IndicatorGauge({
  value,
  min,
  max,
  zones,
  color,
  ticks = [],
  label,
}: {
  value: number | null;
  min: number;
  max: number;
  zones: GaugeZone[];
  color: string;
  ticks?: { at: number; label: string }[];
  label: string;
}) {
  const span = max - min;
  const pos = value === null || !Number.isFinite(value) ? null : Math.min(1, Math.max(0, (value - min) / span));

  return (
    <div className="mt-1" role="img" aria-label={`${label} gauge, value ${value === null ? "not available" : value.toFixed(2)}`}>
      <div className="relative h-1.5 w-full overflow-hidden rounded-full">
        <div className="absolute inset-0 flex">
          {zones.map((z, i) => (
            <div
              key={i}
              className={ZONE_CLASS[z.tone]}
              style={{ width: `${((z.to - z.from) / span) * 100}%` }}
            />
          ))}
        </div>
      </div>
      <div className="relative h-0">
        {pos !== null && (
          <span
            className="absolute -top-[7px] h-2.5 w-[3px] -translate-x-1/2 rounded-sm ring-1 ring-slate-950/40"
            style={{ left: `${pos * 100}%`, backgroundColor: color }}
            title={`${label}: ${value}`}
          />
        )}
      </div>
      {ticks.length > 0 && (
        <div className="relative mt-1 h-3">
          {ticks.map((t) => (
            <span
              key={t.label}
              className="absolute -translate-x-1/2 text-[9px] tabular-nums text-slate-500"
              style={{ left: `${((t.at - min) / span) * 100}%` }}
            >
              {t.label}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
