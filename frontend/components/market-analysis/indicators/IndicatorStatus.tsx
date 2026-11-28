// frontend/components/market-analysis/indicators/IndicatorStatus.tsx
// Descriptive status badges for one indicator ("Price below SMA 20", "Overbought zone", …).
// The labels come from lib/indicator-signals: they classify the value that is currently displayed and
// never state a recommendation, so a badge is only a label for a class of numbers.
"use client";
import type { Signal } from "@/lib/indicator-signals";
import { SIGNAL_TONE_CLASS } from "@/lib/indicator-signals";

export default function IndicatorStatus({ signals }: { signals: Signal[] }) {
  if (!signals.length) return null;
  return (
    <div className="mt-2 flex flex-wrap gap-1" data-testid="indicator-status">
      {signals.map((s) => (
        <span
          key={s.label}
          className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${SIGNAL_TONE_CLASS[s.tone]}`}
          title={s.note ? `${s.label} — ${s.note}` : s.label}
        >
          {s.label}
        </span>
      ))}
    </div>
  );
}
