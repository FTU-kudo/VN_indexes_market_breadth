"use client";
import { useMemo } from "react";
import { fmt } from "@/lib/data";
import { computeTechnicalSignals, findSupportResistance, OhlcvSeries, PerfStats } from "@/lib/market-analysis";
import { atr, bollinger, sma } from "@/lib/ta";

type ToneKey = "bull" | "bear" | "neutral";

function classifyTone(val: string | null | undefined): ToneKey {
  if (!val) return "neutral";
  if (["Bullish", "Strong Bullish", "Positive", "Strong", "Oversold", "Above"].includes(val)) return "bull";
  if (["Bearish", "Strong Bearish", "Negative", "Weak", "Overbought", "High", "Below"].includes(val)) return "bear";
  return "neutral";
}

const TONE_BADGE: Record<ToneKey, string> = {
  bull: "border-emerald-500/25 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400",
  bear: "border-rose-500/25 bg-rose-500/10 text-rose-600 dark:text-rose-400",
  neutral: "border-slate-700/60 bg-slate-800/60 text-slate-300",
};

type BentoRow = { label: string; value: string; tone?: ToneKey };

function BentoCard({ title, accent, rows, footnote }: { title: string; accent: string; rows: BentoRow[]; footnote?: string }) {
  return (
    <div className="flex flex-col justify-between rounded-xl border border-slate-800/70 bg-slate-950/60 p-3.5 transition hover:border-slate-700/80">
      <div>
        <h4 className={`text-xs font-bold uppercase tracking-wider ${accent}`}>{title}</h4>
        <div className="mt-2.5 space-y-2">
          {rows.map((r) => (
            <div key={r.label} className="flex items-center justify-between gap-2 text-xs">
              <span className="font-normal text-slate-400">{r.label}</span>
              <span
                className={`font-semibold tabular-nums ${
                  r.tone === "bull"
                    ? "text-emerald-600 dark:text-emerald-400"
                    : r.tone === "bear"
                    ? "text-rose-600 dark:text-rose-400"
                    : "text-slate-100"
                }`}
              >
                {r.value}
              </span>
            </div>
          ))}
        </div>
      </div>
      {footnote && <p className="mt-3 border-t border-slate-800/60 pt-2 text-[11px] text-balance leading-relaxed text-slate-500">{footnote}</p>}
    </div>
  );
}

