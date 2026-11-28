// frontend/components/market-analysis/indicators/IndicatorSparkline.tsx
// Tiny inline SVG trend for a single indicator series. `bars` renders a histogram (used for the MACD
// histogram), `level` draws a reference line (e.g. an oscillator's midpoint).
"use client";

export default function IndicatorSparkline({
  values,
  color,
  height = 26,
  bars = false,
  level,
  label,
}: {
  values: (number | null)[];
  color: string;
  height?: number;
  bars?: boolean;
  level?: number;
  label: string;
}) {
  const pts = values.filter((v): v is number => typeof v === "number" && Number.isFinite(v));
  if (pts.length < 2) {
    return <div className="mt-1 h-[26px] text-[10px] text-slate-600">not enough history</div>;
  }

  const width = 100;
  const min = Math.min(...pts, level ?? Infinity);
  const max = Math.max(...pts, level ?? -Infinity);
  const range = max - min || 1;
  const y = (v: number) => height - ((v - min) / range) * (height - 2) - 1;
  const step = width / Math.max(1, values.length - 1);
  const zero = level ?? 0;
  const zeroY = y(zero);

  const body = bars
    ? values
        .map((v, i) => {
          if (v === null || !Number.isFinite(v)) return "";
          const top = v >= zero ? y(v) : zeroY;
          const h = Math.max(0.6, Math.abs(zeroY - y(v)));
          return `<rect x="${(i * step).toFixed(2)}" y="${top.toFixed(2)}" width="${Math.max(0.6, step * 0.7).toFixed(2)}" height="${h.toFixed(2)}" fill="${v >= zero ? color : "#f43f5e"}" opacity="0.75" />`;
        })
        .join("")
    : (() => {
        let d = "";
        let started = false;
        values.forEach((v, i) => {
          if (v === null || !Number.isFinite(v)) { started = false; return; }
          d += `${started ? "L" : "M"}${(i * step).toFixed(2)} ${y(v).toFixed(2)} `;
          started = true;
        });
        return `<path d="${d.trim()}" fill="none" stroke="${color}" stroke-width="1.4" stroke-linejoin="round" stroke-linecap="round" />`;
      })();

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="none"
      className="mt-1 h-[26px] w-full"
      role="img"
      aria-label={label}
    >
      {!bars && <line x1="0" x2={width} y1={zeroY.toFixed(2)} y2={zeroY.toFixed(2)} stroke="currentColor" strokeOpacity="0.12" strokeWidth="0.6" />}
      <g dangerouslySetInnerHTML={{ __html: body }} />
    </svg>
  );
}
