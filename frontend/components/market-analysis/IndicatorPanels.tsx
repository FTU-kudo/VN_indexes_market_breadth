"use client";
import { useMemo, useState } from "react";
import { fmt } from "@/lib/data";
import { OhlcvSeries } from "@/lib/market-analysis";
import { adl, adx, macd, mfi, obv, roc, rsi, sma, stochastic, supertrend, williamsR } from "@/lib/ta";
import Sparkline from "@/components/Sparkline";
import MathText from "./MathText";

export default function IndicatorPanels({ data }: { data: OhlcvSeries }) {
  const [rsiPeriod, setRsiPeriod] = useState<6 | 9 | 14 | 21>(14);

  const calc = useMemo(() => {
    const { h, l, c, v } = data;
    const n = c.length - 1;
    const rsiArr = rsi(c, rsiPeriod);
    const mc = macd(c, 12, 26, 9);
    const stoch = stochastic(h, l, c, 14, 3);
    const wr = williamsR(h, l, c, 14);
    const rocArr = roc(c, 12);
    const adxRes = adx(h, l, c, 14);
    const st = supertrend(h, l, c, 10, 3);
    const obvArr = obv(c, v);
    const mfiArr = mfi(h, l, c, v, 14);
    const adlArr = adl(h, l, c, v);
    const v10 = sma(v, 10)[n], v20 = sma(v, 20)[n], v50 = sma(v, 50)[n];
    const volRatio = v20 && v20 > 0 ? v[n] / v20 : null;

    return {
      n,
      rsiVal: rsiArr[n],
      rsiSeries: rsiArr.slice(-60).map((x) => x ?? 50),
      macdLine: mc.line[n],
      macdSig: mc.signal[n],
      macdHist: mc.hist[n],
      macdSeries: mc.hist.slice(-60).map((x) => x ?? 0),
      stochK: stoch.k[n],
      stochD: stoch.d[n],
      wrVal: wr[n],
      rocVal: rocArr[n],
      adxVal: adxRes.adx[n],
      plusDI: adxRes.plusDI[n],
      minusDI: adxRes.minusDI[n],
      stDir: st.dir[n],
      stLine: st.line[n],
      obvVal: obvArr[n],
      obvSeries: obvArr.slice(-60),
      mfiVal: mfiArr[n],
      adlVal: adlArr[n],
      volLast: v[n],
      v10, v20, v50, volRatio,
    };
  }, [data, rsiPeriod]);

  const trendLabel = (() => {
    const { adxVal, plusDI, minusDI } = calc;
    if (adxVal === null || plusDI === null || minusDI === null) return "Neutral";
    if (plusDI > minusDI) return adxVal >= 25 ? "Strong Bullish" : "Bullish";
    if (minusDI > plusDI) return adxVal >= 25 ? "Strong Bearish" : "Bearish";
    return "Neutral";
  })();

  return (
    <section className="grid gap-4 lg:grid-cols-3">
      {/* Panel 1: Momentum */}
      <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
        <div className="flex items-center justify-between border-b border-slate-800 pb-2">
          <h3 className="text-sm font-bold text-slate-100">Panel 1 — Momentum</h3>
          <div className="flex gap-1 text-[11px]">
            {([6, 9, 14, 21] as const).map((p) => (
              <button key={p} type="button" onClick={() => setRsiPeriod(p)} className={`rounded px-1.5 py-0.5 font-semibold ${rsiPeriod === p ? "bg-blue-600 text-white" : "bg-slate-950 text-slate-400"}`}>
                RSI {p}
              </button>
            ))}
          </div>
        </div>
        <div className="mt-3 space-y-2.5 text-xs tabular-nums">
          <div className="flex items-center justify-between">
            <span className="text-slate-400">RSI ({rsiPeriod}) [70/50/30]</span>
            <span className={`font-bold ${calc.rsiVal && calc.rsiVal >= 70 ? "text-rose-400" : calc.rsiVal && calc.rsiVal <= 30 ? "text-emerald-400" : "text-slate-100"}`}>{fmt(calc.rsiVal)}</span>
          </div>
          <Sparkline values={calc.rsiSeries} up={(calc.rsiVal ?? 50) >= 50} />
          <div className="flex items-center justify-between">
            <span className="text-slate-400">MACD (12,26,9) / Sig</span>
            <span className="font-semibold text-slate-200">{fmt(calc.macdLine)} / {fmt(calc.macdSig)}</span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-slate-400">MACD Histogram</span>
            <span className={`font-semibold ${(calc.macdHist ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>{fmt(calc.macdHist)}</span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-slate-400">Stochastic (14,3) %K / %D</span>
            <span className="font-semibold text-slate-200">{fmt(calc.stochK)} / {fmt(calc.stochD)}</span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-slate-400">Williams %R (14)</span>
            <span className="font-semibold text-slate-200">{fmt(calc.wrVal)}</span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-slate-400">ROC (12)</span>
            <span className="font-semibold text-slate-200">{fmt(calc.rocVal)}%</span>
          </div>
        </div>
      </div>

      {/* Panel 2: Trend */}
      <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
        <div className="flex items-center justify-between border-b border-slate-800 pb-2">
          <h3 className="text-sm font-bold text-slate-100">Panel 2 — Trend</h3>
          <span className={`rounded px-2 py-0.5 text-[11px] font-semibold ${trendLabel.includes("Bullish") ? "bg-emerald-500/15 text-emerald-400" : trendLabel.includes("Bearish") ? "bg-rose-500/15 text-rose-400" : "bg-slate-800 text-slate-300"}`}>
            {trendLabel}
          </span>
        </div>
        <div className="mt-3 space-y-2.5 text-xs tabular-nums">
          <div className="flex items-center justify-between">
            <span className="text-slate-400">ADX (14)</span>
            <span className="font-bold text-slate-100">{fmt(calc.adxVal)}</span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-slate-400">+DI / -DI</span>
            <span className="font-semibold text-slate-200">
              <span className="text-emerald-400">{fmt(calc.plusDI)}</span> / <span className="text-rose-400">{fmt(calc.minusDI)}</span>
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-slate-400">Supertrend (10,3)</span>
            <span className={`font-semibold ${calc.stDir === 1 ? "text-emerald-400" : "text-rose-400"}`}>
              {calc.stDir === 1 ? "Bullish" : "Bearish"} ({fmt(calc.stLine)})
            </span>
          </div>
          <p className="pt-2 text-[11px] leading-relaxed text-slate-400">
            <MathText tex="\text{ADX} \ge 25 \land +\text{DI} > -\text{DI} \implies \text{Strong Bullish}" className="block" />
            <MathText tex="\text{ADX} < 25 \land +\text{DI} > -\text{DI} \implies \text{Bullish}" className="mt-1 block" />
          </p>
        </div>
      </div>

      {/* Panel 3: Volume & Flow */}
      <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
        <div className="flex items-center justify-between border-b border-slate-800 pb-2">
          <h3 className="text-sm font-bold text-slate-100">Panel 3 — Volume & Flow</h3>
          {calc.volRatio !== null && (
            <span className={`rounded px-2 py-0.5 text-[11px] font-semibold ${calc.volRatio >= 1.3 ? "bg-amber-500/15 text-amber-400" : "bg-slate-800 text-slate-300"}`}>
              {calc.volRatio.toFixed(2)}x 20D Avg
            </span>
          )}
        </div>
        <div className="mt-3 space-y-2.5 text-xs tabular-nums">
          <div className="flex items-center justify-between">
            <span className="text-slate-400">Latest Volume</span>
            <span className="font-bold text-slate-100">{calc.volLast.toLocaleString("en-US")}</span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-slate-400">Vol SMA 10 / 20 / 50</span>
            <span className="font-semibold text-slate-200">
              {calc.v10 ? Math.round(calc.v10 / 1e6) : "–"}M / {calc.v20 ? Math.round(calc.v20 / 1e6) : "–"}M / {calc.v50 ? Math.round(calc.v50 / 1e6) : "–"}M
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-slate-400">MFI (14)</span>
            <span className="font-semibold text-slate-200">{fmt(calc.mfiVal)}</span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-slate-400">OBV</span>
            <span className="font-semibold text-slate-200">{Math.round(calc.obvVal).toLocaleString("en-US")}</span>
          </div>
          <Sparkline values={calc.obvSeries} up={calc.obvSeries.length >= 2 ? calc.obvSeries[calc.obvSeries.length - 1] >= calc.obvSeries[0] : true} />
          <p className="pt-1 text-[10px] text-slate-500">
            Note: OBV, MFI, and ADL are price-volume technical proxies, not actual institutional order-flow data.
          </p>
        </div>
      </div>
    </section>
  );
}