export default function TechnicalSummary({ data, stats }: { data: OhlcvSeries; stats: PerfStats | null }) {
  const sig = useMemo(() => computeTechnicalSignals(data), [data]);
  const sr = useMemo(() => findSupportResistance(data, 120, 5), [data]);
  const extra = useMemo(() => {
    const n = data.c.length - 1;
    const s20 = sma(data.c, 20)[n], s50 = sma(data.c, 50)[n], s200 = sma(data.c, 200)[n];
    const atr14 = atr(data.h, data.l, data.c, 14)[n];
    const bb = bollinger(data.c, 20, 2);
    const bbW = bb.up[n] && bb.lo[n] && bb.mid[n] ? ((bb.up[n]! - bb.lo[n]!) / bb.mid[n]!) * 100 : null;
    return { last: data.c[n], s20, s50, s200, atr14, bbW };
  }, [data]);

  const signalRows: { label: string; value: string }[] = [
    { label: "Trend", value: sig.trend },
    { label: "Momentum", value: sig.momentum },
    { label: "RSI (14)", value: sig.rsiState },
    { label: "MACD", value: sig.macdState },
    { label: "Moving Averages", value: sig.maState },
    { label: "Volume", value: sig.volumeState },
    { label: "Volatility", value: sig.volatilityState },
  ];

  const scoreGrad =
    sig.score >= 60
      ? "from-emerald-500 to-teal-400"
      : sig.score <= 40
      ? "from-rose-500 to-amber-500"
      : "from-amber-500 to-yellow-400";

  const cmp = (val: number | null): { text: string; tone: ToneKey } =>
    val === null ? { text: "–", tone: "neutral" } : extra.last > val ? { text: `Above (${fmt(val)})`, tone: "bull" } : { text: `Below (${fmt(val)})`, tone: "bear" };

  const c20 = cmp(extra.s20), c50 = cmp(extra.s50), c200 = cmp(extra.s200);

  return (
    <section className="grid gap-4 lg:grid-cols-3">
      {/* Technical Signal Dashboard */}
      <div className="flex flex-col justify-between rounded-xl border border-slate-800/70 bg-slate-900/50 p-4">
        <div>
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-bold text-slate-100">Technical Signal Dashboard</h3>
            <span className="text-sm font-extrabold tabular-nums text-slate-100">{sig.score}/100</span>
          </div>

          {/* Linear Score Progress Bar */}
          <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-slate-800">
            <div
              className={`h-full rounded-full bg-gradient-to-r transition-all duration-500 ${scoreGrad}`}
              style={{ width: `${Math.max(0, Math.min(100, sig.score))}%` }}
            />
          </div>

          <div className="mt-3.5 space-y-1.5">
            {signalRows.map((row) => {
              const t = classifyTone(row.value);
              return (
                <div key={row.label} className="flex items-center justify-between rounded-lg border border-slate-800/70 bg-slate-950/60 px-3 py-1.5 text-xs">
                  <span className="text-slate-400">{row.label}</span>
                  <span className={`rounded border px-2 py-0.5 text-[11px] font-semibold ${TONE_BADGE[t]}`}>{row.value}</span>
                </div>
              );
            })}
          </div>
        </div>

        <div className="mt-3 space-y-1 border-t border-slate-800/70 pt-2.5 text-[11px] text-slate-400">
          {sig.contributions.map((c) => (
            <div key={c.name} className="flex items-center justify-between gap-2">
              <span>{c.name} ({c.weight}%)</span>
              <span className="font-semibold tabular-nums text-slate-200">{c.points} pts</span>
            </div>
          ))}
          <p className="pt-1 text-[10px] text-balance text-slate-500">
            Descriptive composite score (0–100) combining Trend (30%), MA Alignment (25%), Momentum (25%), and Volume (20%). Not a predictive buy/sell signal.
          </p>
        </div>
      </div>

      {/* Automated Technical Analysis Summary — Bento Grid */}
      <div className="rounded-xl border border-slate-800/70 bg-slate-900/50 p-4 lg:col-span-2">
        <h3 className="border-b border-slate-800/70 pb-2.5 text-sm font-bold text-slate-100">Automated Technical Analysis Summary</h3>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <BentoCard
            title="1. Trend Analysis"
            accent="text-blue-400"
            rows={[
              { label: "Price vs SMA20", value: c20.text, tone: c20.tone },
              { label: "Price vs SMA50", value: c50.text, tone: c50.tone },
              { label: "Price vs SMA200", value: c200.text, tone: c200.tone },
              { label: "Classification", value: sig.trend, tone: classifyTone(sig.trend) },
            ]}
          />
          <BentoCard
            title="2. Momentum & Volume"
            accent="text-emerald-400"
            rows={[
              { label: "Momentum State", value: `${sig.momentum} (${sig.rsiState})`, tone: classifyTone(sig.momentum) },
              { label: "MACD Signal", value: sig.macdState, tone: classifyTone(sig.macdState) },
              { label: "Volume Regime", value: sig.volumeState, tone: classifyTone(sig.volumeState) },
              { label: "Avg 20D Volume", value: stats?.avgVol20d ? Math.round(stats.avgVol20d).toLocaleString("en-US") : "–" },
            ]}
          />
          <BentoCard
            title="3. Volatility & Risk"
            accent="text-amber-400"
            rows={[
              { label: "ATR (14)", value: fmt(extra.atr14) },
              { label: "Bollinger Width", value: extra.bbW !== null ? `${fmt(extra.bbW)}%` : "–" },
              { label: "252D Annualized Vol", value: stats?.annVol252d !== null ? `${fmt(stats?.annVol252d)}%` : "–" },
              { label: "Max Drawdown", value: stats?.maxDrawdown !== null ? `${fmt(stats?.maxDrawdown)}%` : "–", tone: "bear" },
            ]}
          />
          <BentoCard
            title="4. Support & Resistance"
            accent="text-violet-400"
            rows={[
              { label: "Resistance (120D)", value: sr.resistances.length ? sr.resistances.map((r) => `${fmt(r.level)} (+${fmt(r.distPct)}%)`).join(", ") : "None", tone: sr.resistances.length ? "bear" : "neutral" },
              { label: "Support (120D)", value: sr.supports.length ? sr.supports.map((s) => `${fmt(s.level)} (${fmt(s.distPct)}%)`).join(", ") : "None", tone: sr.supports.length ? "bull" : "neutral" },
            ]}
            footnote="Objective 5-bar pivot swing highs/lows over 120 trading sessions; historical reference zones, not exact predictions."
          />
        </div>
      </div>
    </section>
  );
}
