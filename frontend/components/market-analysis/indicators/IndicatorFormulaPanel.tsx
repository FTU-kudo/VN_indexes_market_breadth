// frontend/components/market-analysis/indicators/IndicatorFormulaPanel.tsx
// The KaTeX formula block of an indicator: one display formula per line, finite precision, always a
// readable fallback when a formula cannot be parsed. Rendering is cached inside TechnicalFormula.
"use client";
import TechnicalFormula from "../TechnicalFormula";
import type { IndicatorDoc } from "@/lib/indicator-docs";

export default function IndicatorFormulaPanel({ doc }: { doc: IndicatorDoc }) {
  return (
    <div className="space-y-1.5" data-testid="indicator-formulas">
      {doc.formulas.map((f, i) => (
        <div key={i} className="min-w-0">
          {f.label && <div className="text-[10px] text-slate-500">{f.label}</div>}
          <TechnicalFormula
            tex={f.tex}
            display={f.display ?? true}
            label={`${doc.title} formula: ${f.label ?? `formula ${i + 1}`}`}
            className="text-slate-100"
          />
        </div>
      ))}
    </div>
  );
}
