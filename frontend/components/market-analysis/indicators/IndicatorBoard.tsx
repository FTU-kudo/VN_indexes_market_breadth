// frontend/components/market-analysis/indicators/IndicatorBoard.tsx
// Categorized board of indicator cards for the indicators that are enabled on the chart.
//
// It is a pure presentation layer over data the chart already computed: `computed` holds the full
// per-part series (computed once per dataset), `lookup` maps trading dates to values, and `shownDate`
// is the bar currently under the crosshair (or the last bar). Nothing is recalculated here, so
// hovering and opening a formula panel never touch the chart.
"use client";
import { useMemo } from "react";
import { INDICATOR_DEFS } from "@/lib/chart-indicators";
import type { ComputedIndicators } from "@/lib/chart-indicators";
import { CATEGORY_ORDER, DOC_BY_KEY } from "@/lib/indicator-docs";
import type { IndicatorCategory } from "@/lib/indicator-docs";
import { maAlignment } from "@/lib/indicator-signals";
import IndicatorCard from "./IndicatorCard";
import IndicatorCategorySection from "./IndicatorCategorySection";

export default function IndicatorBoard({
  active,
  computed,
  shownDate,
  index,
  close,
  isHovering,
  onToggle,
}: {
  active: Record<string, boolean>;
  computed: ComputedIndicators;
  shownDate: string | null;
  index: number;
  close: number | null;
  isHovering: boolean;
  onToggle: (key: string) => void;
}) {
  const enabled = useMemo(() => INDICATOR_DEFS.filter((d) => active[d.key] && DOC_BY_KEY[d.key]), [active]);

  const lastDate = useMemo(() => {
    const any = Object.values(computed)[0]?.[0];
    return any?.length ? any.length - 1 : -1;
  }, [computed]);

  const byCategory = useMemo(() => {
    const map = new Map<IndicatorCategory, typeof enabled>();
    for (const cat of CATEGORY_ORDER) {
      const items = enabled.filter((d) => DOC_BY_KEY[d.key].category === cat);
      if (items.length) map.set(cat, items);
    }
    return map;
  }, [enabled]);

  const alignment = useMemo(() => {
    const mas = enabled.filter((d) => /^(sma|ema)\d+$/.test(d.key));
    if (mas.length < 3) return null;
    return maAlignment(
      mas.map((d) => ({ label: d.label, value: computed[d.key]?.[0]?.[index] ?? null })),
    );
  }, [enabled, computed, index]);

  if (enabled.length === 0) {
    return (
      <div className="mt-3 rounded-lg border border-dashed border-slate-800 bg-slate-950/40 px-3 py-4 text-center text-[11px] text-slate-500">
        No indicators selected. Use the chips above the chart to add indicator cards.
      </div>
    );
  }

  if (!shownDate || index < 0) return null;

  return (
    <div className="mt-3 space-y-4" data-testid="indicator-board">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">Indicator breakdown</h3>
        <p className="text-[10px] text-slate-500">
          Values follow the chart: {isHovering ? "hovering a historical bar" : "latest bar"} · full methodology in each card
        </p>
      </div>

      {[...byCategory.entries()].map(([cat, defs]) => (
        <IndicatorCategorySection
          key={cat}
          title={cat}
          count={defs.length}
          aggregate={cat === "Moving averages" ? alignment : null}
        >
          {defs.map((def) => (
            <IndicatorCard
              key={def.key}
              def={def}
              doc={DOC_BY_KEY[def.key]}
              values={def.parts.map((_, p) => computed[def.key]?.[p]?.[index] ?? null)}
              latest={def.parts.map((_, p) => computed[def.key]?.[p]?.[lastDate] ?? null)}
              series={def.parts.map((_, p) => computed[def.key]?.[p] ?? [])}
              index={index}
              close={close}
              shownDate={shownDate}
              isHovering={isHovering}
              onHide={() => onToggle(def.key)}
            />
          ))}
        </IndicatorCategorySection>
      ))}
    </div>
  );
}
