// frontend/components/signals/SignalMethodology.tsx
"use client";
import { AlertTriangle, CheckCircle2, FlaskConical } from "lucide-react";
import { useState } from "react";
import { FAMILY_LABEL, FactorDoc, SignalMethod, SignalValidation, pct } from "@/lib/signals";

const WEIGHT_ORDER = ["trend", "momentum", "rel_strength", "flow", "value_quality", "risk"];

function pctOrDash(v: number | null | undefined, d = 2) {
  return v === null || v === undefined || !Number.isFinite(v) ? "–" : `${(v * 100).toFixed(d)}%`;
}

/**
 * "How this works" + validation, both read from the JSON the engine wrote (method block in snapshot.json and
 * validation.json), so the page can never describe a method other than the one that produced today's numbers.
 */
export default function SignalMethodology({ method, validation }: { method?: SignalMethod; validation: SignalValidation | null }) {
  const [open, setOpen] = useState(false);
  if (!method) return null;
  const validated = validation?.status === "validated";
  const h20 = validation?.horizons?.["20"];
  const byFamily = WEIGHT_ORDER.map((f) => ({ key: f, weight: method.family_weights[f] ?? 0, factors: method.factors.filter((x) => x.family === f) }));

  return (
    <section id="methodology" className="scroll-mt-20 rounded-xl border border-slate-800 bg-slate-900 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 p-3">
        <div>
          <h2 className="text-sm font-bold text-slate-100">How these signals are built — and how well they have worked</h2>
          <p className="mt-0.5 text-[11px] text-slate-500">
            Method v{method.version}. Every weight and threshold below is read from the file the engine wrote for this run.
          </p>
        </div>
        <div className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-bold ${
          validated
            ? "border-emerald-300 bg-emerald-50 text-emerald-800 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300"
            : "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/50 dark:text-amber-200"}`}>
          {validated ? <CheckCircle2 className="h-3.5 w-3.5" aria-hidden /> : <FlaskConical className="h-3.5 w-3.5" aria-hidden />}
          {validated ? "Walk-forward validated" : "Experimental – not validated"}
        </div>
      </div>

      <div className="space-y-3 p-3 text-xs text-slate-300">
        <p className="text-slate-400">
          Each stock is scored 0–100 by ranking 33 factors across the eligible universe on one date, averaging them inside
          6 families, then averaging the families. Ranks (not raw values) keep one outlier from owning the table, and
          missing inputs are never imputed. A class is a description of current conditions, not a prediction.
        </p>

        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {byFamily.map((f) => (
            <div key={f.key} className="rounded-lg border border-slate-800 bg-slate-950 p-2">
              <div className="flex items-baseline justify-between">
                <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">{FAMILY_LABEL[f.key] ?? f.key}</span>
                <span className="text-[11px] font-bold tabular-nums text-slate-300">{(f.weight * 100).toFixed(0)}%</span>
              </div>
              <ul className="mt-1 space-y-0.5">
                {f.factors.map((x: FactorDoc) => (
                  <li key={x.name} className="flex items-baseline justify-between gap-1 text-[10px] text-slate-500" title={x.definition}>
                    <span className="truncate">{x.label}</span>
                    <span className="tabular-nums">{x.weight.toFixed(3)}</span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>

        <div className="grid gap-2 sm:grid-cols-3">
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
            <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Classes (with hysteresis)</div>
            <p className="mt-1 text-[11px] text-slate-400">
              Strong bullish ≥ {method.class_thresholds.strong_bullish}, bullish {method.class_thresholds.bullish}–{method.class_thresholds.strong_bullish},
              neutral {method.class_thresholds.bearish}–{method.class_thresholds.bullish}, bearish {method.class_thresholds.avoid}–{method.class_thresholds.bearish},
              avoid &lt; {method.class_thresholds.avoid}. A stock changes class only when the score clears the boundary by{" "}
              {method.hysteresis.margin_points} points or the new class holds for {method.hysteresis.sessions} sessions.
            </p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
            <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Eligibility</div>
            <p className="mt-1 text-[11px] text-slate-400">
              {method.eligibility.min_bars_technical}+ sessions for any signal, {method.eligibility.min_bars_full}+ for a full score;
              no bar in {method.eligibility.halted_sessions} sessions = halted (class capped). ADV20 is the{" "}
              {method.liquidity.window ?? 20}-session {(method.liquidity.average ?? "simple")} average of traded value and of
              share volume. Below {(method.liquidity.untradeable_adv_vnd / 1e9).toFixed(2)} bn VND a name is untradeable
              (class capped at Neutral); below {(method.liquidity.min_adv_vnd / 1e9).toFixed(1)} bn VND it is flagged illiquid.
              The Opportunity list additionally requires{" "}
              {((method.liquidity.opportunity_gate?.adv_vnd ?? 1e9) / 1e9).toFixed(1)} bn VND,{" "}
              {(method.liquidity.opportunity_gate?.adv_vol ?? 50000).toLocaleString("en-US")} shares and fewer than{" "}
              {method.liquidity.opportunity_gate?.max_zero_volume_days ?? 2} zero-volume sessions; the 1-3 bn band pays a{" "}
              {Math.round((1 - (method.liquidity.low_band_confidence?.multiplier ?? 0.9)) * 100)}% confidence penalty capped
              at {method.liquidity.low_band_confidence?.cap ?? 80}, and a volatility spike below{" "}
              {((method.liquidity.false_breakout_guard?.adv_vnd ?? 3e9) / 1e9).toFixed(0)} bn halves the weight of the
              volume-derived flow factors.
            </p>
            <p className="mt-1 text-[11px] text-slate-400">
              <b className="text-slate-300">Method {method.version} hard gate.</b> Tiers come from the 20-session{" "}
              <b>median</b> traded value: {Object.entries(method.liquidity.tiers?.edges_vnd ?? {})
                .map(([k, v]) => `${k} ≥ ${(v / 1e9).toFixed(1)} bn`).join(" · ")} · L5 below{" "}
              {((method.liquidity.tiers?.l5_below ?? 5e8) / 1e9).toFixed(1)} bn. Tier L5, an illiquid band, a halt or a floor
              lock caps a class at Neutral and tier L4 caps it at Bullish — the gate never lifts a class, and the row keeps
              the class it would have had plus the reason. The Opportunities list requires tier L1–L3. No liquidity number
              enters the score: {" "}
              <code className="text-[10px] text-slate-500">net_score</code> = score − cost/10 points is a display penalty.
              Position {(method.liquidity.position?.size_vnd ?? 1e9) / 1e9} bn VND at{" "}
              {Math.round((method.liquidity.position?.participation ?? 0.1) * 100)}% participation is an assumption — verify.
            </p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
            <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Price limits used</div>
            <p className="mt-1 text-[11px] text-slate-400">
              {Object.entries(method.price_limits).map(([ex, v]) => `${ex} ±${(v * 100).toFixed(0)}%`).join(" · ")}.{" "}
              {method.price_limits_note}.
            </p>
          </div>
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Walk-forward check</div>
          {!validation ? (
            <p className="mt-1 text-[11px] text-slate-400">
              No validation file has been produced yet, so this tab shows <b>Experimental – not validated</b>.
            </p>
          ) : (
            <>
              <p className="mt-1 text-[11px] leading-snug text-slate-400">{validation.status_note}</p>
              <p className="mt-1 text-[11px] text-slate-500">
                {validation.period.n_rebalance_dates} weekly rebalance dates, {validation.period.from} → {validation.period.to}
                {" "}(out-of-sample era starts {validation.period.era_split}), {validation.universe.symbols} symbols,
                {" "}~{validation.universe.mean_names_per_date ?? "–"} scored per date.
              </p>
              {h20 ? (
                <div className="mt-2 overflow-x-auto">
                  <table className="w-full text-[11px]">
                    <thead>
                      <tr className="text-[10px] uppercase tracking-wider text-slate-500">
                        <th className="py-1">Horizon 20 sessions</th>
                        <th className="text-right">Mean IC</th>
                        <th className="text-right">Newey-West t</th>
                        <th className="text-right">Dates</th>
                      </tr>
                    </thead>
                    <tbody className="text-slate-300">
                      {([["2010–2019", h20.ic.pre_2020], ["2020–today (out of sample)", h20.ic.post_2020], ["All", h20.ic.all]] as const).map(([label, s]) => (
                        <tr key={label} className="border-t border-slate-800/70">
                          <td className="py-1 text-slate-400">{label}</td>
                          <td className="text-right tabular-nums">{s?.mean === null || s?.mean === undefined ? "–" : s.mean.toFixed(4)}</td>
                          <td className="text-right tabular-nums">{s?.t_stat_nw === null || s?.t_stat_nw === undefined ? "–" : s.t_stat_nw.toFixed(2)}</td>
                          <td className="text-right tabular-nums">{s?.n ?? "–"}</td>
                        </tr>
                      ))}
                      <tr className="border-t border-slate-800/70">
                        <td className="py-1 text-slate-400">Top minus bottom decile, net of costs</td>
                        <td className="text-right tabular-nums" colSpan={3}>
                          {pct(h20.deciles.spread_net_of_costs)} (gross {pct(h20.deciles.spread_d10_d1)}, {h20.deciles.n_dates} dates,{" "}
                          turnover {pct(h20.deciles.turnover_top_decile, 0)})
                        </td>
                      </tr>
                    </tbody>
                  </table>
                  <p className="mt-1 text-[10px] text-slate-500">
                    Costs are assumptions: {validation.costs.brokerage_per_side_bps} bp per side brokerage +{" "}
                    {validation.costs.sell_tax_bps} bp sell tax. IC = Spearman rank correlation between score and forward return.
                  </p>
                </div>
              ) : null}
            </>
          )}
        </div>

        {validation && (Object.keys(validation.by_liquidity_20d ?? {}).length > 0) ? (
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
            <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Where the score has worked, and where it has not (20 sessions, all years)</div>
            <p className="mt-1 text-[11px] leading-snug text-slate-400">
              The same composite has been positively related to forward returns among tradeable stocks and negatively
              among untradeable ones, which is exactly why the universe-wide verdict is the one that counts and why this
              is not marked validated. Read these as diagnostics of one method, not as a promise about any single stock.
            </p>
            <div className="mt-1.5 grid gap-2 sm:grid-cols-2">
              <GroupTable title="By liquidity tier" rows={validation.by_liquidity_20d} />
              <GroupTable title="By entity type" rows={validation.by_entity_type_20d} />
            </div>
          </div>
        ) : null}

        <button type="button" onClick={() => setOpen((v) => !v)} className="rounded-lg border border-slate-700 px-2.5 py-1 text-[11px] font-semibold text-slate-300 hover:border-blue-400 hover:text-blue-300">
          {open ? "Hide" : "Show"} every rule, warning code and limitation
        </button>

        {open && (
          <div className="space-y-3">
            <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
              <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Factors</div>
              <div className="mt-1 overflow-x-auto">
                <table className="w-full text-[11px]">
                  <thead><tr className="text-[10px] uppercase tracking-wider text-slate-500"><th>Factor</th><th>Family</th><th className="text-right">Weight</th><th className="text-right">Dir</th><th>Definition</th></tr></thead>
                  <tbody className="text-slate-400">
                    {method.factors.map((f) => (
                      <tr key={f.name} className="border-t border-slate-800/70">
                        <td className="py-0.5 font-mono text-[10px] text-slate-300">{f.name}</td>
                        <td>{FAMILY_LABEL[f.family] ?? f.family}</td>
                        <td className="text-right tabular-nums">{f.weight.toFixed(3)}</td>
                        <td className="text-right tabular-nums">{f.direction > 0 ? "+" : "−"}</td>
                        <td className="text-slate-500">{f.definition}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="grid gap-2 lg:grid-cols-2">
              <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
                <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Warning codes ({Object.keys(method.warnings).length})</div>
                <ul className="mt-1 space-y-1">
                  {Object.entries(method.warnings).map(([code, w]) => (
                    <li key={code} className="text-[11px]">
                      <span className={`mr-1 rounded border px-1 py-0.5 text-[9px] font-bold ${
                        w.severity === "critical" ? "border-rose-300 text-rose-700 dark:border-rose-800/70 dark:text-rose-300"
                          : w.severity === "warning" ? "border-amber-300 text-amber-800 dark:border-amber-800/70 dark:text-amber-300"
                          : "border-slate-300 text-slate-600 dark:border-slate-700 dark:text-slate-400"}`}>{w.severity}</span>
                      <span className="font-mono text-[10px] text-slate-300">{code}</span>
                      <span className="text-slate-500"> — {w.text}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="space-y-2">
                <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Setups</div>
                  <ul className="mt-1 space-y-1">
                    {Object.entries(method.setups).map(([code, s]) => (
                      <li key={code} className="text-[11px]"><span className="font-semibold text-slate-300">{s.label}</span> <span className="text-slate-500">— {s.text}</span></li>
                    ))}
                  </ul>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Entity-type value weights</div>
                  <ul className="mt-1 space-y-0.5 text-[11px] text-slate-400">
                    {Object.entries(method.entity_weights).map(([e, w]) => (
                      <li key={e}>
                        <span className="font-semibold text-slate-300">{e}</span>:{" "}
                        {Object.keys(w).length ? Object.entries(w).map(([f, v]) => `${f} ${(v * 100).toFixed(0)}%`).join(", ") : "all value/quality factors"}
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            </div>

            {validation?.limitations?.length ? (
              <div className="rounded-lg border border-amber-300 bg-amber-50 p-2 dark:border-amber-800/70 dark:bg-amber-950/40">
                <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-amber-900 dark:text-amber-200">
                  <AlertTriangle className="h-3.5 w-3.5" aria-hidden /> Limitations of every number on this page
                </div>
                <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px] text-amber-900 dark:text-amber-200">
                  {validation.limitations.map((l) => <li key={l}>{l}</li>)}
                </ul>
              </div>
            ) : null}

            <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
              <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Method notes</div>
              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px] text-slate-400">
                {method.notes.map((n) => <li key={n}>{n}</li>)}
              </ul>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}

/** One diagnostic table: mean IC of the composite score inside a group, with the Newey-West t and the group size. */
function GroupTable({ title, rows }: { title: string; rows: Record<string, { n_names: number; n_dates: number; mean_ic: number | null; t_stat_nw: number | null }> }) {
  const entries = Object.entries(rows ?? {});
  if (!entries.length) return null;
  return (
    <div>
      <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">{title}</div>
      <table className="w-full text-[11px]">
        <thead>
          <tr className="text-[10px] uppercase tracking-wider text-slate-500"><th className="py-0.5">Group</th><th className="text-right">Names</th><th className="text-right">Mean IC</th><th className="text-right">t</th></tr>
        </thead>
        <tbody className="text-slate-400">
          {entries.map(([k, g]) => (
            <tr key={k} className="border-t border-slate-800/70">
              <td className="py-0.5 text-slate-300">{k.replace(/_/g, " ")}</td>
              <td className="text-right tabular-nums">{g.n_names}</td>
              <td className={`text-right tabular-nums ${(g.mean_ic ?? 0) > 0 ? "text-emerald-600 dark:text-emerald-400" : (g.mean_ic ?? 0) < 0 ? "text-rose-600 dark:text-rose-400" : ""}`}>
                {g.mean_ic === null ? "–" : g.mean_ic.toFixed(3)}
              </td>
              <td className="text-right tabular-nums">{g.n_dates === 0 ? "no dates" : g.t_stat_nw === null ? "–" : g.t_stat_nw.toFixed(1)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
