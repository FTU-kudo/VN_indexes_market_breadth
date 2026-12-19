// frontend/components/signals/SignalDrawer.tsx
"use client";
import { ArrowUpRight, X } from "lucide-react";
import Link from "next/link";
import { useEffect } from "react";
import {
  CLASS_BADGE, CLASS_LABEL, CLASS_MEANING, FAMILY_LABEL, LIQ_TIER_BADGE, LIQ_TIER_LABEL, SETUP_LABEL, SEVERITY_BADGE,
  SignalClass, SignalMethod, SignalRow, classScoreTone, gateReasonText, pct, vnd,
} from "@/lib/signals";

/** Right-hand detail panel for one stock. Everything shown comes from the same snapshot row the table shows. */
export default function SignalDrawer({ row, method, onClose }: { row: SignalRow | null; method?: SignalMethod; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  if (!row) return null;
  const cls = (row.signal ?? "neutral") as SignalClass;
  const subs = Object.entries(row.sub ?? {}).filter(([, v]) => v !== null && v !== undefined) as [string, number][];
  const critical = (row.warnings ?? []).filter((w) => w.severity === "critical");
  const others = (row.warnings ?? []).filter((w) => w.severity !== "critical");
  const dq = row.data_quality;

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/40 backdrop-blur-xs" onClick={onClose}>
      <aside
        className="h-full w-full max-w-md overflow-y-auto border-l border-slate-800 bg-slate-900 p-4 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-label={`${row.symbol} signal detail`}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-lg font-extrabold text-slate-100">{row.symbol}</h2>
              <span className="rounded border border-slate-700 px-1.5 py-0.5 text-[10px] font-semibold text-slate-400">{row.exchange}</span>
              <span className="text-[10px] uppercase tracking-wide text-slate-500">{row.entity_type}</span>
            </div>
            <p className="mt-0.5 text-xs text-slate-500">{row.sector} · {row.group}</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="rounded p-1 text-slate-400 hover:text-slate-100">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-3 flex items-center gap-3">
          <div className={`rounded-lg border px-2.5 py-1 text-xs font-bold ${CLASS_BADGE[cls]}`}>{CLASS_LABEL[cls]}</div>
          <div className={`text-2xl font-extrabold tabular-nums ${classScoreTone(row.score)}`}>{row.score === null ? "–" : row.score.toFixed(1)}</div>
          <div className="text-[11px] leading-tight text-slate-500">
            score (0–100)<br />confidence {row.confidence === null ? "–" : `${row.confidence.toFixed(0)}/100`}
          </div>
        </div>
        <p className="mt-2 rounded-lg bg-slate-950 px-2.5 py-1.5 text-[11px] text-slate-400">{CLASS_MEANING[cls]}.</p>

        <div className="mt-3 grid grid-cols-3 gap-2 text-xs">
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
            <div className="text-[10px] uppercase tracking-wider text-slate-500">Close</div>
            <div className="font-bold tabular-nums text-slate-200">{row.close === null ? "–" : row.close.toFixed(2)}</div>
            <div className={`text-[10px] tabular-nums ${(row.chg_pct ?? 0) >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"}`}>
              {row.chg_pct === null ? "–" : `${row.chg_pct > 0 ? "+" : ""}${row.chg_pct.toFixed(2)}%`}
            </div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
            <div className="text-[10px] uppercase tracking-wider text-slate-500">ADV20</div>
            <div className="font-bold tabular-nums text-slate-200">{vnd(row.adv20_vnd)}</div>
            <div className="text-[10px] text-slate-500">
              {row.adv20_vol === null || row.adv20_vol === undefined ? "–" : `${Math.round(row.adv20_vol).toLocaleString("en-US")} sh`} ·{" "}
              {row.liquidity_band ?? dq?.liquidity ?? "–"}
            </div>
            <div className="text-[10px] text-slate-600">{row.zero_vol_days_20 ?? "–"} dead session(s) in 20</div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
            <div className="text-[10px] uppercase tracking-wider text-slate-500">In class</div>
            <div className="font-bold tabular-nums text-slate-200">{row.days_in_signal ?? "–"}</div>
            <div className="text-[10px] text-slate-500">sessions</div>
          </div>
        </div>

        {row.signal_cap ? (
          <p className="mt-3 rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/40 dark:text-amber-200">
            {gateReasonText(row.signal_cap)}
            {row.class_before_gate && row.class_before_gate !== row.signal
              ? ` The score alone would put it at ${CLASS_LABEL[row.class_before_gate as SignalClass] ?? row.class_before_gate}.`
              : ""}
          </p>
        ) : null}

        <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
            <div className="text-[10px] uppercase tracking-wider text-slate-500">Median traded value</div>
            <div className="flex items-center gap-1.5">
              <span className="font-bold tabular-nums text-slate-200">{vnd(row.median_value_vnd ?? null)}</span>
              {row.liq_tier ? (
                <span className={`rounded border px-1 py-0.5 text-[9px] font-bold ${LIQ_TIER_BADGE[row.liq_tier] ?? ""}`} title={LIQ_TIER_LABEL[row.liq_tier] ?? row.liq_tier}>
                  {row.liq_tier}
                </span>
              ) : null}
            </div>
            <div className="text-[10px] text-slate-600">
              {row.turnover_pct === null || row.turnover_pct === undefined ? "turnover –" : `${row.turnover_pct.toFixed(3)}% of market cap`}
            </div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
            <div className="text-[10px] uppercase tracking-wider text-slate-500">Exit (1 bn @ 10%)</div>
            <div className={`font-bold tabular-nums ${row.exit_difficult ? "text-rose-600 dark:text-rose-400" : "text-slate-200"}`}>
              {row.days_to_exit === null || row.days_to_exit === undefined ? "–" : `${row.days_to_exit.toFixed(1)} d`}
            </div>
            <div className="text-[10px] text-slate-600">
              spread {row.spread_bps === null || row.spread_bps === undefined ? "–" : `${row.spread_bps.toFixed(0)} bps`}
              {" · "}cost {row.cost_bps === null || row.cost_bps === undefined ? "–" : `${row.cost_bps.toFixed(0)} bps`}
            </div>
          </div>
        </div>
        <p className="mt-1 text-[10px] leading-snug text-slate-500">
          Liquidity score {row.liq_score === null || row.liq_score === undefined ? "–" : row.liq_score.toFixed(0)}/100
          (value, exit, stability, smoothness) · net score{" "}
          {row.net_score === null || row.net_score === undefined ? "–" : row.net_score.toFixed(1)} after the assumed
          round-trip cost. Position size, participation cap and the impact coefficient are assumptions — verify; liquidity
          never moves the score itself.
        </p>

        <h3 className="mt-4 text-[11px] font-bold uppercase tracking-wider text-slate-500">Family scores</h3>
        <div className="mt-1 space-y-1.5">
          {subs.length === 0 ? <p className="text-xs text-slate-500">No family could be computed.</p> : subs.map(([k, v]) => (
            <div key={k} className="flex items-center gap-2 text-xs">
              <span className="w-32 shrink-0 text-slate-400">{FAMILY_LABEL[k] ?? k}</span>
              <div className="h-1.5 flex-1 overflow-hidden rounded bg-slate-800">
                <div className={`h-full ${v >= 60 ? "bg-emerald-500" : v <= 40 ? "bg-rose-500" : "bg-slate-500"}`} style={{ width: `${Math.max(2, Math.min(100, v))}%` }} />
              </div>
              <span className="w-10 shrink-0 text-right tabular-nums text-slate-300">{v.toFixed(0)}</span>
              {method ? <span className="w-9 shrink-0 text-right text-[10px] text-slate-600">{((method.family_weights[k] ?? 0) * 100).toFixed(0)}%</span> : null}
            </div>
          ))}
        </div>

        <h3 className="mt-4 text-[11px] font-bold uppercase tracking-wider text-slate-500">What drives the score</h3>
        {row.drivers?.length ? (
          <ul className="mt-1 space-y-1 text-xs text-slate-300">
            {row.drivers.map((d) => (
              <li key={d.factor} className="flex items-center justify-between gap-2 rounded border border-slate-800 bg-slate-950 px-2 py-1">
                <span className="truncate text-slate-400">{d.factor}</span>
                <span className="tabular-nums">
                  p{d.percentile === null ? "–" : d.percentile.toFixed(0)}
                  <span className={`ml-2 ${(d.contribution ?? 0) >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"}`}>
                    {(d.contribution ?? 0) >= 0 ? "+" : ""}{(d.contribution ?? 0).toFixed(2)}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        ) : <p className="mt-1 text-xs text-slate-500">No single factor dominates.</p>}

        <h3 className="mt-4 text-[11px] font-bold uppercase tracking-wider text-slate-500">Setups</h3>
        {row.setups?.length ? (
          <div className="mt-1 flex flex-wrap gap-1.5">
            {row.setups.map((s) => (
              <span key={s} title={method?.setups?.[s]?.text} className="rounded border border-cyan-200 bg-cyan-50 px-1.5 py-0.5 text-[11px] font-semibold text-cyan-800 dark:border-cyan-900/70 dark:bg-cyan-950/40 dark:text-cyan-300">
                {SETUP_LABEL[s] ?? s}
              </span>
            ))}
          </div>
        ) : <p className="mt-1 text-xs text-slate-500">None of the 7 setups applies today.</p>}

        <h3 className="mt-4 text-[11px] font-bold uppercase tracking-wider text-slate-500">Warnings</h3>
        {row.warnings?.length ? (
          <ul className="mt-1 space-y-1.5">
            {[...critical, ...others].map((w) => (
              <li key={w.code + w.text} className="rounded border border-slate-800 bg-slate-950 p-2 text-[11px]">
                <div className="flex items-center gap-2">
                  <span className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${SEVERITY_BADGE[w.severity]}`}>{w.severity}</span>
                  <span className="font-semibold text-slate-300">{w.code}</span>
                </div>
                <p className="mt-1 text-slate-400">{w.text}</p>
              </li>
            ))}
          </ul>
        ) : <p className="mt-1 text-xs text-slate-500">No rule fired.</p>}

        {dq ? (
          <>
            <h3 className="mt-4 text-[11px] font-bold uppercase tracking-wider text-slate-500">Data quality</h3>
            <dl className="mt-1 grid grid-cols-2 gap-x-2 gap-y-1 text-[11px] text-slate-400">
              <dt>Bars in window</dt><dd className="text-right tabular-nums text-slate-300">{dq.bars_in_window ?? "–"} of {dq.bars ?? "–"}</dd>
              <dt>First bar</dt><dd className="text-right tabular-nums text-slate-300">{dq.first_bar ?? "–"}</dd>
              <dt>Filing age</dt><dd className="text-right tabular-nums text-slate-300">{dq.filing_age_days === null || dq.filing_age_days === undefined ? "–" : `${dq.filing_age_days.toFixed(0)} d`}</dd>
              <dt>Fundamentals</dt><dd className="text-right text-slate-300">{dq.has_fundamentals ? "available" : "missing"}</dd>
              <dt>Ranked in sector</dt><dd className="text-right text-slate-300">{dq.sector_ranked ? "yes" : "market-wide"}</dd>
              <dt>Factor completeness</dt><dd className="text-right tabular-nums text-slate-300">{pct((dq.completeness ?? 0) * 100, 0)}</dd>
            </dl>
            {dq.entity_evidence?.length ? (
              <p className="mt-1 text-[10px] leading-snug text-slate-500">Entity type {row.entity_type} from: {dq.entity_evidence.slice(0, 3).join("; ")}.</p>
            ) : null}
          </>
        ) : null}

        <Link href={`/stock/${row.symbol}`} className="mt-4 inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1.5 text-xs font-semibold text-slate-200 hover:border-blue-400 hover:text-blue-300">
          Open the full chart <ArrowUpRight className="h-3.5 w-3.5" aria-hidden />
        </Link>
        <p className="mt-3 text-[10px] leading-snug text-slate-500">
          Descriptive statistics of past price and filings, not a forecast and not investment advice.
        </p>
      </aside>
    </div>
  );
}
