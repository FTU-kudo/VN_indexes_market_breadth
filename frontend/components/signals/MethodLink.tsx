// frontend/components/signals/MethodLink.tsx
"use client";
import { ArrowRight, FlaskConical, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { SignalValidation } from "@/lib/signals";

/**
 * The one-line answer to "how were these signals built, and have they worked?".
 *
 * The full method, the walk-forward check, the family attribution, what the published list has earned and the bar it is
 * judged against live on /method. Keeping the verdict here — next to the numbers it qualifies — is the point: the tab is
 * shorter, not quieter about its own evidence.
 */
export default function MethodLink({ validation }: { validation: SignalValidation | null }) {
  const validated = validation?.status === "validated";
  const fam = validation?.attribution?.families?.composite;
  const ic = (h: string) => fam?.horizons?.[h]?.tradeable?.all?.mean ?? null;
  const icAll = (h: string) => fam?.horizons?.[h]?.all?.all?.mean ?? null;
  const t = (h: string) => fam?.horizons?.[h]?.tradeable?.all?.t_stat_nw ?? null;
  const p5 = validation?.portfolio?.horizons?.["5"];
  const bar = validation?.product;

  const pct = (v: number | null | undefined) =>
    v === null || v === undefined || !Number.isFinite(v) ? "–" : `${v > 0 ? "+" : ""}${(v * 100).toFixed(2)}%`;
  const icText = (v: number | null | undefined) =>
    v === null || v === undefined || !Number.isFinite(v) ? "–" : `${v > 0 ? "+" : ""}${v.toFixed(3)}`;
  const tone = (v: number | null | undefined) =>
    v === null || v === undefined || !Number.isFinite(v) ? "text-slate-500"
      : v > 0 ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400";

  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900 p-2.5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-bold text-slate-100">Method &amp; evidence</h2>
          <span
            className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-bold ${
              validated
                ? "border-emerald-300 bg-emerald-50 text-emerald-800 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300"
                : "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/50 dark:text-amber-200"
            }`}
            title={validation?.status_note ?? "No validation run yet"}
          >
            {validated ? <ShieldCheck className="h-3 w-3" aria-hidden /> : <FlaskConical className="h-3 w-3" aria-hidden />}
            {validated ? "Walk-forward validated" : "Experimental – not validated"}
          </span>
          {bar ? (
            <span className="rounded-full border border-slate-600 px-2 py-0.5 text-[10px] font-semibold text-slate-300"
              title={bar.bar}>
              Product bar: {bar.status}
            </span>
          ) : null}
        </div>
        <Link
          href="/method"
          className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1 text-[11px] font-semibold text-slate-200 transition hover:border-blue-400 hover:text-blue-300"
        >
          Weights, factors, validation and what the list has earned
          <ArrowRight className="h-3 w-3" aria-hidden />
        </Link>
      </div>

      <div className="mt-1.5 grid gap-1.5 text-[11px] sm:grid-cols-3">
        <div className="rounded-lg border border-slate-800 bg-slate-950 p-1.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500">Rank IC, 20 sessions</div>
          <div className="mt-0.5 text-slate-300">
            tradeable <span className={`font-bold tabular-nums ${tone(ic("20"))}`}>{icText(ic("20"))}</span>
            <span className="text-slate-500"> (t {t("20") === null ? "–" : t("20")!.toFixed(1)})</span>
          </div>
          <div className="text-slate-300">
            all names <span className={`font-bold tabular-nums ${tone(icAll("20"))}`}>{icText(icAll("20"))}</span>
          </div>
          <div className="mt-0.5 text-[10px] leading-snug text-slate-500">The negative headline comes from names the site never publishes.</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-950 p-1.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500">Published rule, 5 sessions</div>
          <div className="mt-0.5 text-slate-300">
            vs tradeable universe <span className={`font-bold tabular-nums ${tone(p5?.excess?.all?.mean)}`}>{pct(p5?.excess?.all?.mean)}</span>
            <span className="text-slate-500"> (t {p5?.excess?.all?.t_stat_nw === null || p5?.excess?.all?.t_stat_nw === undefined ? "–" : p5.excess.all.t_stat_nw.toFixed(1)})</span>
          </div>
          <div className="text-slate-300">
            2020→ <span className={`font-bold tabular-nums ${tone(p5?.excess?.post_2020?.mean)}`}>{pct(p5?.excess?.post_2020?.mean)}</span>
            <span className="text-slate-500"> · hit {p5?.hit_rate === null || p5?.hit_rate === undefined ? "–" : `${(p5.hit_rate * 100).toFixed(0)}%`}</span>
          </div>
          <div className="mt-0.5 text-[10px] leading-snug text-slate-500">A 1–2 week tactical list: the edge fades by 20–60 sessions.</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-950 p-1.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500">How to read a class</div>
          <p className="mt-0.5 text-[10px] leading-snug text-slate-400">
            A class describes current conditions across six families; it is not a forecast. Every number on this tab is
            optimistic by an unknown amount (survivorship) and measured net of assumed costs.
          </p>
        </div>
      </div>
    </section>
  );
}
