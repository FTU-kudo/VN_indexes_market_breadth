// frontend/components/signals/FactorEvidence.tsx
"use client";
import { Attribution, FAMILY_LABEL } from "@/lib/signals";

const ORDER = ["trend", "momentum", "rel_strength", "flow", "value_quality", "risk"];

function ic(v: number | null | undefined) {
  return v === null || v === undefined || !Number.isFinite(v) ? "–" : `${v > 0 ? "+" : ""}${v.toFixed(3)}`;
}

function tval(v: number | null | undefined) {
  return v === null || v === undefined || !Number.isFinite(v) ? "–" : v.toFixed(1);
}

function tone(v: number | null | undefined) {
  if (v === null || v === undefined || !Number.isFinite(v)) return "text-slate-500";
  return v > 0 ? "text-emerald-600 dark:text-emerald-400" : v < 0 ? "text-rose-600 dark:text-rose-400" : "text-slate-400";
}

/**
 * Every factor's own information coefficient, sorted by how it did on the names the site can publish.
 *
 * The composite hides its parts: a factor with a real weight and no measurable relationship is a cost, and this table is
 * where that is visible instead of being averaged away. Read it as a diagnostic of one method on one history — not as a
 * ranking of stocks, and not as a promise that a factor keeps its sign.
 */
export default function FactorEvidence({ attribution }: { attribution: Attribution | null | undefined }) {
  const rows = Object.entries(attribution?.factors ?? {});
  if (!rows.length) return null;
  const get = (f: (typeof rows)[number][1], h: string) => f.horizons?.[h]?.tradeable?.all ?? null;
  const sorted = [...rows].sort((a, b) => {
    const va = get(a[1], "20")?.mean ?? -Infinity;
    const vb = get(b[1], "20")?.mean ?? -Infinity;
    return vb - va;
  });
  const positive = sorted.filter((r) => (get(r[1], "20")?.mean ?? 0) > 0).length;

  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900 p-2.5 shadow-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-sm font-bold text-slate-100">Every factor, on the names the site can publish</h2>
        <span className="text-[10px] text-slate-500">
          {positive} of {sorted.length} factors positive at 20 sessions · sorted by that column
        </span>
      </div>
      <p className="mt-1 text-[11px] leading-snug text-slate-400">
        Spearman IC of each factor&apos;s own cross-sectional percentile against forward returns on the tradeable set
        (tier L1–L3 and the Opportunities gate), all years. A factor&apos;s weight is what the method gives it; its IC is
        what the history says it was worth. They do not have to agree, and where they do not, this is the file that says so.
      </p>
      <div className="mt-1.5 overflow-x-auto">
        <table className="w-full text-[11px]">
          <thead>
            <tr className="text-[10px] uppercase tracking-wider text-slate-500">
              <th className="py-0.5 text-left">Factor</th>
              <th className="text-left">Family</th>
              <th className="text-right">Weight</th>
              <th className="text-right">IC 5 (t)</th>
              <th className="text-right">IC 20 (t)</th>
              <th className="text-right">IC 20, 2020→ (t)</th>
              <th className="text-right">IC 20, all names</th>
            </tr>
          </thead>
          <tbody className="text-slate-300">
            {sorted.map(([name, f]) => {
              const h5 = get(f, "5");
              const h20 = get(f, "20");
              const post = f.horizons?.["20"]?.tradeable?.post_2020 ?? null;
              const allNames = f.horizons?.["20"]?.all?.all ?? null;
              return (
                <tr key={name} className="border-t border-slate-800/70">
                  <td className="py-0.5">
                    <span className="font-mono text-[10px] text-slate-300">{name}</span>
                    <span className="ml-1 text-[10px] text-slate-500" title={f.label}>{f.label}</span>
                  </td>
                  <td className="text-[10px] text-slate-400">{FAMILY_LABEL[f.family ?? ""] ?? f.family ?? "–"}</td>
                  <td className="text-right tabular-nums text-slate-500">{f.weight === null || f.weight === undefined ? "–" : f.weight.toFixed(3)}</td>
                  <td className={`text-right tabular-nums ${tone(h5?.mean)}`}>{ic(h5?.mean)} <span className="text-slate-500">({tval(h5?.t_stat_nw)})</span></td>
                  <td className={`text-right tabular-nums ${tone(h20?.mean)}`}>{ic(h20?.mean)} <span className="text-slate-500">({tval(h20?.t_stat_nw)})</span></td>
                  <td className={`text-right tabular-nums ${tone(post?.mean)}`}>{ic(post?.mean)} <span className="text-slate-500">({tval(post?.t_stat_nw)})</span></td>
                  <td className={`text-right tabular-nums ${tone(allNames?.mean)}`}>{ic(allNames?.mean)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="mt-1 text-[10px] leading-snug text-slate-500">
        Horizons available: {attribution?.factor_horizons?.join(" and ")} sessions. Families are averaged inside their own
        family before the composite, so a factor&apos;s IC here is not its contribution to the score — see the family table above
        for that.
      </p>
    </section>
  );
}
