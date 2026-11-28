"use client";
import { useMemo } from "react";
import { fmt } from "@/lib/data";
import { computeTechnicalSignals, findSupportResistance, OhlcvSeries, PerfStats } from "@/lib/market-analysis";
import { atr, bollinger, sma } from "@/lib/ta";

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

  const badge = (label: string, val: string) => {
    const good = ["Bullish", "Strong Bullish", "Positive", "Strong", "Oversold"].includes(val);
    const bad = ["Bearish", "Strong Bearish", "Negative", "Weak", "Overbought", "High"].includes(val);
    return (
      <div className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs">
        <span className="text-slate-400">{label}</span>
        <span className={`font-bold ${good ? "text-emerald-400" : bad ? "text-rose-400" : "text-slate-200"}`}>{val}</span>
      </div>
    );
  };

  return (
    <section className="grid gap-4 lg:grid-cols-3">
      {/* Technical Signal Dashboard */}
      <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
        <div className="flex items-center justify-between border-b border-slate-800 pb-2">
          <h3 className="text-sm font-bold text-slate-100">Technical Signal Dashboard</h3>
          <span className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${sig.score >= 60 ? "bg-emerald-500/15 text-emerald-400" : sig.score <= 40 ? "bg-rose-500/15 text-rose-400" : "bg-amber-500/15 text-amber-400"}`}>
            Score: {sig.score}/100
          </span>
        </div>
        <div className="mt-3 grid grid-cols-1 gap-1.5">
          {badge("Trend", sig.trend)}
          {badge("Momentum", sig.momentum)}
          {badge("RSI (14)", sig.rsiState)}
          {badge("MACD", sig.macdState)}
          {badge("Moving Averages", sig.maState)}
          {badge("Volume", sig.volumeState)}
          {badge("Volatility", sig.volatilityState)}
        </div>
        <div className="mt-3 space-y-1 border-t border-slate-800 pt-2 text-[11px] text-slate-400">
          {sig.contributions.map((c) => (
            <div key={c.name} className="flex justify-between">
              <span>{c.name} ({c.weight}%)</span>
              <span className="font-semibold text-slate-200">{c.points} pts — {c.detail}</span>
            </div>
          ))}
          <p className="pt-1 text-[10px] text-slate-500">
            Descriptive composite score (0–100) combining Trend (30%), MA Alignment (25%), Momentum (25%), and Volume (20%). Not a predictive buy/sell signal.
          </p>
        </div>
      </div>

      {/* 5-Section Technical Summary */}
      <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 lg:col-span-2">
        <h3 className="border-b border-slate-800 pb-2 text-sm font-bold text-slate-100">Automated Technical Analysis Summary</h3>
        <div className="mt-3 grid gap-3 sm:grid-cols-2 text-xs">
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
            <h4 className="font-bold text-blue-400">1. Trend Analysis</h4>
            <ul className="mt-1.5 space-y-1 text-slate-300">
              <li>Price vs SMA20: <b>{extra.s20 ? (extra.last > extra.s20 ? "Above" : "Below") : "–"}</b> ({fmt(extra.s20)})</li>
              <li>Price vs SMA50: <b>{extra.s50 ? (extra.last > extra.s50 ? "Above" : "Below") : "–"}</b> ({fmt(extra.s50)})</li>
              <li>Price vs SMA200: <b>{extra.s200 ? (extra.last > extra.s200 ? "Above" : "Below") : "–"}</b> ({fmt(extra.s200)})</li>
              <li>Overall Classification: <b>{sig.trend}</b></li>
            </ul>
          </div>

          <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
            <h4 className="font-bold text-emerald-400">2. Momentum & Volume</h4>
            <ul className="mt-1.5 space-y-1 text-slate-300">
              <li>Momentum State: <b>{sig.momentum}</b> (RSI: {sig.rsiState})</li>
              <li>MACD Signal: <b>{sig.macdState}</b></li>
              <li>Volume Regime: <b>{sig.volumeState}</b></li>
              <li>Avg 20D Volume: <b>{stats?.avgVol20d ? Math.round(stats.avgVol20d).toLocaleString("en-US") : "–"}</b></li>
            </ul>
          </div>

          <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
            <h4 className="font-bold text-amber-400">3. Volatility & Risk</h4>
            <ul className="mt-1.5 space-y-1 text-slate-300">
              <li>ATR (14): <b>{fmt(extra.atr14)}</b></li>
              <li>Bollinger Band Width: <b>{fmt(extra.bbW)}%</b></li>
              <li>252D Annualized Vol: <b>{fmt(stats?.annVol252d)}%</b></li>
              <li>Max Drawdown: <b className="text-rose-400">{fmt(stats?.maxDrawdown)}%</b></li>
            </ul>
          </div>

          <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
            <h4 className="font-bold text-violet-400">4. Support & Resistance (120D, 5-bar pivot)</h4>
            <div className="mt-1.5 space-y-1 text-slate-300">
              <div><span className="text-rose-400 font-semibold">Resistance:</span> {sr.resistances.length ? sr.resistances.map((r) => `${fmt(r.level)} (+${fmt(r.distPct)}%)`).join(", ") : "None in 120D lookback"}</div>
              <div><span className="text-emerald-400 font-semibold">Support:</span> {sr.supports.length ? sr.supports.map((s) => `${fmt(s.level)} (${fmt(s.distPct)}%)`).join(", ") : "None in 120D lookback"}</div>
              <p className="text-[10px] text-slate-500">Objective swing highs/lows; historical reference zones, not exact predictions.</p>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
