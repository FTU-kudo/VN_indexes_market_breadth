// frontend/components/AnalysisPanel.tsx
"use client";
import { ChevronDown, ChevronRight, Info, ShieldAlert, Sparkles } from "lucide-react";
import { useMemo, useState } from "react";
import { useJSON } from "@/lib/data";

/** One published analysis record (see docs/FUNDAMENTALS_ENGINE.md and backend/financials/pipeline.py). */
type Metric = {
  label?: string; unit: string; status: string; confidence: number | null; method?: string;
  formula?: string | null; latest?: { period: string; value: number } | null;
  values?: (number | null)[]; period_status?: string;
  sources?: { report: string; norm_id: number; name?: string }[]; reason?: string;
};
type Dim = { score: number | null; coverage: number | null; weight: number; metrics: { metric: string; value: number; score: number; weight: number; method: string }[] };
type Rec = {
  symbol: string; generated: string; unit: string;
  template: { family: string; label: string };
  industry: { id: string; label: string; source: string; focus: string };
  basis: string;
  periods: string[]; periods_published?: Record<string, string>;
  flags: { status_counts: Record<string, number>; cumulative_source: boolean; notes_checked: boolean; notes_reason?: string;
           statement_coverage: Record<string, { cells_last_8_quarters: number; quarters_with_data_last_8: Record<string, number> }> };
  metrics: Record<string, Metric>;
  missing: Record<string, string>;
  not_applicable: string[];
  score: { score: number | null; status: string; coverage: number; as_of: string | null; coverage_floor: number;
           dimensions: Record<string, Dim>; missing: { metric: string }[]; excluded_not_applicable: { metric: string; reason: string }[];
           redistribution: string; method: string; peer_counts?: Record<string, number>;
           dimension_redistribution?: { dimension: string; weight: number; reason: string }[] };
  validation: { identity: { ok: number; warn: number; invalid: number; worst?: { period: string; gap_pct: number } | null };
                warnings: { code: string; period: string; message: string }[]; warning_count: number; notes_checked: boolean };
  history: { trends: Record<string, { direction: string; change_pct: number | null }>;
             signals: { code: string; severity: string; message: string; period: string }[];
             valuation: { status: string; latest?: { pe: number | null; pb: number | null }; percentile_5y?: { pe: number | null; pb: number | null } } };
};
const RECORD_PATH = (sym: string) => `financials/vn100/${sym}.json`;

const STATUS_STYLE: Record<string, string> = {
  REPORTED: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30",
  MAPPED: "bg-sky-500/15 text-sky-700 dark:text-sky-300 border-sky-500/30",
  DERIVED: "bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 border-indigo-500/30",
  ESTIMATED: "bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30",
  PARTIALLY_AVAILABLE: "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/20",
  MISSING: "bg-slate-500/15 text-slate-600 dark:text-slate-300 border-slate-500/30",
  NOT_APPLICABLE: "bg-slate-500/10 text-slate-500 dark:text-slate-400 border-slate-500/20",
  CONFLICTED: "bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30",
  INVALID: "bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30",
};

// What the reader came for, in reading order. Values stay in the provider's unit (VND million, ratios in %).
const ROWS: [string, string][] = [
  ["net_revenue", "Revenue"], ["gross_margin", "Gross margin"], ["operating_margin", "Operating margin"],
  ["net_margin", "Net margin"], ["roe", "ROE"], ["roa", "ROA"], ["revenue_growth", "Revenue growth (YoY)"],
  ["npat_growth", "Profit growth (YoY)"], ["debt_to_equity", "Debt / equity"], ["interest_coverage", "Interest coverage"],
  ["current_ratio", "Current ratio"], ["net_debt_to_ebitda", "Net debt / EBITDA"], ["ocf_to_net_income", "OCF / net income"],
  ["fcf", "Free cash flow"], ["book_value_per_share", "Book value / share"], ["nim", "Net interest margin"],
  ["provision_to_loans", "Provision / loans"],
];

const fmtValue = (unit: string, v: number | null | undefined): string => {
  if (v === null || v === undefined) return "–";
  if (unit === "pct") return `${v.toFixed(1)}%`;
  if (unit === "x") return `${v.toFixed(2)}×`;
  if (unit === "days") return `${Math.round(v)} d`;
  if (unit === "VND/share" || unit === "count") return Math.round(v).toLocaleString("en-US");
  return (v / 1000).toLocaleString("en-US", { maximumFractionDigits: 0 });   // VND million -> VND billion
};

const unitHint = (unit: string): string | undefined =>
  unit === "VND" ? "VND bn" : unit === "pct" ? "%" : unit === "x" ? "×" : unit === "days" ? "days" : unit === "VND/share" ? "VND" : undefined;

const scoreTone = (s: number | null) =>
  s === null ? "text-slate-400" : s >= 70 ? "text-emerald-600 dark:text-emerald-400" : s >= 50 ? "text-amber-600 dark:text-amber-400" : "text-rose-600 dark:text-rose-400";

