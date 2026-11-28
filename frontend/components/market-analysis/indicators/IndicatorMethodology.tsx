// frontend/components/market-analysis/indicators/IndicatorMethodology.tsx
// The "Formula & method" body of an indicator card: KaTeX formulas, variable definitions, inputs,
// parameters, initialisation, interpretation and limitations — the methodology behind the number.
"use client";
import TechnicalFormula from "../TechnicalFormula";
import IndicatorFormulaPanel from "./IndicatorFormulaPanel";
import type { IndicatorDoc } from "@/lib/indicator-docs";

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div>
      <h5 className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">{title}</h5>
      <div className="mt-1 text-[11px] leading-relaxed text-slate-300">{children}</div>
    </div>
  );
}

export default function IndicatorMethodology({ doc }: { doc: IndicatorDoc }) {
  return (
    <div className="mt-2 space-y-3 rounded-lg border border-slate-800/80 bg-slate-900/60 p-3">
      <Block title="Overview">
        {doc.description}
        <div className="mt-1 text-[10px] text-slate-500">Category: {doc.category}</div>
      </Block>

      <Block title="Formula">
        <IndicatorFormulaPanel doc={doc} />
      </Block>

      <Block title="Variables">
        <ul className="space-y-1">
          {doc.variables.map((v) => (
            <li key={v.sym} className="flex flex-wrap items-baseline gap-1.5">
              <TechnicalFormula tex={v.sym} className="text-slate-100" label={`symbol ${v.sym}`} />
              <span className="text-slate-500">—</span>
              <span>{v.def}</span>
            </li>
          ))}
        </ul>
      </Block>

      <div className="grid gap-3 sm:grid-cols-2">
        <Block title="Parameters">
          <dl className="space-y-1">
            {doc.params.map((p) => (
              <div key={p.name} className="flex items-baseline justify-between gap-2">
                <dt className="text-slate-400">{p.name}</dt>
                <dd className="text-right font-medium tabular-nums text-slate-200">
                  {p.value}
                  {p.note && <span className="block text-[10px] font-normal text-slate-500">{p.note}</span>}
                </dd>
              </div>
            ))}
          </dl>
        </Block>
        <Block title="Input data">
          {doc.inputs}
          <div className="mt-2 text-[10px] uppercase tracking-wider text-slate-500">Initialisation</div>
          <div className="mt-0.5">{doc.init}</div>
        </Block>
      </div>

      <Block title="How to read it">
        <ul className="list-disc space-y-0.5 pl-4">
          {doc.interpretation.map((t) => (
            <li key={t}>{t}</li>
          ))}
        </ul>
      </Block>

      <Block title="Limitations">
        <ul className="list-disc space-y-0.5 pl-4 text-slate-400">
          {doc.limitations.map((t) => (
            <li key={t}>{t}</li>
          ))}
        </ul>
      </Block>

      <p className="border-t border-slate-800/80 pt-2 text-[10px] leading-relaxed text-slate-500">
        Descriptive statistics only. Zone labels and comparisons describe the values shown; they are
        not forecasts or investment recommendations.
      </p>
    </div>
  );
}
