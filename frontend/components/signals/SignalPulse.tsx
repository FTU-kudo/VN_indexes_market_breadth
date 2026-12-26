// frontend/components/signals/SignalPulse.tsx
"use client";
import { ArrowRight, FlaskConical, ShieldCheck, Sparkles } from "lucide-react";
import Link from "next/link";
import { CLASS_LABEL, REGIME_LABEL, SignalClass, SignalSummary, SignalValidation, pct } from "@/lib/signals";
import { useJSON } from "@/lib/data";

const ORDER: SignalClass[] = ["strong_bullish", "bullish", "neutral", "bearish", "avoid"];
const BAR: Record<SignalClass, string> = {
  strong_bullish: "bg-emerald-700",
  bullish: "bg-emerald-500",
  neutral: "bg-slate-500",
  bearish: "bg-rose-400",
  avoid: "bg-rose-600",
};

/**
 * One-glance summary of the Signal Analysis tab for the Overview page. Reads the small aggregate files only
 * (summary ~38 KB, validation ~50 KB) so it adds no weight to the landing page, and renders nothing at all when the
 * signals step has not produced a snapshot yet (the tab is fail-soft, the landing page must never look broken).
 */
export default function SignalPulse() {
  const summary = useJSON<SignalSummary>("signals/summary.json");
  const validation = useJSON<SignalValidation>("signals/validation.json");
  if (!summary.data) return null;

  const s = summary.data;
  const counts = s.counts ?? {};
  const total = ORDER.reduce((n, c) => n + (counts[c] ?? 0), 0);
  const validated = validation.data?.status === "validated";
  // regime_history ends with the latest session, which is the state the snapshot was scored under
  const regime = s.regime_history?.[s.regime_history.length - 1]?.state ?? "neutral";
  const picks = [
    { key: "opportunities", label: "Strongest setups", tone: "emerald" as const, rows: s.opportunities ?? [] },
    { key: "risks", label: "Biggest risk flags", tone: "rose" as const, rows: s.risks ?? [] },
  ];

  return (
    <section aria-label="Signal Analysis" className="rounded-xl border border-slate-800 bg-slate-900 px-4 py-3 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="inline-flex items-center gap-1.5 text-sm font-bold text-slate-100">
            <Sparkles className="h-4 w-4 text-fuchsia-600 dark:text-fuchsia-400" aria-hidden /> Signal Analysis
          </h2>
          <span className="rounded-full border border-slate-700 px-2 py-0.5 text-[10px] font-semibold tabular-nums text-slate-400">{s.as_of}</span>
          <span className="rounded-full border border-slate-700 px-2 py-0.5 text-[10px] font-bold text-slate-300">
            Regime: {REGIME_LABEL[regime] ?? regime}
          </span>
          <span
            title={validation.data?.status_note ?? "No walk-forward run yet"}
            className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-bold ${
              validated
                ? "border-emerald-300 bg-emerald-50 text-emerald-800 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300"
                : "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/50 dark:text-amber-200"}`}
          >
            {validated ? <ShieldCheck className="h-3 w-3" aria-hidden /> : <FlaskConical className="h-3 w-3" aria-hidden />}
            {validated ? "Validated" : "Experimental – not validated"}
          </span>
        </div>
        <Link href="/signals" className="inline-flex items-center gap-1 text-xs font-semibold text-blue-700 hover:underline dark:text-blue-400">
          Open the tab <ArrowRight className="h-3.5 w-3.5" aria-hidden />
        </Link>
      </div>

      <div className="mt-2 flex h-2 overflow-hidden rounded-full bg-slate-800" role="img" aria-label="Share of stocks by signal class">
        {ORDER.map((c) => {
          const w = total ? ((counts[c] ?? 0) / total) * 100 : 0;
          if (w <= 0) return null;
          return (
            <span
              key={c}
              className={BAR[c]}
              style={{ width: `${w}%` }}
              title={`${CLASS_LABEL[c]}: ${counts[c] ?? 0} (${pct(w, 1)})`}
            />
          );
        })}
      </div>
      <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[10px] text-slate-400">
        {ORDER.map((c) => (
          <Link key={c} href={`/signals?class=${c}`} className="inline-flex items-center gap-1 hover:text-slate-100">
            <span className={`h-1.5 w-1.5 rounded-full ${BAR[c]}`} aria-hidden />
            {CLASS_LABEL[c]} <span className="tabular-nums text-slate-300">{counts[c] ?? 0}</span>
          </Link>
        ))}
      </div>

      <div className="mt-2 grid gap-2 sm:grid-cols-2">
        {picks.map((group) => (
          <div key={group.key}>
            <div className={`text-[10px] font-bold uppercase tracking-wider ${group.tone === "emerald" ? "text-emerald-700 dark:text-emerald-400" : "text-rose-700 dark:text-rose-400"}`}>
              {group.label}
            </div>
            <div className="mt-1 flex flex-wrap gap-1.5">
              {group.rows.slice(0, 4).map((p) => (
                <Link
                  key={`${group.key}-${p.symbol}`}
                  href={`/signals?q=${p.symbol}`}
                  title={`${CLASS_LABEL[(p.signal ?? "neutral") as SignalClass]} · score ${p.score === null ? "–" : p.score.toFixed(1)} · confidence ${p.confidence === null ? "–" : p.confidence.toFixed(0)}`}
                  className="inline-flex items-baseline gap-1 rounded-lg border border-slate-700 px-2 py-0.5 text-[11px] hover:border-slate-500"
                >
                  <span className="font-bold text-slate-100">{p.symbol}</span>
                  <span className={`tabular-nums ${group.tone === "emerald" ? "text-emerald-700 dark:text-emerald-400" : "text-rose-700 dark:text-rose-400"}`}>
                    {p.score === null ? "–" : p.score.toFixed(1)}
                  </span>
                </Link>
              ))}
              {group.rows.length === 0 ? <span className="text-[11px] text-slate-500">Nothing today.</span> : null}
            </div>
          </div>
        ))}
      </div>

      <p className="mt-2 text-[10px] leading-snug text-slate-500">
        Ranks of current price structure, money flow and reported fundamentals across {total.toLocaleString("en-US")} stocks —
        a description of the tape, not a forecast or investment advice. Only listed stocks exist in the data
        (survivorship bias), so every historical figure is optimistic.
      </p>
    </section>
  );
}