const SEVERITY: Record<string, string> = {
  alert: "border-rose-500/40 bg-rose-500/10 text-rose-700 dark:text-rose-300",
  warning: "border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300",
  info: "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  data_quality: "border-sky-500/40 bg-sky-500/10 text-sky-700 dark:text-sky-300",
};

const Status = ({ s }: { s: string }) => (
  <span className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${STATUS_STYLE[s] ?? STATUS_STYLE.MISSING}`} title={s}>
    {s.replace(/_/g, " ")}
  </span>
);

const MetricRow = ({ id, m, label }: { id: string; m: Metric | undefined; label: string }) => {
  const [open, setOpen] = useState(false);
  if (!m) return null;
  const src = m.sources ?? [];
  return (
    <>
      <tr className="border-t border-slate-800/60 align-top">
        <td className="px-2 py-1.5 text-slate-200">{label}</td>
        <td className="px-2 py-1.5 text-right font-medium tabular-nums text-slate-100">
          {fmtValue(m.unit, m.latest?.value)}
          {m.unit !== "pct" && m.unit !== "x" && m.unit !== "days" && m.unit !== "VND/share" && m.unit !== "count" && (
            <span className="ml-1 text-[10px] text-slate-500">bn</span>
          )}
        </td>
        <td className="px-2 py-1.5"><Status s={m.status} /></td>
        <td className="px-2 py-1.5 text-right text-[11px] text-slate-500">{m.confidence === null ? "–" : m.confidence.toFixed(2)}</td>
        <td className="px-2 py-1.5 text-[11px] text-slate-500">{m.latest?.period ?? "–"}</td>
        <td className="px-1 py-1.5 text-right">
          <button onClick={() => setOpen(!open)} className="rounded p-1 text-slate-500 hover:bg-slate-800 hover:text-slate-200" aria-expanded={open} aria-label={`Show provenance for ${label}`} title="How this number was obtained">
            {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
          </button>
        </td>
      </tr>
      {open && (
        <tr className="border-t border-slate-800/40 bg-slate-950/60">
          <td colSpan={6} className="px-3 py-2 text-[11px] leading-relaxed text-slate-400">
            <div><b className="text-slate-300">Method:</b> {m.method ?? "–"}{m.formula ? <> · <b className="text-slate-300">Formula:</b> <span className="font-mono">{m.formula}</span></> : null}</div>
            {src.length > 0 && (
              <div className="mt-1"><b className="text-slate-300">Source rows:</b> {src.map((s) => `${s.report} ${s.norm_id}${s.name ? ` “${s.name}”` : ""}`).join(" · ")}</div>
            )}
            {m.reason && <div className="mt-1 text-amber-700 dark:text-amber-300">{m.reason}</div>}
            {m.period_status && <div className="mt-1 font-mono text-[10px] text-slate-500">recent periods (oldest → newest): {m.period_status}</div>}
          </td>
        </tr>
      )}
    </>
  );
};

export default function AnalysisPanel({ symbol }: { symbol: string }) {
  const rec = useJSON<Rec>(RECORD_PATH(symbol));
  const rows = useMemo(() => ROWS.filter(([id]) => rec.data?.metrics?.[id]), [rec.data]);

  if (!rec.data) {
    if (rec.loading) return <section className="rounded-xl border border-slate-800 bg-slate-900 p-3 text-xs text-slate-500">Loading fundamental analysis…</section>;
    return (
      <section className="rounded-xl border border-slate-800 bg-slate-900 p-3 text-xs text-slate-500">
        Detailed fundamental analysis is published for the VN100 set only — {symbol} is not in it yet.
      </section>
    );
  }
  const r = rec.data;
  const s = r.score;
  const ok = s.status === "OK" && s.score !== null;
  const dims = Object.entries(s.dimensions);

  return (
    <section className="space-y-3 rounded-xl border border-slate-800 bg-slate-900 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="mr-1 text-sm font-semibold text-slate-100">Fundamental analysis</h2>
        <span className="rounded border border-slate-700 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-400">{r.industry.label}</span>
        <span className="rounded border border-slate-700 px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-slate-500" title={`Classified from ${r.industry.source}`}>{r.template.label}</span>
        <span className="ml-auto text-[11px] text-slate-500">as of {s.as_of ?? "–"} · engine {r.generated.slice(0, 10)}</span>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <div className="rounded-xl border border-slate-800 bg-slate-950 p-3">
          <div className="text-[11px] font-medium uppercase tracking-wide text-slate-400">Score</div>
          <div className={`mt-0.5 text-2xl font-semibold tabular-nums ${scoreTone(s.score)}`}>{s.score === null ? "–" : s.score.toFixed(1)}</div>
          <div className="text-[11px] text-slate-500">{ok ? "coverage-gated, industry-aware" : s.status === "INSUFFICIENT_DATA" ? "insufficient data for a verdict" : s.status}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-950 p-3">
          <div className="text-[11px] font-medium uppercase tracking-wide text-slate-400">Coverage</div>
          <div className="mt-0.5 text-2xl font-semibold tabular-nums text-slate-100">{(s.coverage * 100).toFixed(0)}%</div>
          <div className="mt-1 h-1.5 w-full overflow-hidden rounded bg-slate-800">
            <div className={`h-full ${s.coverage >= (s.coverage_floor ?? 0.6) ? "bg-emerald-500" : "bg-amber-500"}`} style={{ width: `${Math.min(100, s.coverage * 100)}%` }} />
          </div>
          <div className="mt-1 text-[11px] text-slate-500">floor {((s.coverage_floor ?? 0.6) * 100).toFixed(0)}% · {s.missing.length} metrics missing</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-950 p-3">
          <div className="text-[11px] font-medium uppercase tracking-wide text-slate-400">P/E · P/B (5y pct)</div>
          <div className="mt-0.5 text-xl font-semibold tabular-nums text-slate-100">
            {r.history.valuation.latest?.pe?.toFixed(1) ?? "–"} · {r.history.valuation.latest?.pb?.toFixed(2) ?? "–"}
          </div>
          <div className="text-[11px] text-slate-500">
            {r.history.valuation.status === "MISSING" ? "no price series" : `percentile ${r.history.valuation.percentile_5y?.pe?.toFixed(0) ?? "–"} · ${r.history.valuation.percentile_5y?.pb?.toFixed(0) ?? "–"}`}
          </div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-950 p-3">
          <div className="text-[11px] font-medium uppercase tracking-wide text-slate-400">Data checks</div>
          <div className="mt-0.5 text-xl font-semibold tabular-nums text-slate-100">{r.validation.identity.ok + r.validation.identity.warn + r.validation.identity.invalid} periods</div>
          <div className="text-[11px] text-slate-500">
            {r.validation.identity.invalid} unbalanced · {r.validation.warning_count} warnings
          </div>
        </div>
      </div>

      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        {dims.map(([name, d]) => (
          <div key={name} className="rounded-lg border border-slate-800 bg-slate-950 p-2.5">
            <div className="flex items-center justify-between text-[11px] uppercase tracking-wide text-slate-400">
              <span>{name}</span>
              <span className={`tabular-nums ${scoreTone(d.score)}`}>{d.score === null ? "–" : d.score.toFixed(0)}</span>
            </div>
            <div className="mt-1 h-1 w-full overflow-hidden rounded bg-slate-800">
              <div className="h-full bg-sky-500" style={{ width: `${Math.min(100, (d.coverage ?? 0) * 100)}%` }} />
            </div>
            <div className="mt-1 text-[10px] text-slate-500">weight {(d.weight * 100).toFixed(0)}% · coverage {((d.coverage ?? 0) * 100).toFixed(0)}%</div>
          </div>
        ))}
      </div>

      <div className="overflow-x-auto rounded-lg border border-slate-800">
        <table className="w-full min-w-[620px] text-xs">
          <thead>
            <tr className="bg-slate-950/60 text-[10px] uppercase tracking-wide text-slate-500">
              <th className="px-2 py-1.5 text-left font-medium">Metric</th>
              <th className="px-2 py-1.5 text-right font-medium">Latest</th>
              <th className="px-2 py-1.5 text-left font-medium">Status</th>
              <th className="px-2 py-1.5 text-right font-medium">Conf.</th>
              <th className="px-2 py-1.5 text-left font-medium">Period</th>
              <th className="px-1 py-1.5" />
            </tr>
          </thead>
          <tbody>
            {rows.map(([id, label]) => <MetricRow key={id} id={id} m={r.metrics[id]} label={r.metrics[id].label ?? label} />)}
          </tbody>
        </table>
      </div>

      {r.history.signals.length > 0 && (
        <div className="space-y-1.5">
          {r.history.signals.map((sig) => (
            <div key={sig.code} className={`flex items-start gap-2 rounded-lg border px-2.5 py-1.5 text-[11px] ${SEVERITY[sig.severity] ?? SEVERITY.info}`}>
              <Sparkles className="mt-0.5 h-3 w-3 shrink-0" aria-hidden />
              <span><b className="uppercase tracking-wide">{sig.code.replace(/_/g, " ")}</b> — {sig.message} <span className="opacity-70">({sig.period})</span></span>
            </div>
          ))}
        </div>
      )}

      <p className="flex items-start gap-1.5 text-[11px] leading-relaxed text-slate-500">
        <Info className="mt-0.5 h-3 w-3 shrink-0" aria-hidden />
        <span>
          Every metric carries a status: a missing line is <b>not</b> zero. {r.missing && Object.keys(r.missing).length > 0
            ? `${Object.keys(r.missing).length} metrics have no usable source for this company; `
            : ""}
          scores are renormalised over what could be evaluated, so gaps neither help nor hurt. Statement notes are not
          in the provider feed, so no claim here is note-verified. {r.basis}
        </span>
      </p>
      {r.validation.identity.invalid > 0 && (
        <p className="flex items-start gap-1.5 text-[11px] text-amber-700 dark:text-amber-300">
          <ShieldAlert className="mt-0.5 h-3 w-3 shrink-0" aria-hidden />
          <span>{r.validation.identity.invalid} period(s) fail the balance-sheet identity (assets ≠ liabilities + equity); ratios that depend on them are flagged rather than hidden.</span>
        </p>
      )}
    </section>
  );
}
