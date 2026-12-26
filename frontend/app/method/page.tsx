// frontend/app/method/page.tsx
"use client";
import { ArrowLeft, FlaskConical, ShieldCheck } from "lucide-react";
import Link from "next/link";
import FactorEvidence from "@/components/signals/FactorEvidence";
import SignalMethodology from "@/components/signals/SignalMethodology";
import { Page } from "@/components/Ui";
import { useJSON } from "@/lib/data";
import { SignalSnapshot, SignalValidation } from "@/lib/signals";

/**
 * "How are these signals built, and how well have they worked?" — the whole evidence file, on its own tab.
 *
 * The Signals tab had grown to eleven screens: the live list plus the method, the walk-forward check, the family
 * attribution, the published-list result, the product bar, the factor library and the limitations. Splitting it here keeps
 * the Signals tab about *today's* list and gives the evidence room to be read — nothing is hidden, the verdict travels with
 * the list (`components/signals/MethodLink.tsx`) and links back to this page.
 */
export default function MethodPage() {
  const snap = useJSON<SignalSnapshot>("signals/snapshot.json");
  const validation = useJSON<SignalValidation>("signals/validation.json");
  const method = snap.data?.method;
  const validated = validation.data?.status === "validated";

  return (
    <Page title="Method & evidence">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <Link
          href="/signals"
          className="inline-flex items-center gap-1 rounded-full border border-slate-700 px-2.5 py-1 font-semibold text-slate-300 transition hover:border-blue-400 hover:text-blue-300"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden /> Back to today&apos;s signals
        </Link>
        {method ? (
          <span className="rounded-full border border-slate-700 px-2.5 py-1 font-semibold text-slate-300">
            Method v{method.version}
          </span>
        ) : null}
        {validation.data ? (
          <span
            className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 font-bold ${
              validated
                ? "border-emerald-300 bg-emerald-50 text-emerald-800 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300"
                : "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/50 dark:text-amber-200"
            }`}
            title={validation.data.status_note}
          >
            {validated ? <ShieldCheck className="h-3.5 w-3.5" aria-hidden /> : <FlaskConical className="h-3.5 w-3.5" aria-hidden />}
            {validated ? "Walk-forward validated" : "Experimental – not validated"}
          </span>
        ) : null}
        {validation.data ? (
          <span className="text-slate-500">
            {validation.data.period.n_rebalance_dates} weekly rebalance dates, {validation.data.period.from} →{" "}
            {validation.data.period.to}
          </span>
        ) : null}
      </div>

      <p className="rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-[11px] leading-snug text-slate-400">
        Everything the Signals tab shows is measured here: the factor library and its weights, the classes and the
        liquidity gate, the walk-forward check, which families and factors carried the relationship, what the published
        selection has earned against the tradeable universe, and the bar it is judged against from 2027. Every number is
        computed from the JSON the engine wrote for this run — the page cannot describe a method other than the one that
        produced today&apos;s list — and every limitation is stated in full at the bottom.
      </p>

      <SignalMethodology method={method} validation={validation.data} />
      <FactorEvidence attribution={validation.data?.attribution} />

      <p className="pb-6 text-center text-[10px] text-slate-500">
        Descriptive statistics on stored daily prices and filings, measured net of assumed costs. Not investment advice,
        not a recommendation and not a forecast of returns.
      </p>
    </Page>
  );
}
