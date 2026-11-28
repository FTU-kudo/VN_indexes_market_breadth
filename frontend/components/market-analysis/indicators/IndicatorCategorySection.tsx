// frontend/components/market-analysis/indicators/IndicatorCategorySection.tsx
// A titled group of indicator cards (Moving averages / Momentum / Trend / Volatility / Volume) with
// an optional aggregate reading such as moving-average alignment.
"use client";
import type { ReactNode } from "react";
import type { Signal } from "@/lib/indicator-signals";
import { SIGNAL_TONE_CLASS } from "@/lib/indicator-signals";

export default function IndicatorCategorySection({
  title,
  count,
  aggregate,
  children,
}: {
  title: string;
  count: number;
  aggregate?: Signal | null;
  children: ReactNode;
}) {
  return (
    <section className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-[11px] font-bold uppercase tracking-wider text-slate-400">{title}</h3>
        <span className="rounded bg-slate-800/70 px-1.5 py-0.5 text-[9px] font-semibold tabular-nums text-slate-400">{count}</span>
        {aggregate && (
          <span
            className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${SIGNAL_TONE_CLASS[aggregate.tone]}`}
            title={aggregate.note}
          >
            {aggregate.label}
          </span>
        )}
      </div>
      <div className="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-3">{children}</div>
    </section>
  );
}
